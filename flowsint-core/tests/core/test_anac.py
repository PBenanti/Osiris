"""ANAC open-data import and lookup, on files shaped like the published CSVs."""

import zipfile

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from flowsint_core.core import anac
from flowsint_core.core.anac import AnacError, find_awards, import_file, status

AWARDEES = (
    "cig;ruolo;codice_fiscale;denominazione;tipo_soggetto;id_aggiudicazione\n"
    'A000000001;MANDATARIA;01234567890;"ALFA COSTRUZIONI S.P.A.";Impresa;11\n'
    "A000000002;;01234567890;Alfa Costruzioni SpA;Impresa;12\n"
    "A000000003;;09999999999;ALFA COSTRUZIONI GENERALI SRL;Impresa;13\n"
    ";;;riga senza cig;;\n"
    "A000000004;;05555555555;BETA SERVIZI SRL;Impresa;14\n"
)
AWARDS = (
    "cig,data_aggiudicazione_definitiva,esito,importo_aggiudicazione,id_aggiudicazione\n"
    "A000000001,2023-05-04,Aggiudicata,150000.50,11\n"
    "A000000002,2024-01-15 00:00:00,Aggiudicata,20000,12\n"
)


@pytest.fixture
def session():
    engine = create_engine("sqlite:///:memory:")
    anac.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def write(tmp_path, name, text):
    path = tmp_path / name
    if name.endswith(".zip"):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr(name.replace(".zip", ".csv"), text)
    else:
        path.write_text(text, encoding="utf-8")
    return path


def test_both_layouts_are_recognised_from_their_header(session, tmp_path):
    a = import_file(session, write(tmp_path, "aggiudicatari_csv.zip", AWARDEES))
    b = import_file(session, write(tmp_path, "aggiudicazioni_csv.csv", AWARDS))

    assert (a["kind"], a["rows"], a["delta"]) == ("aggiudicatari", 4, 0)
    assert (b["kind"], b["rows"]) == ("aggiudicazioni", 2)
    assert len(a["sha256"]) == 64
    state = status(session)
    assert state["aggiudicatari"]["rows"] == 4
    assert state["aggiudicazioni"]["last_file"] == "aggiudicazioni_csv.csv"


def test_an_unknown_layout_is_refused_with_its_columns(session, tmp_path):
    with pytest.raises(AnacError, match="colonna_ignota"):
        import_file(session, write(tmp_path, "x.csv", "colonna_ignota;altra\n1;2\n"))
    with pytest.raises(AnacError):
        import_file(session, write(tmp_path, "vuoto.csv", ""))
    with pytest.raises(AnacError):
        import_file(session, tmp_path / "missing.zip")


def test_awards_are_found_by_tax_code_with_date_and_amount(session, tmp_path):
    import_file(session, write(tmp_path, "aggiudicatari_csv.zip", AWARDEES))
    import_file(session, write(tmp_path, "aggiudicazioni_csv.csv", AWARDS))

    found = find_awards(session, "qualunque nome", tax_code="01234567890")

    assert [(r["cig"], r["data_aggiudicazione"], r["importo"]) for r in found] == [
        ("A000000001", "2023-05-04", "150000.50"),
        ("A000000002", "2024-01-15", "20000"),
    ]
    assert found[0]["ruolo"] == "MANDATARIA" and all(r["exact"] for r in found)


def test_a_name_search_tells_exact_from_lookalike(session, tmp_path):
    import_file(session, write(tmp_path, "aggiudicatari_csv.zip", AWARDEES))

    found = find_awards(session, "Alfa Costruzioni S.p.A.")

    assert [(r["cig"], r["exact"]) for r in found] == [
        ("A000000001", True),
        ("A000000002", True),
        ("A000000003", False),
    ]
    assert anac.normalize("Alfa S.p.A.") == anac.normalize("ALFA SPA") == "alfa spa"
    assert anac.core_name("alfa costruzioni spa") == "alfa costruzioni"
    assert anac.core_name("spa") == "spa"
    assert found[0]["importo"] is None  # awards file not loaded
    assert find_awards(session, "Gamma") == []
    assert find_awards(session, "  ") == []


def test_a_full_file_replaces_and_a_delta_only_touches_its_cigs(session, tmp_path):
    import_file(session, write(tmp_path, "aggiudicatari_csv.zip", AWARDEES))
    delta = (
        "cig;ruolo;codice_fiscale;denominazione;tipo_soggetto;id_aggiudicazione\n"
        "A000000004;;07777777777;BETA SERVIZI NUOVA SRL;Impresa;14\n"
        "A000000009;;01234567890;ALFA COSTRUZIONI S.P.A.;Impresa;19\n"
    )
    summary = import_file(
        session, write(tmp_path, "20260901-aggiudicatari_csv.zip", delta)
    )

    assert summary["delta"] == 1
    assert status(session)["aggiudicatari"]["rows"] == 5
    assert [r["denominazione"] for r in find_awards(session, "Beta")] == [
        "BETA SERVIZI NUOVA SRL"
    ]
    assert len(find_awards(session, "x", tax_code="01234567890")) == 3

    import_file(session, write(tmp_path, "aggiudicatari_csv.csv", AWARDEES))
    assert status(session)["aggiudicatari"]["rows"] == 4


def test_unmapped_columns_are_kept(session, tmp_path):
    import_file(session, write(tmp_path, "aggiudicatari_csv.zip", AWARDEES))

    row = session.execute(anac.awardees.select()).first()

    assert row.extra == {"tipo_soggetto": "Impresa"}
    assert row.denominazione_norm == "alfa costruzioni spa"
