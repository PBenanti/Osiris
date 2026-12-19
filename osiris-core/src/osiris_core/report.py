"""Rapporto del caso in formato DOCX, con le fonti in nota a piè di pagina.

Il file è scritto direttamente in OOXML, senza librerie: servono le note vere
di Word, che le librerie comuni non producono. Formato: A4, Garamond 12,
testo giustificato.
"""

from __future__ import annotations

import io
import re
import zipfile
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from xml.sax.saxutils import escape

from .models import Assertion, Kind, Source
from .store import Store

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
KIND_TITLE = {
    Kind.FACT: None,
    Kind.INFERENCE: "Inferenza",
    Kind.HYPOTHESIS: "Ipotesi da verificare",
}
SCHEMA_TITLE = {
    "Organization": "Organizzazioni",
    "Tender": "Avvisi di gara",
    "Domain": "Domini",
    "Ip": "Indirizzi IP",
    "File": "Documenti",
    "Website": "Pagine e articoli",
}
# Nomi leggibili di proprietà e relazioni; ciò che manca resta com'è.
PROP = {
    "name": "denominazione",
    "lei": "LEI",
    "tax_code": "codice fiscale",
    "wikidata_id": "identificativo Wikidata",
    "wikidata_url": "scheda Wikidata",
    "wikidata_description": "descrizione su Wikidata",
    "wikidata_country": "paese (identificativo Wikidata)",
    "wikidata_parent": "controllante (identificativo Wikidata)",
    "wikidata_headquarters": "sede (identificativo Wikidata)",
    "website": "sito ufficiale",
    "isin": "ISIN",
    "published_on": "pubblicato il",
    "outlet": "testata",
    "language": "lingua",
    "outlet_country": "paese della testata",
    "jurisdiction": "giurisdizione",
    "country": "paese",
    "legal_form": "forma giuridica",
    "entity_status": "stato dell’entità",
    "legal_address": "sede legale",
    "headquarters_address": "sede operativa",
    "registration_authority": "registro",
    "registration_number": "numero di registro",
    "founded": "costituita il",
    "lei_status": "stato del LEI",
    "lei_corroboration": "corroborazione del LEI",
    "lei_last_update": "LEI aggiornato il",
    "direct_parent_exception": "controllante diretta non dichiarata",
    "ultimate_parent_exception": "controllante ultima non dichiarata",
    "opensanctions_id": "identificativo OpenSanctions",
    "opensanctions_url": "scheda OpenSanctions",
    "watchlist_topics": "categorie di rischio",
    "watchlist_programs": "programmi sanzionatori",
    "watchlist_datasets": "liste di provenienza",
    "watchlist_target": "elencata come bersaglio",
    "match_score": "somiglianza con l’entità cercata",
    "publication_number": "numero di pubblicazione",
    "title": "titolo",
    "notice_type": "tipo di avviso",
    "publication_date": "pubblicato il",
    "buyer": "stazione appaltante",
    "value": "valore",
    "url": "indirizzo",
    "source": "pubblicato su",
    "domain": "dominio",
    "root": "dominio principale",
    "address": "indirizzo",
    "filename": "nome del file",
    "hash_sha256": "SHA-256",
    "mentioned_in": "citata in",
    "mentions_date": "data citata",
    "meta_title": "titolo dichiarato dal file",
    "meta_author": "autore dichiarato dal file",
    "meta_last_modified_by": "ultima modifica di",
    "meta_created": "file creato il",
    "meta_modified": "file modificato il",
    "meta_software": "programma di creazione",
    "meta_producer": "programma di produzione",
    "meta_company": "organizzazione dichiarata dal file",
    "exif_taken_on": "immagine scattata il",
    "exif_camera": "apparecchio",
    "exif_software": "programma di elaborazione",
    "exif_gps": "coordinate dichiarate dall’immagine",
    "image_size": "dimensioni",
    "registered_on": "dominio registrato il",
    "expires_on": "registrazione in scadenza il",
    "registration_updated_on": "registrazione aggiornata il",
    "registrar": "registrar",
    "registrar_iana_id": "identificativo IANA del registrar",
    "registration_status": "stato della registrazione",
    "nameservers": "server dei nomi",
    "certificate_issuers": "autorità emittenti dei certificati",
    "certificates_logged": "certificati registrati",
    "certificate_first_issued": "primo certificato emesso il",
    "certificate_last_issued": "ultimo certificato emesso il",
    "archive_first_capture": "prima cattura in archivio",
    "archive_first_capture_url": "indirizzo della prima cattura",
    "archive_last_capture": "ultima cattura in archivio",
    "archive_last_capture_url": "indirizzo dell’ultima cattura",
    "archive_years": "anni con catture",
}
REL = {
    "RESOLVES_TO": "risolve in",
    "MENTIONS": "cita",
    "POSSIBLY_SAME_AS": "forse coincide con",
    "SAME_AS": "coincide con",
    "HAS_DIRECT_PARENT": "controllante diretta",
    "HAS_ULTIMATE_PARENT": "controllante ultima",
    "TENDERED_IN": "offerente in",
    "BUYER_IN": "stazione appaltante in",
    "AWARDED": "aggiudicataria di",
    "NAMED_IN": "nominata in",
    "HAS_SUBDOMAIN": "sottodominio",
    "REGISTERED_THROUGH": "registrato tramite",
    "CHIEF_EXECUTIVE_OF": "amministratore delegato di",
    "CHAIRS": "presidente di",
    "BOARD_MEMBER_OF": "nel consiglio di",
    "DIRECTS": "direttore di",
    "HEADS_GOVERNMENT_OF": "a capo del governo di",
    "FOUNDED": "fondatore di",
    "HELD_OFFICE": "in carica come",
    "DIRECTOR_OF": "amministratore di",
    "SECRETARY_OF": "segretario di",
    "MEMBER_OF": "socio di",
    "OFFICER_OF": "titolare di carica in",
}
ACTION = {
    "open_case": "caso aperto",
    "close_case": "caso chiuso",
    "purge_case": "dati cancellati",
    "query": "interrogazione",
    "add_source": "fonte registrata",
    "confirm_hypothesis": "ipotesi confermata",
    "reject_hypothesis": "ipotesi scartata",
    "rate_source": "fonte valutata",
    "advise": "consultato l’assistente",
    "add_watch": "osservazione avviata",
    "remove_watch": "osservazione rimossa",
    "watch_change": "novità da un ricontrollo",
}
RELIABILITY = {
    "A": "A (pienamente affidabile)",
    "B": "B (di norma affidabile)",
    "C": "C (abbastanza affidabile)",
    "D": "D (di norma non affidabile)",
    "E": "E (non affidabile)",
    "F": "F (non valutata)",
}


