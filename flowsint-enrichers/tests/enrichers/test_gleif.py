"""GLEIF enrichers: LEI lookup, reported parents and children.

Records are shaped like https://api.gleif.org/api/v1/lei-records responses.
No network: GleifTool.launch is replaced by a table of canned replies.
"""

import asyncio
import json
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from tools.organizations import gleif
from tools.organizations.gleif import API, GleifTool, Reply

from flowsint_core.core import enricher_base
from flowsint_enrichers import ENRICHER_REGISTRY
from flowsint_enrichers.organization.to_children import OrgToChildrenEnricher
from flowsint_enrichers.organization.to_lei import OrgToLeiEnricher
from flowsint_enrichers.organization.to_parents import OrgToParentsEnricher
from flowsint_types.organization import Organization

CHILD = "549300YX4S1LLSMK2627"
PARENT = "HWUPKR0MPOU8FGXBT394"


def record(lei, name, parents):
    """parents: 'declared' or 'exception' for both levels."""
    link = "lei-record" if parents == "declared" else "reporting-exception"
    suffix = "" if parents == "declared" else "-reporting-exception"
    return {
        "type": "lei-records",
        "id": lei,
        "attributes": {
            "lei": lei,
            "entity": {
                "legalName": {"name": name, "language": "en"},
                "legalAddress": {
                    "addressLines": ["One Apple Park Way"],
                    "city": "Cupertino",
                    "region": "US-CA",
                    "country": "US",
                    "postalCode": "95014",
                },
                "headquartersAddress": {"addressLines": [], "city": "Cupertino"},
                "registeredAt": {"id": "RA000598"},
                "registeredAs": "806592",
                "jurisdiction": "US-CA",
                "legalForm": {"id": "H1UM"},
                "status": "ACTIVE",
                "creationDate": "1977-01-03T00:00:00Z",
            },
            "registration": {
                "status": "ISSUED",
                "lastUpdateDate": "2026-03-03T16:34:33Z",
                "corroborationLevel": "FULLY_CORROBORATED",
            },
        },
        "relationships": {
            f"{level}-parent": {
                "links": {link: f"{API}/lei-records/{lei}/{level}-parent{suffix}"}
            }
            for level in ("direct", "ultimate")
        },
    }


@pytest.fixture
def api(monkeypatch):
    """Canned GLEIF: maps a URL suffix to the `data` it returns."""
    table = {}
    calls = []

    def launch(self, path, params=None):
        url = path if path.startswith("https://") else f"{API}{path}"
        calls.append((url, params))
        data = table.get(url.removeprefix(API))
        return Reply(url=url, raw=json.dumps({"data": data}).encode(), data=data)

    monkeypatch.setattr(GleifTool, "launch", launch)
    monkeypatch.setattr(enricher_base, "Logger", MagicMock())
    return table, calls


class FakeRecorder:
    """Stands in for the Osiris recorder: remembers what was attributed to what."""

    def __init__(self):
        self.current = None
        self.nodes = []
        self.relationships = []
        self.sources = []

    @contextmanager
    def evidence(self, url, content, **meta):
        self.sources.append((url, meta))
        previous, self.current = self.current, url
        try:
            yield
        finally:
            self.current = previous

    def node(self, obj):
        self.nodes.append((obj.nodeLabel, self.current))

    def relationship(self, a, b, label, kind):
        self.relationships.append((a.nodeLabel, label, b.nodeLabel, kind.value))

    def finish(self):
        pass


def run(enricher_cls, values, monkeypatch, recorder=None):
    monkeypatch.setattr(
        enricher_base, "open_recorder", lambda *a, **k: (recorder, None)
    )
    graph = MagicMock()
    enricher = enricher_cls("sketch", "scan", graph_service=graph)
    for module in ("to_lei", "to_parents", "to_children"):
        monkeypatch.setattr(
            f"flowsint_enrichers.organization.{module}.Logger", MagicMock()
        )
    return asyncio.run(enricher.execute(values)), graph


def test_the_three_enrichers_are_registered():
    for name in ("org_to_lei", "org_to_parents", "org_to_children"):
        assert ENRICHER_REGISTRY.get_enricher(name, "s", "s").name() == name


def test_fields_are_read_from_a_lei_record():
    fields = gleif.to_fields(record(PARENT, "Apple Inc.", "exception"))

    assert fields["lei"] == PARENT
    assert fields["legal_address"] == "One Apple Park Way, 95014, Cupertino, US-CA, US"
    assert fields["headquarters_address"] == "Cupertino"
    assert fields["founded"] == "1977-01-03"
    assert fields["registration_number"] == "806592"
    assert gleif.to_fields({"id": "X", "attributes": {}}) is None
    assert gleif.is_lei(PARENT) and not gleif.is_lei("806592")


