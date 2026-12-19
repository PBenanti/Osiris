"""ANAC awards enricher, against a small archive loaded in a local database."""

import asyncio
from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from flowsint_core.core import anac, enricher_base
from flowsint_enrichers import ENRICHER_REGISTRY
from flowsint_enrichers.organization import to_italian_awards
from flowsint_enrichers.organization.to_italian_awards import (
    OrgToItalianAwardsEnricher,
)

AWARDEES = (
    "cig;ruolo;codice_fiscale;denominazione;id_aggiudicazione\n"
    "A000000001;MANDATARIA;01234567890;ALFA COSTRUZIONI S.P.A.;11\n"
    "A000000003;;09999999999;ALFA COSTRUZIONI GENERALI SRL;13\n"
)
AWARDS = (
    "cig;data_aggiudicazione_definitiva;esito;importo_aggiudicazione;id_aggiudicazione\n"
    "A000000001;2023-05-04;Aggiudicata;150000.50;11\n"
)


class FakeRecorder:
    def __init__(self):
        self.sources = []
        self.relationships = []

    @contextmanager
    def evidence(self, url, content, **meta):
        self.sources.append((url, content, meta))
        yield

    def node(self, obj):
        pass

    def relationship(self, a, b, label, kind):
        self.relationships.append((a.nodeLabel, label, b.nodeLabel, kind.value))

    def finish(self):
        pass


@pytest.fixture
def database(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'anac.db'}")
    anac.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    monkeypatch.setattr(to_italian_awards, "open_session", factory)
    monkeypatch.setattr(enricher_base, "Logger", MagicMock())
    log = MagicMock()
    monkeypatch.setattr(to_italian_awards, "Logger", log)

    def load():
        for name, text in (
            ("aggiudicatari.csv", AWARDEES),
            ("aggiudicazioni.csv", AWARDS),
        ):
            path = tmp_path / name
            path.write_text(text, encoding="utf-8")
            anac.import_file(factory(), path)

    return load, log


def run(values, monkeypatch, recorder=None):
    monkeypatch.setattr(
        enricher_base, "open_recorder", lambda *a, **k: (recorder, None)
    )
    enricher = OrgToItalianAwardsEnricher("sketch", "scan", graph_service=MagicMock())
    return asyncio.run(enricher.execute(values))


def test_is_registered():
    enricher = ENRICHER_REGISTRY.get_enricher("org_to_italian_awards", "s", "s")
    assert enricher.name() == "org_to_italian_awards"


def test_without_an_archive_it_says_what_to_do(database, monkeypatch):
    _, log = database

    assert run(["Alfa Costruzioni S.p.A."], monkeypatch) == []
    assert "import aggiudicatari_csv.zip" in log.warn.call_args.args[1]["message"]


def test_awards_by_name_separate_the_company_from_its_lookalike(database, monkeypatch):
    load, _ = database
    load()
    recorder = FakeRecorder()

    results = run(["Alfa Costruzioni S.p.A."], monkeypatch, recorder)

    assert [(t.publication_number, t.value, t.publication_date) for t in results] == [
        ("A000000001", "150000.50", "2023-05-04"),
        ("A000000003", None, None),
    ]
    assert results[0].awardee_role == "MANDATARIA" and results[0].source == "ANAC"
    assert recorder.relationships == [
        ("Alfa Costruzioni S.p.A.", "AWARDED", "A000000001", "fact"),
        ("Alfa Costruzioni S.p.A.", "AWARDED", "A000000003", "hypothesis"),
    ]
    url, content, meta = recorder.sources[0]
    assert url.endswith("/dataset/aggiudicatari")
    assert meta["license"] == "CC BY-SA 4.0"
    assert b"aggiudicatari.csv" in content and b"A000000001" in content


def test_a_tax_code_finds_exactly_the_company(database, monkeypatch):
    load, _ = database
    load()
    recorder = FakeRecorder()

    results = run(
        [{"name": "Nome scritto diversamente", "tax_code": "01234567890"}],
        monkeypatch,
        recorder,
    )

    assert [t.publication_number for t in results] == ["A000000001"]
    assert recorder.relationships[0][3] == "fact"
