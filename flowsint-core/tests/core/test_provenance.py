"""What an enricher writes to the graph is also recorded as sourced assertions."""

import asyncio
import json
import uuid
from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from flowsint_core.core import enricher_base, provenance
from flowsint_core.core.enricher_base import Enricher
from flowsint_core.core.models import Base, Investigation, Sketch
from flowsint_types.domain import Domain
from flowsint_types.ip import Ip
from osiris_core import Kind, Reliability, Store
from osiris_core.models import Assertion, Source
from osiris_core.models import Base as OsirisBase

PURPOSE = "Verificare chi gestisce l'infrastruttura del dominio example.org."


class DomainToIp(Enricher):
    InputType = Domain
    OutputType = Ip

    @classmethod
    def name(cls) -> str:
        return "domain_to_ip"

    @classmethod
    def category(cls) -> str:
        return "Domain"

    @classmethod
    def key(cls) -> str:
        return "domain"

    async def scan(self, data):
        for domain in data:
            ip = Ip(address="93.184.216.34")
            self.create_node(domain)
            self.create_node(ip)
            self.create_node(ip)  # the same fact twice is recorded once
            self.create_relationship(domain, ip, "RESOLVES_TO")
        return []


@pytest.fixture
def world(tmp_path, monkeypatch):
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    OsirisBase.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr("flowsint_core.core.postgre_db.SessionLocal", factory)
    monkeypatch.setenv("OSIRIS_ARCHIVE_DIR", str(tmp_path / "archive"))
    monkeypatch.setattr(provenance, "Logger", MagicMock())
    monkeypatch.setattr(enricher_base, "Logger", MagicMock())

    session = factory()
    investigation = Investigation(id=uuid.uuid4(), name="Alfa")
    sketch = Sketch(id=uuid.uuid4(), title="Board", investigation_id=investigation.id)
    session.add_all([investigation, sketch])
    session.commit()
    store = Store(session=session, archive_dir=tmp_path / "archive")
    return store, session, str(investigation.id), str(sketch.id)


def _run(sketch_id):
    enricher = DomainToIp(sketch_id, "scan-1", graph_service=MagicMock())
    asyncio.run(enricher.execute(["example.org"]))


def test_nodes_and_relationships_become_sourced_assertions(world):
    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )

    _run(sketch_id)

    rows = session.query(Assertion).filter_by(case_id=case.id).all()
    facts = {(a.entity_id, a.prop, a.value) for a in rows}
    assert ("domain:example.org", "domain", "example.org") in facts
    assert ("ip:93.184.216.34", "address", "93.184.216.34") in facts
    assert ("domain:example.org", "rel:RESOLVES_TO", "ip:93.184.216.34") in facts
    assert len(rows) == len(facts)

    sources = session.query(Source).filter_by(case_id=case.id).all()
    assert len(sources) == 1 and {a.source_id for a in rows} == {sources[0].id}
    assert sources[0].publisher == "domain_to_ip"
    archived = json.loads(store.read_archived(sources[0]))
    assert archived["module"] == "domain_to_ip"
    assert {
        "from": "domain:example.org",
        "to": "ip:93.184.216.34",
        "relationship": "RESOLVES_TO",
    } in archived["produced"]


def test_without_a_case_the_enricher_runs_and_records_nothing(world):
    _, session, _, sketch_id = world

    _run(sketch_id)

    assert session.query(Assertion).count() == 0
    assert session.query(Source).count() == 0


def test_a_closed_case_records_nothing(world):
    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )
    store.close_case(case.id)

    _run(sketch_id)

    assert session.query(Assertion).count() == 0


def test_a_recording_failure_does_not_stop_the_enricher(world, monkeypatch):
    store, session, investigation_id, sketch_id = world
    store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )
    monkeypatch.setattr(
        provenance.Recorder, "node", MagicMock(side_effect=RuntimeError("boom"))
    )
    graph = MagicMock()
    enricher = DomainToIp(sketch_id, "scan-1", graph_service=graph)

    asyncio.run(enricher.execute(["example.org"]))

    assert graph.create_node_from_flowsint_type.call_count == 3
    assert enricher_base.Logger.error.called


def test_expiry_clears_the_graph_then_the_case(world):
    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )
    _run(sketch_id)
    cleared = []
    after_expiry = date.today() + timedelta(days=31)

    purged = provenance.purge_expired_cases(
        session, clear_graph=cleared.append, today=after_expiry
    )

    assert purged == [case.id]
    assert cleared == [sketch_id]
    assert session.query(Assertion).count() == 0
    assert session.query(Source).count() == 0