def _day(value: date | datetime | None) -> str:
    return value.strftime("%d/%m/%Y") if value else "—"


def _moment(value: datetime | None) -> str:
    return value.strftime("%d/%m/%Y %H:%M") if value else "—"


def _label(entity_id: str) -> str:
    return entity_id.split(":", 1)[1] if ":" in entity_id else entity_id


def source_note(source: Source) -> str:
    """Testo della nota che cita una fonte."""
    archived = (
        f" Copia archiviata, SHA-256 {source.sha256[:16]}…" if source.sha256 else ""
    )
    when = _day(source.retrieved_at)
    if source.url.startswith("osiris:enricher/"):
        module = source.url.removeprefix("osiris:enricher/").split("?")[0]
        return f"Raccolta «{module}» del {when}.{archived}"
    if source.url.startswith("upload:"):
        name = source.url.removeprefix("upload:")
        return f"Documento «{name}», caricato il {when}.{archived}"
    who = f"{source.publisher}, " if source.publisher else ""
    return (
        f"{who}{source.url}, consultato il {when}. Affidabilità della fonte: "
        f"{RELIABILITY[source.reliability.value]}.{archived}"
    )


def _claim(a: Assertion) -> str:
    if a.prop.startswith("rel:"):
        text = f"{REL.get(a.prop[4:], a.prop[4:])} → {_label(a.value)}"
    else:
        text = f"{PROP.get(a.prop, a.prop)}: {a.value}"
    return f"{text} ({a.note})" if a.note else text


