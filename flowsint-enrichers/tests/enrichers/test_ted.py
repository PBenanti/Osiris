"""TED procurement notices for an organization.

Notices are shaped like https://api.ted.europa.eu/v3/notices/search results:
text values keyed by language, identifiers as flat lists.
No network: TedTool.launch is replaced by a canned reply.
"""

import asyncio
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from tools.organizations import ted
from tools.organizations.ted import API, Reply, TedTool

from flowsint_core.core import enricher_base
from flowsint_enrichers import ENRICHER_REGISTRY
from flowsint_enrichers.organization.to_tenders import OrgToTendersEnricher
from flowsint_types.tender import Tender

EXACT = {
    "publication-number": "231-2025",
    "notice-title": {"pol": ["Dostawa"], "eng": ["Supply of devices"]},
    "notice-type": "can-standard",
    "publication-date": "2025-01-02+01:00",
    "buyer-name": {"pol": ["Szpital Miejski"]},
    "organisation-name-tenderer": {
        "pol": ["Medtronic Poland Sp. z o.o.", "Bialmed Sp. z o. o"]
    },
    "organisation-identifier-tenderer": ["011206233", "790003564"],
    "tender-value": ["120000.00"],
}
LOOKALIKE = {
    "publication-number": "999-2025",
    "organisation-name-tenderer": {"pol": ["Medtronic Poland Services Sp. z o.o."]},
}


class FakeRecorder:
    def __init__(self):
        self.relationships = []
        self.sources = []

    @contextmanager
    def evidence(self, url, content, **meta):
        self.sources.append((url, meta))
        yield

    def node(self, obj):
        pass

    def relationship(self, a, b, label, kind):
        self.relationships.append((a.nodeLabel, label, b.nodeLabel, kind.value))

    def finish(self):
        pass


@pytest.fixture
def api(monkeypatch):
    calls = []

    def launch(self, query, limit=50):
        calls.append(query)
        return Reply(url=API, raw=b"{}", notices=[EXACT, LOOKALIKE, {}], total=120)

    monkeypatch.setattr(TedTool, "launch", launch)
    monkeypatch.setattr(enricher_base, "Logger", MagicMock())
    log = MagicMock()
    monkeypatch.setattr("flowsint_enrichers.organization.to_tenders.Logger", log)
    return calls, log


def run(values, monkeypatch, recorder=None):
    monkeypatch.setattr(
        enricher_base, "open_recorder", lambda *a, **k: (recorder, None)
    )
    enricher = OrgToTendersEnricher("sketch", "scan", graph_service=MagicMock())
    return asyncio.run(enricher.execute(values))


def test_is_registered_with_a_tender_output():
    enricher = ENRICHER_REGISTRY.get_enricher("org_to_tenders", "s", "s")
    assert enricher.name() == "org_to_tenders"
    assert OrgToTendersEnricher.output_schema()["type"] == "Tender"
    assert Tender.model_validate("231-2025").nodeLabel == "231-2025"


def test_multilingual_values_are_flattened_with_a_language_preference():
    assert ted.text({"pol": ["Dostawa"], "eng": ["Supply"]}) == "Supply"
    assert ted.text({"pol": ["Dostawa"]}) == "Dostawa"
    assert ted.texts({"pol": ["A", "B"], "eng": ["A"]}) == ["A", "B"]
    assert ted.text(None) is None and ted.texts("x") == ["x"]


def test_a_notice_becomes_a_tender():
    assert ted.to_fields(EXACT) == {
        "publication_number": "231-2025",
        "title": "Supply of devices",
        "notice_type": "can-standard",
        "publication_date": "2025-01-02",
        "buyer": "Szpital Miejski",
        "value": "120000.00",
        "url": "https://ted.europa.eu/en/notice/-/detail/231-2025",
        "source": "TED",
    }
    assert ted.to_fields({}) is None


def test_the_query_cannot_be_broken_by_quotes():
    assert (
        ted.tenderer_query('Alfa "Beta" S.p.A.')
        == 'organisation-name-tenderer ~ "Alfa  Beta  S.p.A."'
    )


def test_exact_names_are_facts_and_lookalikes_hypotheses(api, monkeypatch):
    calls, log = api
    recorder = FakeRecorder()

    results = run(["medtronic poland sp z o o"], monkeypatch, recorder)

    assert calls == ['organisation-name-tenderer ~ "medtronic poland sp z o o"']
    assert [t.publication_number for t in results] == ["231-2025", "999-2025"]
    assert recorder.relationships == [
        ("medtronic poland sp z o o", "TENDERED_IN", "231-2025", "fact"),
        ("Szpital Miejski", "BUYER_IN", "231-2025", "fact"),
        ("medtronic poland sp z o o", "TENDERED_IN", "999-2025", "hypothesis"),
    ]
    assert recorder.sources[0][1]["publisher"].startswith("TED")
    assert "3 of 120 notices" in log.info.call_args.args[1]["message"]


def test_a_registry_number_also_makes_the_link_a_fact():
    assert ted.names_the_organization(LOOKALIKE, "Other", "790003564") is False
    assert ted.names_the_organization(EXACT, "Other", "790003564") is True
    assert ted.names_the_organization(EXACT, "Other") is False


def test_a_rejected_query_is_logged_and_skipped(api, monkeypatch):
    _, log = api

    def rejected(self, query, limit=50):
        raise ValueError("TED rejected the query: unknown field")

    monkeypatch.setattr(TedTool, "launch", rejected)

    assert run(["Alfa"], monkeypatch) == []
    assert "rejected" in log.error.call_args.args[1]["message"]