def test_a_graph_failure_leaves_the_case_for_the_next_run(world):
    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )
    _run(sketch_id)
    case_id = case.id

    def broken(_sketch_id):
        raise RuntimeError("neo4j down")

    purged = provenance.purge_expired_cases(
        session, clear_graph=broken, today=date.today() + timedelta(days=31)
    )

    assert purged == []
    assert session.query(Assertion).filter_by(case_id=case_id).count() > 0
    assert store.get_case(case_id).status.value == "open"


class Lookup(DomainToIp):
    """An enricher that attributes what it finds to the raw reply it got."""

    async def scan(self, data):
        for domain in data:
            with self.evidence(
                "https://registry.example/api?q=example.org",
                b'{"raw": "reply"}',
                publisher="Registry",
                license="CC0 1.0",
                reliability=Reliability.B,
            ):
                ip = Ip(address="93.184.216.34")
                self.create_node(ip)
                self.create_relationship(domain, ip, "MAYBE", hypothesis=True)
            self.create_node(domain)
        return []


def test_evidence_attributes_assertions_to_the_archived_reply(world):
    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )

    enricher = Lookup(sketch_id, "scan-1", graph_service=MagicMock())
    asyncio.run(enricher.execute(["example.org"]))

    reply = session.query(Source).filter_by(publisher="Registry").one()
    assert reply.url == "https://registry.example/api?q=example.org"
    assert reply.reliability is Reliability.B and reply.license == "CC0 1.0"
    assert store.read_archived(reply) == b'{"raw": "reply"}'

    rows = session.query(Assertion).filter_by(case_id=case.id).all()
    by_source = {(a.entity_id, a.prop): a for a in rows}
    assert by_source[("ip:93.184.216.34", "address")].source_id == reply.id
    link = by_source[("domain:example.org", "rel:MAYBE")]
    assert link.source_id == reply.id and link.kind is Kind.HYPOTHESIS
    # outside the block, the run itself is the source again
    assert by_source[("domain:example.org", "domain")].source_id != reply.id


def test_evidence_is_a_no_op_without_a_case(world):
    _, session, _, sketch_id = world
    graph = MagicMock()

    asyncio.run(
        Lookup(sketch_id, "scan-1", graph_service=graph).execute(["example.org"])
    )

    assert graph.create_node_from_flowsint_type.call_count == 2
    assert session.query(Source).count() == 0


def _hypothesis(store, case, prop, value="organization:Alfa S.p.A."):
    return store.assert_(
        case.id, "organization:Alfa", "Organization", prop, value, kind=Kind.HYPOTHESIS
    )


def test_a_rejected_link_is_retired_from_the_graph(world):
    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )
    hyp = _hypothesis(store, case, "rel:TENDERED_IN", "tender:1-2025")
    reviewed = store.review_hypothesis(case.id, hyp.id, confirmed=False)
    calls = []

    def run(sketch, query, params):
        calls.append((sketch, query, params))
        return [{"changed": 1}]

    assert provenance.reflect_review(session, investigation_id, reviewed, run) == 1
    sketch, query, params = calls[0]
    assert sketch == sketch_id and query == provenance.RETIRE_EDGE
    assert params["from_type"] == "Organization"
    assert (params["from_label"], params["rel_label"], params["to_label"]) == (
        "Alfa",
        "TENDERED_IN",
        "1-2025",
    )
    assert params["sketch_id"] == sketch_id


def test_a_confirmed_identity_replaces_the_tentative_edge(world):
    store, session, investigation_id, _ = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )
    hyp = _hypothesis(store, case, "rel:POSSIBLY_SAME_AS")
    reviewed = store.review_hypothesis(case.id, hyp.id, confirmed=True)
    calls = []

    def run(sketch, query, params):
        calls.append((query, params))
        return [{"changed": 1}]

    assert provenance.reflect_review(session, investigation_id, reviewed, run) == 1
    query, params = calls[0]
    assert query == provenance.REPLACE_EDGE and params["new_label"] == "SAME_AS"


def test_other_outcomes_leave_the_graph_alone(world):
    store, session, investigation_id, _ = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )
    pending = _hypothesis(store, case, "rel:TENDERED_IN", "tender:1-2025")
    kept = _hypothesis(store, case, "rel:TENDERED_IN", "tender:2-2025")
    kept = store.review_hypothesis(case.id, kept.id, confirmed=True)
    rejected = _hypothesis(store, case, "rel:TENDERED_IN", "tender:3-2025")
    rejected = store.review_hypothesis(case.id, rejected.id, confirmed=False)

    def broken(sketch, query, params):
        raise RuntimeError("neo4j down")

    never = MagicMock()
    assert provenance.reflect_review(session, investigation_id, pending, never) == 0
    assert provenance.reflect_review(session, investigation_id, kept, never) == 0
    assert not never.called
    # a graph failure is logged, the review stands
    assert provenance.reflect_review(session, investigation_id, rejected, broken) == 0
    assert store.hypotheses(case.id)[2].review == "rejected"


