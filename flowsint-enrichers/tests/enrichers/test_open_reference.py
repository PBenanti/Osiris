"""Wikidata and GDELT enrichers, on replies shaped like the two APIs'."""

import asyncio
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from tools.knowledge import open_reference
from tools.knowledge.open_reference import GdeltTool, Reply, WikidataTool

from flowsint_core.core import enricher_base
from flowsint_enrichers import ENRICHER_REGISTRY
from flowsint_enrichers.organization.to_news import OrgToNewsEnricher
from flowsint_enrichers.organization.to_wikidata import OrgToWikidataEnricher


def claim(value, rank="normal"):
    return {"rank": rank, "mainsnak": {"datavalue": {"value": value}}}


ENI = {
    "labels": {"it": {"value": "Eni"}, "en": {"value": "Eni"}},
    "descriptions": {"it": {"value": "azienda energetica italiana"}},
    "claims": {
        "P31": [claim({"id": "Q4830453"})],
        "P1278": [claim("OLD", rank="deprecated"), claim("BUCRF72VH5RBN7X3VL35")],
        "P856": [claim("https://www.eni.com")],
        "P571": [claim({"time": "+1953-02-10T00:00:00Z", "precision": 11})],
        "P17": [claim({"id": "Q38"})],
        "P749": [],
    },
}
PERSON = {
    "labels": {"it": {"value": "Enrico Eni"}},
    "claims": {"P31": [claim({"id": "Q5"})]},
}
OLD = {
    "labels": {"en": {"value": "Eni Foundation"}},
    "claims": {"P571": [claim({"time": "+2006-00-00T00:00:00Z", "precision": 9})]},
}
ARTICLES = {
    "articles": [
        {
            "url": "https://news.example/eni-accordo",
            "title": "Eni firma un accordo",
            "seendate": "20261218T101500Z",
            "domain": "news.example",
            "language": "Italian",
            "sourcecountry": "Italy",
        },
        {"url": "not a url", "title": "scartato"},
        {"title": "senza indirizzo"},
    ]
}


class FakeRecorder:
    def __init__(self):
        self.sources = []
        self.relationships = []

    @contextmanager
    def evidence(self, url, content, **meta):
        self.sources.append(meta)
        yield

    def node(self, obj):
        pass

    def relationship(self, a, b, label, kind):
        self.relationships.append((a.nodeLabel, label, kind.value))

    def finish(self):
        pass


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(enricher_base, "Logger", MagicMock())
    for module in ("to_wikidata", "to_news"):
        monkeypatch.setattr(
            f"flowsint_enrichers.organization.{module}.Logger", MagicMock()
        )


def run(enricher_cls, monkeypatch, recorder=None):
    monkeypatch.setattr(
        enricher_base, "open_recorder", lambda *a, **k: (recorder, None)
    )
    enricher = enricher_cls("sketch", "scan", graph_service=MagicMock())
    return asyncio.run(enricher.execute(["Eni"]))


def test_both_are_registered():
    for name in ("org_to_wikidata", "org_to_news"):
        assert ENRICHER_REGISTRY.get_enricher(name, "s", "s").name() == name


def test_a_wikidata_item_yields_cross_identifiers():
    assert open_reference.wikidata_fields("Q565594", ENI) == {
        "name": "Eni",
        "wikidata_id": "Q565594",
        "wikidata_url": "https://www.wikidata.org/wiki/Q565594",
        "wikidata_description": "azienda energetica italiana",
        "lei": "BUCRF72VH5RBN7X3VL35",
        "website": "https://www.eni.com",
        "founded": "1953-02-10",
        "wikidata_country": "Q38",
    }
    assert open_reference.wikidata_fields("Q1", PERSON) is None
    assert open_reference.wikidata_fields("Q2", {"claims": {}}) is None
    assert open_reference.wikidata_fields("Q3", OLD)["founded"] == "2006"


def test_wikidata_candidates_are_hypotheses_and_people_are_left_out(quiet, monkeypatch):
    monkeypatch.setattr(
        WikidataTool,
        "launch",
        lambda self, name: Reply(
            url="https://www.wikidata.org/w/api.php?x",
            raw=b"{}",
            data={"Q565594": ENI, "Q1": PERSON, "Q3": OLD},
        ),
    )
    recorder = FakeRecorder()

    results = run(OrgToWikidataEnricher, monkeypatch, recorder)

    assert [r.name for r in results] == ["Eni", "Eni Foundation"]
    assert results[0].lei == "BUCRF72VH5RBN7X3VL35"
    # the item with the very same name merges into the node; the other is a guess
    assert recorder.relationships == [("Eni", "POSSIBLY_SAME_AS", "hypothesis")]
    assert recorder.sources[0]["reliability"].value == "C"


def test_articles_become_dated_pages(quiet, monkeypatch):
    monkeypatch.setattr(
        GdeltTool,
        "launch",
        lambda self, name: Reply(
            url="https://api.gdeltproject.org/x", raw=b"{}", data=ARTICLES
        ),
    )
    recorder = FakeRecorder()

    results = run(OrgToNewsEnricher, monkeypatch, recorder)

    assert len(results) == 1
    page = results[0]
    assert str(page.url) == "https://news.example/eni-accordo"
    assert (page.title, page.published_on, page.outlet) == (
        "Eni firma un accordo",
        "2026-12-18",
        "news.example",
    )
    assert recorder.relationships == [("Eni", "NAMED_IN", "fact")]


def test_failures_and_empty_replies_yield_nothing(quiet, monkeypatch):
    def boom(self, name):
        raise RuntimeError("timeout")

    monkeypatch.setattr(WikidataTool, "launch", boom)
    monkeypatch.setattr(
        GdeltTool, "launch", lambda self, name: Reply(url="u", raw=b"", data=None)
    )

    assert run(OrgToWikidataEnricher, monkeypatch) == []
    assert run(OrgToNewsEnricher, monkeypatch) == []
