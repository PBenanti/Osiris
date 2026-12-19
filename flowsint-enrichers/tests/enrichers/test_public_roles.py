"""People enter the graph only as holders of a role, with the role's period."""

import asyncio
from contextlib import contextmanager
from datetime import date
from unittest.mock import MagicMock

import pytest
from tools.knowledge import open_reference
from tools.knowledge.open_reference import Reply, Tenure, WikidataTool

from flowsint_core.core import enricher_base
from flowsint_enrichers import ENRICHER_REGISTRY
from flowsint_enrichers.officeholder.to_offices import OfficeholderToOfficesEnricher
from flowsint_enrichers.organization.to_officers import OrgToOfficersEnricher
from flowsint_types.flowsint_base import FlowsintType
from flowsint_types.organization import Organization
from flowsint_types.public_role import Officeholder, PublicOffice


def when(stamp, precision=11):
    return [{"datavalue": {"value": {"time": stamp, "precision": precision}}}]


def claim(qid, start=None, end=None, rank="normal"):
    qualifiers = {}
    if start:
        qualifiers["P580"] = when(*start)
    if end:
        qualifiers["P582"] = when(*end)
    return {
        "rank": rank,
        "mainsnak": {"datavalue": {"value": {"id": qid}}},
        "qualifiers": qualifiers,
    }


def human(name, **claims):
    return {
        "labels": {"it": {"value": name}},
        "claims": {"P31": [claim("Q5")], **claims},
    }


ALFA = {
    "labels": {"it": {"value": "Alfa"}},
    "claims": {
        "P169": [
            claim("Q10", ("+2014-05-09T00:00:00Z",), ("+2020-00-00T00:00:00Z", 9)),
            claim("Q11", ("+2020-06-00T00:00:00Z", 10)),
            claim("Q12", rank="deprecated"),
        ],
        "P488": [claim("Q10", ("+2021-00-00T00:00:00Z", 9))],
        "P112": [claim("Q20")],
        "P159": [claim("Q220")],
    },
}
ROSSI = human(
    "Anna Rossi",
    P39=[
        claim("Q100", ("+2018-03-23T00:00:00Z",), ("+2022-02-00T00:00:00Z", 10)),
        claim("Q101"),
        claim("Q102"),
    ],
    P569=[{"mainsnak": {"datavalue": {"value": {"time": "+1970-01-01T00:00:00Z"}}}}],
    P26=[claim("Q999")],
)
PEOPLE = {"Q10": ROSSI, "Q11": human("Bruno Bianchi"), "Q20": ALFA}
OFFICES = {
    "Q100": {"labels": {"it": {"value": "deputato della Repubblica Italiana"}}},
    "Q101": {"labels": {"en": {"value": "mayor"}}},
    "Q102": {"labels": {}},
}


class FakeRecorder:
    def __init__(self):
        self.nodes, self.relationships, self.sources = [], [], []

    @contextmanager
    def evidence(self, url, content, **meta):
        self.sources.append(url)
        yield

    def node(self, obj):
        self.nodes.append(obj.model_dump(exclude_none=True, exclude={"nodeLabel"}))

    def relationship(self, a, b, label, kind, valid_from=None, valid_to=None):
        self.relationships.append(
            (a.nodeLabel, label, b.nodeLabel, valid_from, valid_to)
        )

    def finish(self):
        pass


@pytest.fixture
def wikidata(monkeypatch):
    monkeypatch.setattr(enricher_base, "Logger", MagicMock())
    logs = MagicMock()
    monkeypatch.setattr("flowsint_enrichers.organization.to_officers.Logger", logs)
    monkeypatch.setattr("flowsint_enrichers.officeholder.to_offices.Logger", logs)
    store = {"Q1": ALFA, **PEOPLE, **OFFICES}
    asked = []

    def entities(self, ids, language="it", props="labels|claims"):
        asked.append((tuple(ids), props))
        return Reply(
            url="https://www.wikidata.org/w/api.php?ids=" + "|".join(ids),
            raw=b"{}",
            data={q: store[q] for q in ids if q in store},
        )

    monkeypatch.setattr(WikidataTool, "entities", entities)
    return asked, logs


def run(enricher_cls, monkeypatch, items):
    recorder = FakeRecorder()
    monkeypatch.setattr(
        enricher_base, "open_recorder", lambda *a, **k: (recorder, None)
    )
    enricher = enricher_cls("sketch", "scan", graph_service=MagicMock())
    return asyncio.run(enricher.execute(items)), recorder


def test_both_are_registered_and_the_types_hold_no_personal_data():
    for name in ("org_to_officers", "officeholder_to_offices"):
        assert ENRICHER_REGISTRY.get_enricher(name, "s", "s").name() == name
    for model in (Officeholder, PublicOffice):
        assert {"name", "wikidata_id", "url", "source"} <= set(model.model_fields)
    declared = set(Officeholder.model_fields) - set(FlowsintType.model_fields)
    assert declared == {"name", "wikidata_id", "url", "source"}


