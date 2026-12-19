"""The DOCX report: a valid Word package whose footnotes cite the sources."""

import io
import re
import zipfile
from datetime import date, timedelta
from xml.dom import minidom

import pytest

from osiris_core import Kind, Reliability, Store
from osiris_core.report import build_report, source_note, timeline

FUTURE = date.today() + timedelta(days=90)
PURPOSE = "Verificare la catena di controllo della società Alfa S.p.A."
ALFA = "organization:Alfa S.p.A."


@pytest.fixture
def store(tmp_path):
    return Store(f"sqlite:///{tmp_path / 'osiris.db'}", tmp_path / "archive")


def parts(docx: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(docx)) as archive:
        return {name: archive.read(name).decode() for name in archive.namelist()}


def text_of(xml: str) -> str:
    return "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", xml))


def filled(store):
    case = store.open_case("Alfa & <figli>", PURPOSE, FUTURE, scope="Registri")
    store.log_query(case.id, "org_to_lei", "Alfa")
    gleif = store.add_source(
        case.id,
        "https://api.gleif.org/api/v1/lei-records?x=1&y=2",
        b"{}",
        publisher="GLEIF",
        reliability=Reliability.B,
    )
    fact = store.assert_(case.id, ALFA, "Organization", "lei", "L1", source_id=gleif.id)
    store.assert_(
        case.id, ALFA, "Organization", "jurisdiction", "IT", source_id=gleif.id
    )
    store.assert_(
        case.id,
        "organization:Alfa",
        "Organization",
        "rel:POSSIBLY_SAME_AS",
        ALFA,
        source_id=gleif.id,
        kind=Kind.HYPOTHESIS,
    )
    store.assert_(
        case.id,
        ALFA,
        "Organization",
        "controlled_by",
        "Gamma",
        kind=Kind.INFERENCE,
        derived_from=[fact.id],
        confidence=0.6,
    )
    upload = store.add_source(case.id, "upload:verbale.txt", b"t")
    store.assert_(
        case.id,
        "domain:alfa.it",
        "Domain",
        "mentioned_in",
        "verbale.txt",
        source_id=upload.id,
        note="p. 2: «vedi alfa.it»",
    )
    return case


def test_the_package_is_a_well_formed_word_document(store):
    docx = parts(build_report(store, filled(store).id))

    assert set(docx) == {
        "[Content_Types].xml",
        "_rels/.rels",
        "word/document.xml",
        "word/_rels/document.xml.rels",
        "word/styles.xml",
        "word/settings.xml",
        "word/footnotes.xml",
    }
    for xml in docx.values():
        minidom.parseString(xml)
    assert 'w:w="11906" w:h="16838"' in docx["word/document.xml"]  # A4
    assert 'w:ascii="Garamond"' in docx["word/styles.xml"]
    assert '<w:jc w:val="both"/>' in docx["word/styles.xml"]


def test_every_reference_has_its_footnote_and_cites_the_source(store):
    docx = parts(build_report(store, filled(store).id))

    refs = re.findall(r'<w:footnoteReference w:id="(\d+)"/>', docx["word/document.xml"])
    notes = re.findall(r'<w:footnote w:id="(\d+)">', docx["word/footnotes.xml"])
    assert refs == notes == ["1", "2", "3"]
    notes_text = text_of(docx["word/footnotes.xml"])
    assert "GLEIF, https://api.gleif.org/api/v1/lei-records?x=1&amp;y=2" in notes_text
    assert "Affidabilità della fonte: B" in notes_text
    assert "Documento «verbale.txt», caricato il" in notes_text
    assert "SHA-256" in notes_text


def test_facts_inferences_and_hypotheses_are_told_apart(store):
    body = text_of(parts(build_report(store, filled(store).id))["word/document.xml"])

    assert "Alfa &amp; &lt;figli&gt;" in body
    assert "LEI: L1; giurisdizione: IT." in body
    assert "Ipotesi da verificare. forse coincide con → Alfa S.p.A." in body
    assert "S.p.A.." not in body
    assert "Inferenza. controlled_by: Gamma (confidenza 60%)." in body
    assert "citata in: verbale.txt (p. 2: «vedi alfa.it»)." in body
    assert body.index("Organizzazioni") < body.index("Domini")
    assert "Catena del registro delle interrogazioni: integra." in body
    assert "interrogazione" in body and "org_to_lei" in body