def _heading(kind: Kind, review: str | None) -> str | None:
    if kind is Kind.HYPOTHESIS and review == "confirmed":
        return "Ipotesi confermata"
    if kind is Kind.HYPOTHESIS and review == "rejected":
        return "Ipotesi scartata"
    return KIND_TITLE[kind]


# ---- cronologia ------------------------------------------------------------

_ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class Event:
    day: str  # AAAA-MM-GG
    entity_id: str
    schema: str
    prop: str
    what: str
    kind: str
    note: str
    source: str


def timeline(store: Store, case_id: str) -> list[Event]:
    """Le asserzioni del caso che portano una data, in ordine di tempo.

    Entra ogni proprietà il cui valore è una data (costituzione, registrazione
    di un dominio, pubblicazione di un avviso, data citata in un documento) e
    ogni asserzione con un inizio di validità. Le ipotesi scartate restano
    fuori."""
    sources = {s.id: s for s in store.sources(case_id)}
    seen: set[tuple[str, str, str]] = set()
    events: list[Event] = []
    for a in store.assertions(case_id):
        if a.review == "rejected":
            continue
        if _ISO_DAY.match(a.value or ""):
            day, what = a.value, PROP.get(a.prop, a.prop)
        elif a.valid_from:
            day, what = a.valid_from.isoformat(), _claim(a)
        else:
            continue
        try:
            date.fromisoformat(day)
        except ValueError:
            continue
        key = (day, a.entity_id, a.prop)
        if key in seen:
            continue
        seen.add(key)
        source = sources.get(a.source_id) if a.source_id else None
        events.append(
            Event(
                day=day,
                entity_id=a.entity_id,
                schema=a.schema,
                prop=a.prop,
                what=what,
                kind=a.kind.value,
                note=a.note,
                source=(source.publisher or source.url) if source else "",
            )
        )
    return sorted(events, key=lambda e: (e.day, e.entity_id.casefold(), e.prop))


# ---- OOXML -----------------------------------------------------------------


def _run(text: str, bold: bool = False, italic: bool = False) -> str:
    props = ("<w:b/>" if bold else "") + ("<w:i/>" if italic else "")
    props = f"<w:rPr>{props}</w:rPr>" if props else ""
    return f'<w:r>{props}<w:t xml:space="preserve">{escape(text)}</w:t></w:r>'


def _para(inner: str, style: str | None = None) -> str:
    props = f'<w:pPr><w:pStyle w:val="{style}"/></w:pPr>' if style else ""
    return f"<w:p>{props}{inner}</w:p>"