def test_a_watch_reruns_its_module_through_the_case(world):
    from flowsint_core.core import monitor

    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )
    src = store.add_source(case.id, "https://example.org/rdap", b"r")
    watch = store.add_watch(case.id, sketch_id, "domain_to_registration", "alfa.it")
    values = iter(["Vecchio S.r.l.", "Vecchio S.r.l.", "Nuovo S.r.l."])

    def runner(w):
        assert (w.module, w.target) == ("domain_to_registration", "alfa.it")
        store.assert_(
            case.id,
            "domain:alfa.it",
            "Domain",
            "registrar",
            next(values),
            source_id=src.id,
        )

    first = monitor.run_watch(session, watch.id, runner)
    second = monitor.run_watch(session, watch.id, runner)
    third = monitor.run_all_watches(session, runner)[0]

    assert (first["changes"], second["changes"], third["changes"]) == (0, 0, 1)
    assert store.watches(case.id)[0].last_changes == [
        {"entity": "domain:alfa.it", "prop": "registrar", "value": "Nuovo S.r.l."}
    ]
    queries = [e for e in store.audit(case.id) if e.action == "query"]
    assert [q.module for q in queries] == ["monitor:domain_to_registration"] * 3


def test_a_watch_survives_errors_and_stops_with_the_case(world):
    from flowsint_core.core import monitor

    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )
    watch = store.add_watch(case.id, sketch_id, "domain_to_registration", "alfa.it")

    def broken(w):
        raise RuntimeError("timeout")

    failed = monitor.run_watch(session, watch.id, broken)
    assert failed["error"] == "timeout"
    assert store.watches(case.id)[0].last_error == "timeout"

    store.close_case(case.id)
    skipped = monitor.run_watch(session, watch.id, broken)
    assert "skipped" in skipped
    assert monitor.run_watch(session, "missing")["skipped"]


def test_a_role_keeps_its_period_and_enters_the_timeline(world):
    from flowsint_types.organization import Organization
    from flowsint_types.public_role import Officeholder
    from osiris_core.report import timeline

    class OrgToOfficers(DomainToIp):
        InputType = Organization
        OutputType = Officeholder

        @classmethod
        def name(cls) -> str:
            return "org_to_officers"

        @classmethod
        def key(cls) -> str:
            return "name"

        async def scan(self, data):
            holder = Officeholder(name="Anna Rossi")
            self.create_node(holder)
            for start, end in (
                (date(2014, 5, 9), date(2017, 5, 8)),
                (date(2020, 1, 1), None),
                (date(2020, 1, 1), None),
            ):
                self.create_relationship(
                    holder, data[0], "CHAIRS", valid_from=start, valid_to=end
                )
            return []

    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )

    enricher = OrgToOfficers(sketch_id, "scan-1", graph_service=MagicMock())
    asyncio.run(enricher.execute(["Alfa"]))

    terms = sorted(
        (a.valid_from, a.valid_to)
        for a in session.query(Assertion).filter_by(case_id=case.id, prop="rel:CHAIRS")
    )
    assert terms == [(date(2014, 5, 9), date(2017, 5, 8)), (date(2020, 1, 1), None)]
    events = [(e.day, e.what) for e in timeline(store, case.id)]
    assert events == [
        ("2014-05-09", "presidente di → Alfa"),
        ("2020-01-01", "presidente di → Alfa"),
    ]


def test_a_module_outside_the_perimeter_warns_in_the_log_and_still_runs(world):
    class Flagged(DomainToIp):
        OUT_OF_SCOPE = "può restituire dati di intestatari."

    store, session, investigation_id, sketch_id = world
    case = store.open_case(
        "Alfa",
        PURPOSE,
        date.today() + timedelta(days=30),
        investigation_id=investigation_id,
    )

    asyncio.run(
        Flagged(sketch_id, "scan-1", graph_service=MagicMock()).execute(["example.org"])
    )

    messages = [
        call.args[1]["message"]
        for call in enricher_base.Logger.method_calls
        if call.args and isinstance(call.args[1], dict)
    ]
    assert any(m.startswith("[FUORI PERIMETRO] domain_to_ip") for m in messages)
    assert session.query(Assertion).filter_by(case_id=case.id).count() > 0
    assert DomainToIp.OUT_OF_SCOPE is None