def test_an_empty_case_still_yields_a_report(store):
    case = store.open_case("Vuoto", PURPOSE, FUTURE)

    body = text_of(parts(build_report(store, case.id))["word/document.xml"])

    assert "Nessuna asserzione registrata." in body
    assert "Nessuna fonte registrata." in body


def test_enricher_runs_are_cited_by_name(store):
    case = store.open_case("Alfa", PURPOSE, FUTURE)
    run = store.add_source(case.id, "osiris:enricher/domain_to_dns?scan=1", b"x")

    assert source_note(run).startswith("Raccolta «domain_to_dns» del ")
    with pytest.raises(ValueError):
        build_report(store, "missing")


def test_reviewed_hypotheses_show_their_outcome(store):
    case = filled(store)
    hyp = store.hypotheses(case.id)[0]
    store.review_hypothesis(case.id, hyp.id, confirmed=True, note="stesso LEI")
    other = store.assert_(
        case.id,
        ALFA,
        "Organization",
        "rel:TENDERED_IN",
        "tender:1-2025",
        kind=Kind.HYPOTHESIS,
    )
    store.review_hypothesis(case.id, other.id, confirmed=False, note="omonimia")

    body = text_of(parts(build_report(store, case.id))["word/document.xml"])

    assert "Ipotesi confermata. forse coincide con → Alfa S.p.A." in body
    assert (
        "Inferenza. coincide con → Alfa S.p.A. (confermata da chi indaga: "
        "stesso LEI) (confidenza 90%)." in body
    )
    assert "Ipotesi scartata. offerente in → 1-2025 (motivo: omonimia)." in body
    assert "di cui 0 ancora da vagliare" in body
    assert "ipotesi confermata" in body and "ipotesi scartata" in body


def test_the_timeline_orders_every_dated_assertion(store):
    case = store.open_case("Alfa", PURPOSE, FUTURE)
    src = store.add_source(case.id, "https://example.org/r", publisher="GLEIF")
    store.assert_(
        case.id, ALFA, "Organization", "founded", "1998-05-04", source_id=src.id
    )
    store.assert_(
        case.id, ALFA, "Organization", "founded", "1998-05-04", source_id=src.id
    )
    store.assert_(case.id, ALFA, "Organization", "lei", "L1", source_id=src.id)
    store.assert_(
        case.id,
        "domain:alfa.it",
        "Domain",
        "registered_on",
        "1997-01-10",
        source_id=src.id,
    )
    store.assert_(
        case.id,
        "file:v.txt",
        "File",
        "mentions_date",
        "2024-03-12",
        source_id=src.id,
        note="p. 1: «il 12 marzo»",
    )
    store.assert_(
        case.id,
        ALFA,
        "Organization",
        "director",
        "Bianchi",
        source_id=src.id,
        valid_from=date(2023, 7, 1),
    )
    store.assert_(case.id, ALFA, "Organization", "odd", "2024-99-99", source_id=src.id)
    gone = store.assert_(
        case.id, ALFA, "Organization", "sold_on", "2020-01-01", kind=Kind.HYPOTHESIS
    )
    store.review_hypothesis(case.id, gone.id, confirmed=False)

    events = timeline(store, case.id)

    assert [(e.day, e.entity_id, e.what) for e in events] == [
        ("1997-01-10", "domain:alfa.it", "dominio registrato il"),
        ("1998-05-04", ALFA, "costituita il"),
        ("2023-07-01", ALFA, "director: Bianchi"),
        ("2024-03-12", "file:v.txt", "data citata"),
    ]
    assert events[0].source == "GLEIF" and events[3].note == "p. 1: «il 12 marzo»"
    body = text_of(parts(build_report(store, case.id))["word/document.xml"])
    assert body.index("Cronologia") < body.index("Entità")
    assert "10/01/1997" in body


def test_a_case_without_dates_has_no_timeline_section(store):
    case = store.open_case("Vuoto", PURPOSE, FUTURE)

    assert timeline(store, case.id) == []
    body = text_of(parts(build_report(store, case.id))["word/document.xml"])
    assert "Cronologia" not in body