def test_name_search_yields_candidates_linked_as_hypotheses(api, monkeypatch):
    table, calls = api
    table["/lei-records"] = [
        record(PARENT, "Apple Inc.", "exception"),
        record(CHILD, "APPLE ENERGY LLC", "declared"),
    ]
    recorder = FakeRecorder()

    results, _ = run(OrgToLeiEnricher, ["Apple"], monkeypatch, recorder)

    assert calls[0][1] == {"filter[entity.legalName]": "Apple", "page[size]": 10}
    assert [r.lei for r in results] == [PARENT, CHILD]
    assert recorder.relationships == [
        ("Apple", "POSSIBLY_SAME_AS", "Apple Inc.", "hypothesis"),
        ("Apple", "POSSIBLY_SAME_AS", "APPLE ENERGY LLC", "hypothesis"),
    ]
    url, meta = recorder.sources[0]
    assert url == f"{API}/lei-records"
    assert meta["publisher"] == "GLEIF" and meta["license"] == "CC0 1.0"
    assert all(source == url for _, source in recorder.nodes)


def test_parents_are_followed_when_declared(api, monkeypatch):
    table, _ = api
    table[f"/lei-records/{CHILD}"] = record(CHILD, "APPLE ENERGY LLC", "declared")
    table[f"/lei-records/{CHILD}/direct-parent"] = record(
        PARENT, "Apple Inc.", "exception"
    )
    table[f"/lei-records/{CHILD}/ultimate-parent"] = record(
        PARENT, "Apple Inc.", "exception"
    )
    recorder = FakeRecorder()

    results, _ = run(
        OrgToParentsEnricher,
        [{"name": "APPLE ENERGY LLC", "lei": CHILD}],
        monkeypatch,
        recorder,
    )

    assert [r.lei for r in results] == [PARENT, PARENT]
    assert recorder.relationships == [
        ("APPLE ENERGY LLC", "HAS_DIRECT_PARENT", "Apple Inc.", "fact"),
        ("APPLE ENERGY LLC", "HAS_ULTIMATE_PARENT", "Apple Inc.", "fact"),
    ]
    assert [url for url, _ in recorder.sources] == [
        f"{API}/lei-records/{CHILD}/direct-parent",
        f"{API}/lei-records/{CHILD}/ultimate-parent",
    ]


def test_a_reporting_exception_is_kept_as_a_property(api, monkeypatch):
    table, _ = api
    table[f"/lei-records/{PARENT}"] = record(PARENT, "Apple Inc.", "exception")
    for level in ("direct", "ultimate"):
        table[f"/lei-records/{PARENT}/{level}-parent-reporting-exception"] = {
            "attributes": {"lei": PARENT, "reason": "NO_KNOWN_PERSON"}
        }

    results, graph = run(
        OrgToParentsEnricher, [{"name": "Apple Inc.", "lei": PARENT}], monkeypatch
    )

    assert results == []
    written = graph.create_node_from_flowsint_type.call_args.kwargs["node_obj"]
    assert written.direct_parent_exception == "NO_KNOWN_PERSON"
    assert written.ultimate_parent_exception == "NO_KNOWN_PERSON"


def test_without_a_lei_nothing_is_queried(api, monkeypatch):
    _, calls = api

    for enricher in (OrgToParentsEnricher, OrgToChildrenEnricher):
        results, _ = run(enricher, ["Apple"], monkeypatch)
        assert results == []

    assert calls == []


def test_children_point_to_their_parent(api, monkeypatch):
    table, calls = api
    table[f"/lei-records/{PARENT}/direct-children"] = [
        record(CHILD, "APPLE ENERGY LLC", "declared")
    ]
    recorder = FakeRecorder()

    results, _ = run(
        OrgToChildrenEnricher,
        [Organization(name="Apple Inc.", lei=PARENT)],
        monkeypatch,
        recorder,
    )

    assert [r.lei for r in results] == [CHILD]
    assert calls[0][1] == {"page[size]": gleif.MAX_CHILDREN}
    assert recorder.relationships == [
        ("APPLE ENERGY LLC", "HAS_DIRECT_PARENT", "Apple Inc.", "fact")
    ]


def test_a_failing_api_is_logged_and_skipped(api, monkeypatch):
    def boom(self, path, params=None):
        raise RuntimeError("503")

    monkeypatch.setattr(GleifTool, "launch", boom)

    results, graph = run(OrgToLeiEnricher, ["Apple"], monkeypatch)

    assert results == []
    assert not graph.create_node_from_flowsint_type.called
