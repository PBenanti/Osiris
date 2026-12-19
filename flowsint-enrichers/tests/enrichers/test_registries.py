"""Company registers with a key: Companies House, OpenCorporates, or both.

Replies are shaped like the two APIs'. No network: the tools are replaced.
"""

import asyncio
from contextlib import contextmanager
from datetime import date
from unittest.mock import MagicMock

import pytest
from tools.organizations import registries
from tools.organizations.registries import (
    CompaniesHouseTool,
    Officer,
    OpenCorporatesTool,
    Reply,
)

from flowsint_core.core import enricher_base
from flowsint_enrichers.organization.to_registry import OrgToRegistryEnricher
from flowsint_enrichers.organization.to_registry_officers import (
    OrgToRegistryOfficersEnricher,
)
from flowsint_types.organization import Organization
from flowsint_types.public_role import Officeholder

CH_SEARCH = {
    "items": [
        {
            "title": "ALFA LTD",
            "company_number": "01234567",
            "company_status": "active",
            "company_type": "ltd",
            "date_of_creation": "2001-04-03",
            "address_snippet": "1 High Street, London",
        },
        {"title": "senza numero"},
    ]
}
OC_SEARCH = {
    "results": {
        "companies": [
            {
                "company": {
                    "name": "ALFA S.P.A.",
                    "company_number": "RM123",
                    "jurisdiction_code": "it",
                    "incorporation_date": "1999-01-02",
                    "current_status": "Active",
                    "registered_address_in_full": "Via Roma 1, Roma",
                    "opencorporates_url": "https://opencorporates.com/companies/it/RM123",
                }
            },
            {"company": {"name": "senza giurisdizione", "company_number": "1"}},
        ]
    }
}
CH_OFFICERS = {
    "items": [
        {
            "name": "ROSSI, Anna Maria",
            "officer_role": "director",
            "appointed_on": "2015-06-01",
            "resigned_on": "2019-12-31",
            "date_of_birth": {"month": 3, "year": 1970},
            "nationality": "Italian",
            "occupation": "Manager",
            "country_of_residence": "Italy",
            "address": {"address_line_1": "9 Private Road", "postal_code": "N1"},
        },
        {
            "name": "BETA NOMINEES LIMITED",
            "officer_role": "corporate-secretary",
            "appointed_on": "2001-04-03",
        },
        {"officer_role": "director"},
    ]
}
OC_COMPANY = {
    "results": {
        "company": {
            "name": "ALFA S.P.A.",
            "officers": [
                {
                    "officer": {
                        "name": "BRUNO BIANCHI",
                        "position": "amministratore unico",
                        "start_date": "2020-02-01",
                        "end_date": None,
                        "date_of_birth": "1965-05",
                        "address": "Via Privata 3",
                    }
                },
                {"officer": {"name": "Gamma Holding B.V.", "position": "shareholder"}},
            ],
        }
    }
}


class FakeRecorder:
    def __init__(self):
        self.nodes, self.relationships, self.sources = [], [], []

    @contextmanager
    def evidence(self, url, content, **meta):
        self.sources.append(
            (url, content, meta["publisher"], meta["reliability"].value)
        )
        yield

    def node(self, obj):
        self.nodes.append(obj.model_dump(exclude_none=True, exclude={"nodeLabel"}))

    def relationship(self, a, b, label, kind, valid_from=None, valid_to=None):
        self.relationships.append(
            (a.nodeLabel, label, b.nodeLabel, kind.value, valid_from, valid_to)
        )

    def finish(self):
        pass


