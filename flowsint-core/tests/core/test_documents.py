"""Document ingestion: text extraction, rule-based mentions, sourced assertions."""

import io
import zipfile
from datetime import date, timedelta
from unittest.mock import MagicMock

import pytest

from flowsint_core.core import documents
from flowsint_core.core.documents import (
    UnsupportedDocument,
    extract_mentions,
    extract_text,
    ingest,
)
from osiris_core import CaseNotCollectable, Store
from osiris_core.models import Assertion, Source

TEXT = """Verbale del 12 marzo 2024.
La Alfa Costruzioni S.p.A. e la Beta Servizi S.r.l. hanno costituito il
consorzio con Gamma Holding GmbH. Il sito alfa-costruzioni.it risponde
dall'indirizzo 93.184.216.34; vedi anche allegato.pdf e report.docx.
Alfa Costruzioni S.p.A. ha firmato il 03/04/2024. Mario Rossi era presente.
Contatto: info@alfa-costruzioni.it, versione 1.2.3.4567 del 2024-05-06."""


def by_kind(mentions, kind):
    return sorted(m.value for m in mentions if m.kind == kind)


def test_organizations_are_found_by_their_legal_form():
    mentions = extract_mentions([TEXT])

    assert by_kind(mentions, "organization") == [
        "Alfa Costruzioni S.p.A.",
        "Beta Servizi S.r.l.",
        "Gamma Holding GmbH",
    ]
    alfa = next(m for m in mentions if m.value == "Alfa Costruzioni S.p.A.")
    assert alfa.count == 2 and alfa.page == 1 and "consorzio" in alfa.snippet


def test_people_and_file_names_are_left_out():
    mentions = extract_mentions([TEXT])

    assert not any("Rossi" in m.value for m in mentions)
    assert by_kind(mentions, "domain") == ["alfa-costruzioni.it"]
    assert by_kind(mentions, "ip") == ["93.184.216.34"]


def test_dates_are_normalized():
    assert by_kind(extract_mentions([TEXT]), "date") == [
        "2024-03-12",
        "2024-04-03",
        "2024-05-06",
    ]
    assert by_kind(extract_mentions(["On March 5, 2023 and 31/02/2023x"]), "date") == [
        "2023-03-05"
    ]
    assert extract_mentions(["il 45/13/2024"]) == []


def test_mentions_remember_their_page():
    mentions = extract_mentions(["nulla", "Delta Energia S.r.l. opera qui"])

    assert [(m.value, m.page) for m in mentions] == [("Delta Energia S.r.l.", 2)]


def _docx(text):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "word/document.xml",
            f"<w:document><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>seconda riga</w:t></w:r></w:p></w:body></w:document>",
        )
    return buffer.getvalue()


def _pdf(lines):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    writer = PdfWriter()
    for line in lines:
        page = writer.add_blank_page(width=595, height=842)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 50 780 Td ({line}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def test_text_is_read_from_each_format():
    assert extract_text("a.txt", "Città".encode()) == ["Città"]
    assert extract_text("a.txt", "Città".encode("cp1252")) == ["Città"]
    assert "Alfa S.p.A." in extract_text("a.docx", _docx("Alfa S.p.A."))[0]
    assert "seconda riga" in extract_text("a.docx", _docx("x"))[0]
    html = b"<html><style>p{}</style><p>Alfa S.p.A.</p><script>x()</script></html>"
    assert extract_text("a.html", html)[0].strip() == "Alfa S.p.A."
    pages = extract_text("a.pdf", _pdf(["Alfa Costruzioni S.p.A.", "pagina due"]))
    assert len(pages) == 2 and "Alfa Costruzioni" in pages[0]


def test_unsupported_or_broken_documents_are_refused():
    with pytest.raises(UnsupportedDocument):
        extract_text("a.exe", b"x")
    with pytest.raises(UnsupportedDocument):
        extract_text("a.pdf", b"not a pdf")
    with pytest.raises(UnsupportedDocument):
        extract_text("a.docx", b"not a zip")
    with pytest.raises(UnsupportedDocument):
        extract_text("a.txt", b"x" * (documents.MAX_BYTES + 1))


@pytest.fixture
def store(tmp_path):
    return Store(f"sqlite:///{tmp_path / 'osiris.db'}", tmp_path / "archive")


@pytest.fixture
def case(store):
    return store.open_case(
        "Alfa",
        "Verificare i rapporti tra le società citate nel verbale.",
        date.today() + timedelta(days=30),
    )


def test_ingest_archives_the_document_and_sources_every_mention(store, case):
    graph = MagicMock()

    result = ingest(store, case.id, "verbale.txt", TEXT.encode(), graph=graph)

    assert result.counts == {"organization": 3, "domain": 1, "ip": 1, "date": 3}
    assert result.pages == 1
    with store._read() as s:
        source = s.get(Source, result.source_id)
        assert store.read_archived(source) == TEXT.encode()
        rows = s.query(Assertion).filter_by(case_id=case.id).all()
    assert {r.source_id for r in rows} == {result.source_id}
    facts = {(r.entity_id, r.prop, r.value) for r in rows}
    assert (
        "file:verbale.txt",
        "rel:MENTIONS",
        "organization:Alfa Costruzioni S.p.A.",
    ) in facts
    assert (
        "organization:Alfa Costruzioni S.p.A.",
        "mentioned_in",
        "verbale.txt",
    ) in facts
    assert ("file:verbale.txt", "mentions_date", "2024-03-12") in facts
    alfa = next(r for r in rows if r.prop == "mentioned_in" and "Alfa" in r.entity_id)
    assert alfa.note.startswith("p. 1, 2 occorrenze: «")
    # one node for the document and one per organization, domain and ip
    assert graph.create_node_from_flowsint_type.call_count == 6
    assert graph.create_relationship.call_count == 5
    actions = [(e.module, e.action, e.target) for e in store.audit(case.id)]
    assert ("document", "query", "verbale.txt") in actions


def test_ingest_without_a_graph_still_records(store, case):
    result = ingest(store, case.id, "nota.md", b"Delta Energia S.r.l.")

    assert result.counts == {"organization": 1}
    assert store.stats(case.id)["sources"] == 1


def test_a_closed_case_takes_no_documents(store, case):
    store.close_case(case.id)

    with pytest.raises(CaseNotCollectable):
        ingest(store, case.id, "nota.md", b"Delta Energia S.r.l.")
    assert store.stats(case.id)["sources"] == 0


def test_a_refused_document_leaves_no_trace(store, case):
    with pytest.raises(UnsupportedDocument):
        ingest(store, case.id, "malware.exe", b"x")

    assert store.stats(case.id)["sources"] == 0
    assert [e.action for e in store.audit(case.id)] == ["open_case"]


def test_two_companies_joined_by_a_conjunction_stay_two():
    text = (
        "Eni SpA e TotalEnergies SE hanno firmato; Banca d'Italia e Intesa "
        "Sanpaolo S.p.A. no. Ernst & Young S.p.A. ha certificato. Nel 2024 SA "
        "crebbe. Vedi https://sub.example.co.uk/x e www.example.com, non "
        "relazione.final né script.py."
    )
    mentions = extract_mentions([text])

    assert by_kind(mentions, "organization") == [
        "Eni SpA",
        "Ernst & Young S.p.A.",
        "Intesa Sanpaolo S.p.A.",
        "TotalEnergies SE",
    ]
    assert by_kind(mentions, "domain") == ["example.com", "sub.example.co.uk"]