class _Doc:
    def __init__(self):
        self.body: list[str] = []
        self.notes: list[str] = []

    def add(self, text: str, style: str | None = None, **fmt) -> None:
        self.body.append(_para(_run(text, **fmt), style))

    def raw(self, inner: str, style: str | None = None) -> None:
        self.body.append(_para(inner, style))

    def note(self, text: str) -> str:
        """Registra una nota e restituisce il richiamo da mettere nel testo."""
        self.notes.append(text)
        return (
            '<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr>'
            f'<w:footnoteReference w:id="{len(self.notes)}"/></w:r>'
        )

    def table(self, header: list[str], rows: list[list[str]], widths: list[int]):
        def cell(text: str, width: int, bold: bool = False) -> str:
            return (
                f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/></w:tcPr>'
                f"{_para(_run(text, bold=bold), 'TableText')}</w:tc>"
            )

        grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
        borders = "".join(
            f'<w:{side} w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
            for side in ("top", "left", "bottom", "right", "insideH", "insideV")
        )
        out = [
            f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/>'
            f'<w:tblBorders>{borders}</w:tblBorders><w:tblLayout w:type="fixed"/>'
            f"</w:tblPr><w:tblGrid>{grid}</w:tblGrid>"
        ]
        head = "".join(cell(h, w, bold=True) for h, w in zip(header, widths))
        out.append(f"<w:tr><w:trPr><w:tblHeader/></w:trPr>{head}</w:tr>")
        for row in rows:
            cells = "".join(cell(v, w) for v, w in zip(row, widths))
            out.append(f"<w:tr>{cells}</w:tr>")
        out.append("</w:tbl>")
        self.body.append("".join(out))
        self.body.append(_para(""))

    def document_xml(self) -> str:
        section = (
            '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
            '<w:pgMar w:top="1417" w:right="1417" w:bottom="1417" w:left="1417" '
            'w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>'
        )
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:document xmlns:w="{W}"><w:body>{"".join(self.body)}{section}'
            "</w:body></w:document>"
        )

    def footnotes_xml(self) -> str:
        def special(ident: int, kind: str, mark: str) -> str:
            return (
                f'<w:footnote w:type="{kind}" w:id="{ident}"><w:p><w:r>'
                f"<w:{mark}/></w:r></w:p></w:footnote>"
            )

        notes = [
            special(-1, "separator", "separator"),
            special(0, "continuationSeparator", "continuationSeparator"),
        ]
        for ident, text in enumerate(self.notes, start=1):
            mark = (
                '<w:r><w:rPr><w:rStyle w:val="FootnoteReference"/></w:rPr>'
                "<w:footnoteRef/></w:r>"
            )
            notes.append(
                f'<w:footnote w:id="{ident}">'
                f"{_para(mark + _run(' ' + text), 'FootnoteText')}</w:footnote>"
            )
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<w:footnotes xmlns:w="{W}">{"".join(notes)}</w:footnotes>'
        )


def _style(
    ident: str,
    name: str,
    size: int,
    *,
    kind: str = "paragraph",
    based: str | None = "Normal",
    bold: bool = False,
    align: str | None = None,
    before: int = 0,
    after: int = 0,
    keep_next: bool = False,
    extra_run: str = "",
) -> str:
    ppr = ""
    if kind == "paragraph":
        ppr = (
            "<w:pPr>"
            + ("<w:keepNext/>" if keep_next else "")
            + f'<w:spacing w:before="{before}" w:after="{after}"/>'
            + (f'<w:jc w:val="{align}"/>' if align else "")
            + "</w:pPr>"
        )
    rpr = (
        "<w:rPr>"
        + ("<w:b/>" if bold else "")
        + extra_run
        + (f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>' if size else "")
        + "</w:rPr>"
    )
    base = f'<w:basedOn w:val="{based}"/>' if based else ""
    return (
        f'<w:style w:type="{kind}" w:styleId="{ident}"><w:name w:val="{name}"/>'
        f"{base}{ppr}{rpr}</w:style>"
    )


def _styles_xml() -> str:
    fonts = (
        '<w:rFonts w:ascii="Garamond" w:hAnsi="Garamond" w:cs="Garamond" '
        'w:eastAsia="Garamond"/>'
    )
    defaults = (
        f"<w:docDefaults><w:rPrDefault><w:rPr>{fonts}"
        '<w:sz w:val="24"/><w:szCs w:val="24"/>'
        '<w:lang w:val="it-IT" w:eastAsia="it-IT" w:bidi="ar-SA"/></w:rPr>'
        "</w:rPrDefault><w:pPrDefault><w:pPr>"
        '<w:spacing w:after="120" w:line="300" w:lineRule="auto"/>'
        '<w:jc w:val="both"/></w:pPr></w:pPrDefault></w:docDefaults>'
    )
    normal = (
        '<w:style w:type="paragraph" w:default="1" w:styleId="Normal">'
        '<w:name w:val="Normal"/></w:style>'
    )
    styles = [
        _style("Title", "Title", 44, bold=True, align="left", after=60),
        _style("Subtitle", "Subtitle", 28, align="left", after=360),
        _style("Heading1", "heading 1", 32, bold=True, align="left", before=360,
               after=120, keep_next=True),
        _style("Heading2", "heading 2", 28, bold=True, align="left", before=240,
               after=80, keep_next=True),
        _style("Heading3", "heading 3", 24, bold=True, align="left", before=160,
               after=40, keep_next=True),
        _style("FootnoteText", "footnote text", 20, align="both"),
        _style("TableText", "Table Text", 20, align="left"),
        _style("FootnoteReference", "footnote reference", 0, kind="character",
               based=None, extra_run='<w:vertAlign w:val="superscript"/>'),
    ]  # fmt: skip
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:styles xmlns:w="{W}">{defaults}{normal}{"".join(styles)}</w:styles>'
    )


CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
    '<Override PartName="/word/footnotes.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"/>'
    "</Types>"
)
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="word/document.xml"/>'
    "</Relationships>"
)
DOC_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    f'<Relationship Id="rId1" Type="{_REL}/styles" Target="styles.xml"/>'
    f'<Relationship Id="rId2" Type="{_REL}/settings" Target="settings.xml"/>'
    f'<Relationship Id="rId3" Type="{_REL}/footnotes" Target="footnotes.xml"/>'
    "</Relationships>"
)
SETTINGS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:settings xmlns:w="{W}"><w:footnotePr><w:footnote w:id="-1"/>'
    '<w:footnote w:id="0"/></w:footnotePr></w:settings>'
)


# ---- contenuto -------------------------------------------------------------


def build_report(store: Store, case_id: str, today: date | None = None) -> bytes:
    case = store.get_case(case_id)
    if case is None:
        raise ValueError(f"Caso inesistente: {case_id}")
    today = today or date.today()
    sources = {s.id: s for s in store.sources(case_id)}
    assertions = store.assertions(case_id)
    audit = store.audit(case_id)
    doc = _Doc()

    doc.add(case.title, "Title")
    doc.add(f"Rapporto d’indagine, {_day(today)}", "Subtitle")

    doc.add("Finalità e perimetro", "Heading1")
    doc.add(case.purpose)
    if case.scope:
        doc.add(f"Perimetro: {case.scope}")
    state = {"open": "aperto", "closed": "chiuso", "purged": "cancellato"}
    doc.add(
        f"Caso aperto il {_day(case.opened_at)}, stato: {state[case.status.value]}. "
        f"I dati raccolti si conservano fino al {_day(case.retain_until)}."
    )

    doc.add("Metodo", "Heading1")
    queries = [e for e in audit if e.action == "query"]
    modules = sorted({e.module for e in queries})
    by_kind = defaultdict(int)
    for a in assertions:
        by_kind[a.kind] += 1
    entities = {a.entity_id for a in assertions}
    pending = sum(
        1 for a in assertions if a.kind is Kind.HYPOTHESIS and a.review is None
    )
    if queries:
        first, last = _day(queries[0].at), _day(queries[-1].at)
        period = f"Il {first}" if first == last else f"Tra il {first} e il {last}"
        doc.add(
            f"{period} sono state "
            f"eseguite {len(queries)} interrogazioni con i moduli: "
            f"{', '.join(modules)}. Ne risultano {len(assertions)} asserzioni su "
            f"{len(entities)} entità, tratte da {len(sources)} fonti."
        )
    else:
        doc.add("Nessuna interrogazione risulta a registro per questo caso.")
    doc.add(
        "Ogni dato riportato è legato in nota alla fonte da cui proviene. Il "
        "rapporto distingue tre livelli: i fatti, letti in una fonte "
        f"({by_kind[Kind.FACT]}); le inferenze, dedotte da altri dati o "
        f"confermate da chi indaga ({by_kind[Kind.INFERENCE]}); le ipotesi "
        f"({by_kind[Kind.HYPOTHESIS]}, di cui {pending} ancora da vagliare). "
        "Un’ipotesi non è un accertamento."
    )
    chain = "integra" if store.verify_audit() else "ALTERATA"
    doc.add(f"Catena del registro delle interrogazioni: {chain}.")

    events = timeline(store, case_id)
    if events:
        doc.add("Cronologia", "Heading1")
        doc.table(
            ["Data", "Entità", "Evento", "Fonte"],
            [
                [
                    _day(date.fromisoformat(e.day)),
                    _label(e.entity_id),
                    e.what + (" (ipotesi)" if e.kind == "hypothesis" else ""),
                    e.source,
                ]
                for e in events
            ],
            [1300, 2700, 3000, 2072],
        )

    doc.add("Entità", "Heading1")
    if not assertions:
        doc.add("Nessuna asserzione registrata.")
    by_schema: dict[str, dict[str, list[Assertion]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for a in assertions:
        by_schema[a.schema][a.entity_id].append(a)
    known = list(SCHEMA_TITLE)
    order = sorted(
        by_schema, key=lambda s: (known.index(s) if s in known else len(known), s)
    )
    for schema in order:
        doc.add(SCHEMA_TITLE.get(schema, schema), "Heading2")
        for eid in sorted(by_schema[schema], key=str.casefold):
            doc.add(_label(eid), "Heading3")
            groups: dict[tuple, list[Assertion]] = defaultdict(list)
            for a in by_schema[schema][eid]:
                groups[(a.kind, a.source_id, a.review, a.review_note)].append(a)
            for (kind, source_id, review, review_note), rows in sorted(
                groups.items(),
                key=lambda g: (list(Kind).index(g[0][0]), g[0][1] or "", g[0][2] or ""),
            ):
                seen: list[str] = []
                for a in rows:
                    claim = _claim(a)
                    if claim not in seen:
                        seen.append(claim)
                inner = ""
                heading = _heading(kind, review)
                if heading:
                    inner += _run(f"{heading}. ", italic=True)
                text = "; ".join(seen)
                if kind is Kind.INFERENCE:
                    least = min(a.confidence for a in rows)
                    text += f" (confidenza {round(least * 100)}%)"
                if review == "rejected" and review_note:
                    text += f" (motivo: {review_note})"
                inner += _run(text if text.endswith(".") else text + ".")
                source = sources.get(source_id) if source_id else None
                if source is not None:
                    inner += doc.note(source_note(source))
                doc.raw(inner)

    doc.add("Fonti", "Heading1")
    if sources:
        doc.table(
            ["Fonte", "Consultata il (UTC)", "Affid.", "SHA-256"],
            [
                [
                    (f"{s.publisher}: " if s.publisher else "") + s.url,
                    _moment(s.retrieved_at),
                    s.reliability.value,
                    (s.sha256 or "—")[:12],
                ]
                for s in sources.values()
            ],
            [4872, 1900, 800, 1500],
        )
    else:
        doc.add("Nessuna fonte registrata.")

    doc.add("Registro delle interrogazioni", "Heading1")
    doc.table(
        ["Data e ora (UTC)", "Modulo", "Azione", "Oggetto"],
        [
            [_moment(e.at), e.module, ACTION.get(e.action, e.action), e.target]
            for e in audit
        ],
        [1900, 2000, 1500, 3672],
    )

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("_rels/.rels", ROOT_RELS)
        archive.writestr("word/document.xml", doc.document_xml())
        archive.writestr("word/_rels/document.xml.rels", DOC_RELS)
        archive.writestr("word/styles.xml", _styles_xml())
        archive.writestr("word/settings.xml", SETTINGS)
        archive.writestr("word/footnotes.xml", doc.footnotes_xml())
    return buffer.getvalue()