@pytest.fixture
def apis(monkeypatch):
    calls = []
    logs = MagicMock()
    monkeypatch.setattr(enricher_base, "Logger", MagicMock())
    for module in ("registry_base", "to_registry", "to_registry_officers"):
        monkeypatch.setattr(f"flowsint_enrichers.organization.{module}.Logger", logs)
    for name in registries.KEY.values():
        monkeypatch.delenv(name, raising=False)

    def canned(label, url, data):
        def call(self, api_key, *args):
            calls.append((label, api_key, *args))
            return Reply(
                url=url, raw=b'{"echo": "' + api_key.encode() + b'"}', data=data
            )

        return call

    ch, oc = CompaniesHouseTool.API, OpenCorporatesTool.API
    monkeypatch.setattr(
        CompaniesHouseTool,
        "search",
        canned("ch.search", f"{ch}/search/companies?q=Alfa", CH_SEARCH),
    )
    monkeypatch.setattr(
        CompaniesHouseTool,
        "officers",
        canned("ch.officers", f"{ch}/company/01234567/officers", CH_OFFICERS),
    )
    monkeypatch.setattr(
        OpenCorporatesTool,
        "search",
        canned("oc.search", f"{oc}/companies/search?q=Alfa", OC_SEARCH),
    )
    monkeypatch.setattr(
        OpenCorporatesTool,
        "officers",
        canned("oc.officers", f"{oc}/companies/it/RM123", OC_COMPANY),
    )
    return calls, logs


def run(enricher_cls, monkeypatch, items, keys, registry=None):
    recorder = FakeRecorder()
    monkeypatch.setattr(
        enricher_base, "open_recorder", lambda *a, **k: (recorder, None)
    )
    vault = MagicMock()
    vault.get_secret.side_effect = lambda name: keys.get(name)
    enricher = enricher_cls(
        "sketch",
        "scan",
        vault=vault,
        params={"registry": registry} if registry else None,
        graph_service=MagicMock(),
    )
    return asyncio.run(enricher.execute(items)), recorder


BOTH = {"COMPANIES_HOUSE_API_KEY": "ch-key", "OPENCORPORATES_API_KEY": "oc-key"}


def test_the_choice_is_a_declared_parameter_and_no_key_is_mandatory():
    schema = {p["name"]: p for p in OrgToRegistryEnricher.get_params_schema()}
    assert [o["value"] for o in schema["registry"]["options"]] == [
        "all",
        "companies_house",
        "opencorporates",
    ]
    assert schema["registry"]["default"] == "all"
    assert not schema["COMPANIES_HOUSE_API_KEY"]["required"]
    assert not schema["OPENCORPORATES_API_KEY"]["required"]
    assert OrgToRegistryOfficersEnricher.get_params_schema() == list(schema.values())


def test_both_registers_are_searched_and_matches_stay_hypotheses(apis, monkeypatch):
    calls, _ = apis

    results, recorder = run(OrgToRegistryEnricher, monkeypatch, ["Alfa"], BOTH)

    assert [c[:2] for c in calls] == [("ch.search", "ch-key"), ("oc.search", "oc-key")]
    assert [(r.name, r.registration_number, r.jurisdiction) for r in results] == [
        ("ALFA LTD", "01234567", "GB"),
        ("ALFA S.P.A.", "RM123", "IT"),
    ]
    assert results[0].registry_url.endswith("/company/01234567")
    assert results[1].opencorporates_jurisdiction == "it"
    assert recorder.relationships == [
        ("Alfa", "POSSIBLY_SAME_AS", "ALFA LTD", "hypothesis", None, None),
        ("Alfa", "POSSIBLY_SAME_AS", "ALFA S.P.A.", "hypothesis", None, None),
    ]
    # the official register outranks the aggregator; no key reaches the archive
    assert [(s[2], s[3]) for s in recorder.sources] == [
        ("Companies House", "A"),
        ("OpenCorporates", "B"),
    ]
    for url, content, *_ in recorder.sources:
        assert b"-key" not in content and "key" not in url


@pytest.mark.parametrize(
    "registry,keys,expected",
    [
        ("companies_house", BOTH, ["ch.search"]),
        ("opencorporates", BOTH, ["oc.search"]),
        (None, {"OPENCORPORATES_API_KEY": "oc-key"}, ["oc.search"]),
        ("all", {"COMPANIES_HOUSE_API_KEY": "ch-key"}, ["ch.search"]),
        ("companies_house", {"OPENCORPORATES_API_KEY": "oc-key"}, []),
        (None, {}, []),
    ],
)
def test_only_the_chosen_registers_with_a_key_are_asked(
    apis, monkeypatch, registry, keys, expected
):
    calls, logs = apis

    run(OrgToRegistryEnricher, monkeypatch, ["Alfa"], keys, registry)

    assert [c[0] for c in calls] == expected
    if not expected:
        assert "vault" in logs.error.call_args[0][1]["message"]


