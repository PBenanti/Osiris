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