def test_dates_keep_to_what_the_record_knows():
    day = open_reference._day
    assert day({"time": "+2014-05-09T00:00:00Z", "precision": 11}) == date(2014, 5, 9)
    assert day({"time": "+2020-00-00T00:00:00Z", "precision": 9}) == date(2020, 1, 1)
    assert day({"time": "+2020-00-00T00:00:00Z", "precision": 9}, True) == date(
        2020, 12, 31
    )
    assert day({"time": "+2024-02-00T00:00:00Z", "precision": 10}, True) == date(
        2024, 2, 29
    )
    assert day({"time": "+2023-12-00T00:00:00Z", "precision": 10}, True) == date(
        2023, 12, 31
    )
    assert day({"time": "+1900-00-00T00:00:00Z", "precision": 7}) is None
    assert day({"time": "-0044-03-15T00:00:00Z", "precision": 11}) is None
    assert day("2020") is None


def test_roles_come_from_the_organization_record():
    assert open_reference.wikidata_officers(ALFA) == [
        Tenure("Q10", "CHIEF_EXECUTIVE_OF", date(2014, 5, 9), date(2020, 12, 31)),
        Tenure("Q11", "CHIEF_EXECUTIVE_OF", date(2020, 6, 1), None),
        Tenure("Q10", "CHAIRS", date(2021, 1, 1), None),
        Tenure("Q20", "FOUNDED", None, None),
    ]


def test_an_organization_yields_its_officeholders_by_name_only(wikidata, monkeypatch):
    asked, _ = wikidata
    alfa = Organization(name="Alfa", wikidata_id="Q1")

    results, recorder = run(OrgToOfficersEnricher, monkeypatch, [alfa])

    assert [r.name for r in results] == ["Anna Rossi", "Bruno Bianchi"]
    assert asked == [
        (("Q1",), "labels|claims"),
        (("Q10", "Q11", "Q10", "Q20"), "labels|claims"),
    ]
    # the founder that is itself an organization is not a person; and nothing of
    # a person's record but the name reaches the case
    assert recorder.nodes == [
        {
            "name": name,
            "wikidata_id": qid,
            "url": f"https://www.wikidata.org/wiki/{qid}",
            "source": "Wikidata",
        }
        for name, qid in (("Anna Rossi", "Q10"), ("Bruno Bianchi", "Q11"))
    ]
    assert recorder.relationships == [
        (
            "Anna Rossi",
            "CHIEF_EXECUTIVE_OF",
            "Alfa",
            date(2014, 5, 9),
            date(2020, 12, 31),
        ),
        ("Bruno Bianchi", "CHIEF_EXECUTIVE_OF", "Alfa", date(2020, 6, 1), None),
        ("Anna Rossi", "CHAIRS", "Alfa", date(2021, 1, 1), None),
    ]
    assert recorder.sources == ["https://www.wikidata.org/w/api.php?ids=Q1"]


def test_without_a_wikidata_record_nobody_is_attributed_by_name(wikidata, monkeypatch):
    asked, logs = wikidata

    results, recorder = run(
        OrgToOfficersEnricher, monkeypatch, [Organization(name="Alfa")]
    )

    assert results == [] and asked == [] and recorder.nodes == []
    assert "org_to_wikidata" in logs.info.call_args[0][1]["message"]


def test_an_officeholder_yields_offices_and_nothing_else(wikidata, monkeypatch):
    rossi = Officeholder(name="Anna Rossi", wikidata_id="Q10")

    results, recorder = run(OfficeholderToOfficesEnricher, monkeypatch, [rossi])

    assert [o.name for o in results] == ["deputato della Repubblica Italiana", "mayor"]
    assert all(isinstance(o, PublicOffice) for o in results)
    assert recorder.relationships == [
        (
            "Anna Rossi",
            "HELD_OFFICE",
            "deputato della Repubblica Italiana",
            date(2018, 3, 23),
            date(2022, 2, 28),
        ),
        ("Anna Rossi", "HELD_OFFICE", "mayor", None, None),
    ]
    dumped = str(recorder.nodes)
    assert "1970" not in dumped and "Q999" not in dumped


def test_a_bare_name_is_resolved_only_when_one_officeholder_bears_it(
    wikidata, monkeypatch
):
    _, logs = wikidata
    private = human("Anna Rossi")
    replies = iter(
        [
            {"Q10": ROSSI, "Q30": private, "Q1": ALFA},
            {"Q10": ROSSI, "Q31": human("Anna Rossi", P39=[claim("Q101")])},
        ]
    )
    monkeypatch.setattr(
        WikidataTool,
        "launch",
        lambda self, name: Reply(
            url="https://www.wikidata.org/w/api.php?s", raw=b"{}", data=next(replies)
        ),
    )

    results, recorder = run(
        OfficeholderToOfficesEnricher, monkeypatch, [Officeholder(name="Anna Rossi")]
    )
    assert len(results) == 2 and recorder.nodes[0]["wikidata_id"] == "Q10"

    results, recorder = run(
        OfficeholderToOfficesEnricher, monkeypatch, [Officeholder(name="Anna Rossi")]
    )
    assert results == [] and recorder.nodes == []
    assert "2 persone" in logs.info.call_args[0][1]["message"]


def test_inherited_modules_outside_the_perimeter_say_so():
    from flowsint_enrichers import load_all_enrichers

    load_all_enrichers()
    flagged = {
        name for name, cls in ENRICHER_REGISTRY._enrichers.items() if cls.OUT_OF_SCOPE
    }
    assert flagged == {
        "domain_to_history",
        "domain_to_whois_history",
        "email_to_domains",
    }
    for name in flagged:
        cls = ENRICHER_REGISTRY._enrichers[name]
        assert cls.__doc__.startswith("[FUORI PERIMETRO]")
        assert "intestatari" in cls.OUT_OF_SCOPE