def test_officers_are_read_as_name_role_and_period_only():
    assert registries.companies_house_officers(CH_OFFICERS) == [
        Officer(
            "Anna Maria ROSSI",
            "DIRECTOR_OF",
            False,
            date(2015, 6, 1),
            date(2019, 12, 31),
        ),
        Officer("BETA NOMINEES LIMITED", "SECRETARY_OF", True, date(2001, 4, 3), None),
    ]
    assert registries.opencorporates_officers(OC_COMPANY) == [
        Officer("BRUNO BIANCHI", "DIRECTOR_OF", False, date(2020, 2, 1), None),
        Officer("Gamma Holding B.V.", "OFFICER_OF", True, None, None),
    ]
    assert registries.companies_house_officers({}) == []
    assert registries.opencorporates_officers({"results": {}}) == []


def test_officers_come_from_each_register_that_knows_the_company(apis, monkeypatch):
    calls, _ = apis
    alfa = Organization(
        name="ALFA",
        companies_house_number="01234567",
        opencorporates_jurisdiction="it",
        opencorporates_number="RM123",
    )

    results, recorder = run(OrgToRegistryOfficersEnricher, monkeypatch, [alfa], BOTH)

    assert calls == [
        ("ch.officers", "ch-key", "01234567"),
        ("oc.officers", "oc-key", "it", "RM123"),
    ]
    assert [(r.name, r.source) for r in results] == [
        ("Anna Maria ROSSI", "Companies House"),
        ("BRUNO BIANCHI", "OpenCorporates"),
    ]
    assert all(isinstance(r, Officeholder) for r in results)
    assert recorder.relationships == [
        (
            "Anna Maria ROSSI",
            "DIRECTOR_OF",
            "ALFA",
            "fact",
            date(2015, 6, 1),
            date(2019, 12, 31),
        ),
        (
            "BETA NOMINEES LIMITED",
            "SECRETARY_OF",
            "ALFA",
            "fact",
            date(2001, 4, 3),
            None,
        ),
        ("BRUNO BIANCHI", "DIRECTOR_OF", "ALFA", "fact", date(2020, 2, 1), None),
        ("Gamma Holding B.V.", "OFFICER_OF", "ALFA", "fact", None, None),
    ]
    # what the registers expose about the person beyond the role is not kept
    kept = str(recorder.nodes)
    for private in (
        "1970",
        "1965",
        "Italian",
        "Manager",
        "Private",
        "Privata",
        "Italy",
    ):
        assert private not in kept


def test_a_uk_number_serves_both_and_a_bare_name_serves_neither(apis, monkeypatch):
    calls, logs = apis
    uk = Organization(name="ALFA LTD", companies_house_number="01234567")

    run(OrgToRegistryOfficersEnricher, monkeypatch, [uk], BOTH)
    assert [c[2:] for c in calls] == [("01234567",), ("gb", "01234567")]

    calls.clear()
    results, recorder = run(
        OrgToRegistryOfficersEnricher, monkeypatch, [Organization(name="Alfa")], BOTH
    )
    assert calls == [] and results == [] and recorder.nodes == []
    assert "org_to_registry" in logs.info.call_args[0][1]["message"]


def test_the_opencorporates_token_never_enters_the_archived_address(monkeypatch):
    seen = {}

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, **kwargs):
            seen.update(url=url, **kwargs)
            resp = MagicMock(content=b"{}")
            resp.json.return_value = {}
            return resp

    monkeypatch.setattr(registries, "safe_session", Session)

    reply = OpenCorporatesTool().search("tok", "Alfa & C.")
    assert seen["params"]["api_token"] == "tok"
    assert (
        reply.url
        == f"{OpenCorporatesTool.API}/companies/search?q=Alfa+%26+C.&per_page=5"
    )

    reply = CompaniesHouseTool().officers("tok", "01/23")
    assert seen["auth"] == ("tok", "") and "tok" not in reply.url
    assert reply.url.endswith("/company/01%2F23/officers?items_per_page=100")
    assert registries.strip_key(b'{"token": "s3cret"}', "s3cret") == b'{"token": "***"}'
