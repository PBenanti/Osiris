"""OpenSanctions screening of organizations.

Results are shaped like https://api.opensanctions.org/match/default responses.
No network: OpenSanctionsTool.launch is replaced by a canned reply.
"""

import asyncio
import json
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from tools.organizations import opensanctions
from tools.organizations.opensanctions import API, OpenSanctionsTool, Reply

from flowsint_core.core import enricher_base
from flowsint_enrichers import ENRICHER_REGISTRY
from flowsint_enrichers.organization.to_sanctions import OrgToSanctionsEnricher

LISTED = {
    "id": "NK-abc",
    "caption": "Stroygazmontazh",
    "schema": "Company",
    "properties": {
        "topics": ["sanction", "debarment"],
        "programId": ["EU-UKR", "US-RUSHAR"],
        "country": ["ru"],
        "leiCode": ["253400V1H6ART1UQ0N98"],
    },
    "datasets": ["us_ofac_sdn", "eu_fsf"],
    "target": True,
    "score": 0.92,
    "match": True,
}
PERSON = {"id": "NK-p", "caption": "Someone", "schema": "Person", "score": 0.8}


class FakeRecorder:
    def __init__(self):
        self.sources = []
        self.relationships = []
        self.nodes = []

    @contextmanager
    def evidence(self, url, content, **meta):
        self.sources.append((url, content, meta))
        yield

    def node(self, obj):
        self.nodes.append(obj)

    def relationship(self, a, b, label, kind):
        self.relationships.append((a.nodeLabel, label, b.nodeLabel, kind.value))

    def finish(self):
        pass


@pytest.fixture
def api(monkeypatch):
    calls = []
    state = {"results": [LISTED, PERSON]}

    def launch(self, api_key, properties):
        calls.append((api_key, properties))
        raw = json.dumps({"request": properties, "response": state}).encode()
        return Reply(url=f"{API}/match/default", raw=raw, results=state["results"])

    monkeypatch.setattr(OpenSanctionsTool, "launch", launch)
    monkeypatch.setattr(enricher_base, "Logger", MagicMock())
    monkeypatch.setattr(
        "flowsint_enrichers.organization.to_sanctions.Logger", MagicMock()
    )
    monkeypatch.delenv("OPENSANCTIONS_API_KEY", raising=False)
    return calls, state


def run(values, monkeypatch, recorder=None, key="secret-key"):
    monkeypatch.setattr(
        enricher_base, "open_recorder", lambda *a, **k: (recorder, None)
    )
    graph = MagicMock()
    vault = MagicMock()
    vault.get_secret.side_effect = lambda name: (
        key if name == "OPENSANCTIONS_API_KEY" else None
    )
    enricher = OrgToSanctionsEnricher(
        "sketch", "scan", vault=vault, graph_service=graph
    )
    return asyncio.run(enricher.execute(values)), graph


def test_is_registered_and_declares_its_key():
    enricher = ENRICHER_REGISTRY.get_enricher("org_to_sanctions", "s", "s")
    assert enricher.name() == "org_to_sanctions"
    assert OrgToSanctionsEnricher.get_params_schema()[0]["type"] == "vaultSecret"


def test_query_uses_what_is_known_about_the_organization():
    assert opensanctions.query_properties("Alfa") == {"name": ["Alfa"]}
    assert opensanctions.query_properties("Alfa", "L" * 20, "US-CA") == {
        "name": ["Alfa"],
        "leiCode": ["L" * 20],
        "jurisdiction": ["US"],
    }


def test_a_listing_becomes_a_candidate_linked_as_hypothesis(api, monkeypatch):
    calls, _ = api
    recorder = FakeRecorder()

    results, _ = run(
        [{"name": "SGM", "lei": "L" * 20, "jurisdiction": "RU"}], monkeypatch, recorder
    )

    assert calls == [
        ("secret-key", {"name": ["SGM"], "leiCode": ["L" * 20], "jurisdiction": ["RU"]})
    ]
    assert len(results) == 1  # the Person result is left out
    hit = results[0]
    assert hit.name == "Stroygazmontazh"
    assert hit.watchlist_topics == "debarment, sanction"
    assert hit.watchlist_programs == "EU-UKR, US-RUSHAR"
    assert hit.watchlist_datasets == "eu_fsf, us_ofac_sdn"
    assert hit.watchlist_target is True and hit.match_score == 0.92
    assert hit.opensanctions_url == "https://www.opensanctions.org/entities/NK-abc/"
    assert recorder.relationships == [
        ("SGM", "POSSIBLY_SAME_AS", "Stroygazmontazh", "hypothesis")
    ]


def test_the_archived_reply_never_contains_the_key(api, monkeypatch):
    recorder = FakeRecorder()

    run(["SGM"], monkeypatch, recorder)

    url, content, meta = recorder.sources[0]
    assert url == f"{API}/match/default"
    assert b"secret-key" not in content
    assert meta["publisher"] == "OpenSanctions" and meta["license"] == "CC BY-NC 4.0"


def test_without_a_key_nothing_is_queried(api, monkeypatch):
    calls, _ = api

    results, graph = run(["SGM"], monkeypatch, key=None)

    assert results == [] and calls == []
    assert not graph.create_node_from_flowsint_type.called


def test_no_listing_yields_nothing_but_is_still_archived(api, monkeypatch):
    _, state = api
    state["results"] = []
    recorder = FakeRecorder()

    results, graph = run(["Onesta S.p.A."], monkeypatch, recorder)

    assert results == []
    assert not graph.create_node_from_flowsint_type.called
    assert len(recorder.sources) == 1
