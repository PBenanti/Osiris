"""Osiris: ingestione di documenti.

Un documento caricato viene archiviato per intero come fonte del caso, letto
pagina per pagina, e ciò che vi si riconosce (organizzazioni, domini, indirizzi
IP, date) diventa asserzione con rinvio alla pagina e al passo del testo.

Il riconoscimento è a regole, non statistico: trova le organizzazioni che
portano una forma giuridica nel nome (S.p.A., GmbH, Ltd…) e non le altre. Le
persone fisiche non vengono estratte.
"""

from __future__ import annotations

import io
import ipaddress
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser
from typing import Any, Optional

from flowsint_types.domain import Domain
from flowsint_types.file import File
from flowsint_types.ip import Ip
from flowsint_types.organization import Organization
from osiris_core import Kind, Reliability, Store

from .provenance import entity_id

MAX_BYTES = 25 * 1024 * 1024
IMAGES = (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp")
OFFICE = (".docx", ".xlsx", ".pptx")
SUPPORTED = (".pdf", ".docx", ".txt", ".md", ".html", ".htm", ".xlsx", ".pptx") + IMAGES


class UnsupportedDocument(ValueError):
    pass


# ---- testo -----------------------------------------------------------------


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def _decode(content: bytes) -> str:
    for encoding in ("utf-8", "cp1252"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def extract_text(filename: str, content: bytes) -> list[str]:
    """Testo del documento, una voce per pagina (una sola se il formato non
    ha pagine)."""
    name = filename.lower()
    if not name.endswith(SUPPORTED):
        raise UnsupportedDocument(
            f"Formato non gestito. Formati accettati: {', '.join(SUPPORTED)}"
        )
    if len(content) > MAX_BYTES:
        raise UnsupportedDocument("Il documento supera i 25 MB.")
    if name.endswith(IMAGES) or name.endswith((".xlsx", ".pptx")):
        return []  # nessun testo da leggere: contano copia e metadati
    if name.endswith(".pdf"):
        from pypdf import PdfReader

        try:
            reader = PdfReader(io.BytesIO(content))
            return [page.extract_text() or "" for page in reader.pages]
        except Exception as e:
            raise UnsupportedDocument(f"PDF non leggibile: {e}")
    if name.endswith(".docx"):
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                xml = archive.read("word/document.xml").decode("utf-8")
        except Exception as e:
            raise UnsupportedDocument(f"DOCX non leggibile: {e}")
        xml = re.sub(r"</w:p>", "\n", xml)
        xml = re.sub(r"<w:tab/>|<w:br/>", " ", xml)
        parser = _Text()
        parser.feed(xml)
        return ["".join(parser.parts)]
    text = _decode(content)
    if name.endswith((".html", ".htm")):
        parser = _Text()
        parser.feed(text)
        return [" ".join(parser.parts)]
    return [text]


# ---- metadati --------------------------------------------------------------


def _pdf_day(value: Any) -> Optional[str]:
    """`D:20240312101500+01'00'` → `2024-03-12`."""
    match = re.match(r"(?:D:)?(\d{4})(\d{2})(\d{2})", str(value or ""))
    if not match:
        return None
    try:
        return date(*map(int, match.groups())).isoformat()
    except ValueError:
        return None


def _xml_value(xml: str, tag: str) -> Optional[str]:
    match = re.search(rf"<(?:\w+:)?{tag}[^>]*>([^<]+)</(?:\w+:)?{tag}>", xml)
    return match.group(1).strip() if match else None


def _ratio(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def _gps(gps: dict) -> Optional[str]:
    try:
        lat = sum(_ratio(v) / 60**i for i, v in enumerate(gps[2]))
        lon = sum(_ratio(v) / 60**i for i, v in enumerate(gps[4]))
    except (KeyError, TypeError):
        return None
    if gps.get(1) == "S":
        lat = -lat
    if gps.get(3) == "W":
        lon = -lon
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    return f"{lat:.5f}, {lon:.5f}"


def extract_metadata(filename: str, content: bytes) -> dict[str, str]:
    """Ciò che il file dice di sé: autore, programma e date interne per PDF e
    documenti Office; data di scatto, apparecchio e coordinate per le immagini.
    Sono dichiarazioni del file, facili da alterare: indizi, non prove."""
    name = filename.lower()
    found: dict[str, Optional[str]] = {}
    try:
        if name.endswith(".pdf"):
            from pypdf import PdfReader

            info = PdfReader(io.BytesIO(content)).metadata or {}
            found = {
                "meta_title": info.get("/Title"),
                "meta_author": info.get("/Author"),
                "meta_software": info.get("/Creator"),
                "meta_producer": info.get("/Producer"),
                "meta_created": _pdf_day(info.get("/CreationDate")),
                "meta_modified": _pdf_day(info.get("/ModDate")),
            }
        elif name.endswith(OFFICE):
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = archive.namelist()
                core = (
                    archive.read("docProps/core.xml").decode("utf-8", "replace")
                    if "docProps/core.xml" in names
                    else ""
                )
                app = (
                    archive.read("docProps/app.xml").decode("utf-8", "replace")
                    if "docProps/app.xml" in names
                    else ""
                )
            found = {
                "meta_title": _xml_value(core, "title"),
                "meta_author": _xml_value(core, "creator"),
                "meta_last_modified_by": _xml_value(core, "lastModifiedBy"),
                "meta_created": (_xml_value(core, "created") or "")[:10] or None,
                "meta_modified": (_xml_value(core, "modified") or "")[:10] or None,
                "meta_software": _xml_value(app, "Application"),
                "meta_company": _xml_value(app, "Company"),
            }
        elif name.endswith(IMAGES):
            from PIL import Image

            with Image.open(io.BytesIO(content)) as image:
                exif = image.getexif()
                detail = exif.get_ifd(0x8769)  # Exif
                gps = exif.get_ifd(0x8825)  # GPS
                taken = detail.get(0x9003) or exif.get(0x0132)  # DateTimeOriginal
                camera = " ".join(
                    str(v).strip() for v in (exif.get(0x010F), exif.get(0x0110)) if v
                )
                found = {
                    "exif_taken_on": str(taken)[:10].replace(":", "-")
                    if taken
                    else None,
                    "exif_camera": camera or None,
                    "exif_software": exif.get(0x0131),
                    "exif_gps": _gps(dict(gps)) if gps else None,
                    "image_size": f"{image.width}x{image.height}",
                }
    except Exception:
        return {}
    clean = {}
    for key, value in found.items():
        text = str(value).strip() if value is not None else ""
        if text:
            clean[key] = text[:300]
    for key in ("meta_created", "meta_modified", "exif_taken_on"):
        if key in clean:
            try:
                date.fromisoformat(clean[key])
            except ValueError:
                del clean[key]
    return clean


# ---- riconoscimento --------------------------------------------------------


@dataclass
class Mention:
    kind: str  # organization | domain | ip | date
    value: str
    page: int
    snippet: str
    count: int = 1


LEGAL_FORMS = (
    r"S\.?\s?p\.?\s?A\.?|S\.?\s?r\.?\s?l\.?s?\.?|S\.?\s?a\.?\s?s\.?|S\.?\s?n\.?\s?c\.?"
    r"|S\.?\s?c\.?\s?a\.?\s?r\.?\s?l\.?|S\.?\s?c\.?\s?p\.?\s?A\.?"
    r"|GmbH|AG|KG|SE|S\.?A\.?R\.?L\.?|S\.?A\.?S\.?|S\.?A\.?|S\.?L\.?|N\.?V\.?|B\.?V\.?"
    r"|Ltd\.?|Limited|LLC|L\.L\.C\.|LLP|PLC|plc|Inc\.?|Corp\.?|Corporation"
    r"|Oy|AB|ApS|A/S|Sp\.\s?z\s?o\.\s?o\."
)
_FIRST = r"[A-ZÀ-Ý][\w&'’\-]+"
_WORD = r"[A-ZÀ-Ý0-9][\w&'’\-]*"
# I connettivi ammessi dentro un nome non comprendono «e»/«and»: uniscono più
# spesso due società che le parti di una sola.
_LINK = r"(?:(?:di|de|del|della|dei|delle|&|of|the)[ \t]+)?"
ORGANIZATION = re.compile(
    rf"(?<![\w.])({_FIRST}[ \t]+{_LINK}(?:{_WORD}[ \t]+{_LINK}){{0,5}}"
    rf"(?:{LEGAL_FORMS}))(?![\w])"
)
DOMAIN = re.compile(
    r"(?<![\w@.\-])((?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24})(?![\w\-])",
    re.IGNORECASE,
)
IPV4 = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})(?![\w.])")
GENERIC_TLDS = {
    "com", "org", "net", "edu", "gov", "int", "mil", "info", "biz", "eu",
    "app", "dev", "cloud", "online", "site", "tech", "news", "media", "press",
    "bank", "finance", "group", "global", "agency", "company", "solutions",
    "services", "digital", "network", "systems", "foundation", "academy",
    "institute", "museum", "xyz", "top", "club", "shop", "store", "blog",
    "wiki", "live", "email", "link", "page", "space", "website", "pro", "name",
    "mobi", "travel", "jobs", "asia", "coop", "aero",
}  # fmt: skip
# Estensioni di file a due lettere che non vanno lette come paesi.
NOT_TLDS = {"md", "py", "js", "ts", "sh", "db", "rs", "go", "ps", "pl", "cc"}
MONTHS = {
    "gennaio": 1, "febbraio": 2, "marzo": 3, "aprile": 4, "maggio": 5,
    "giugno": 6, "luglio": 7, "agosto": 8, "settembre": 9, "ottobre": 10,
    "novembre": 11, "dicembre": 12, "january": 1, "february": 2, "march": 3,
    "april": 4, "may": 5, "june": 6, "july": 7, "august": 8, "september": 9,
    "october": 10, "november": 11, "december": 12,
}  # fmt: skip
_MONTH = "|".join(MONTHS)
DATES = (
    (re.compile(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)"), "ymd"),
    (re.compile(r"(?<!\d)(\d{1,2})[/.](\d{1,2})[/.](\d{4})(?!\d)"), "dmy"),
    (re.compile(rf"(?<!\d)(\d{{1,2}})°?\s+({_MONTH})\s+(\d{{4}})(?!\d)", re.I), "dMy"),
    (re.compile(rf"\b({_MONTH})\s+(\d{{1,2}}),\s*(\d{{4}})(?!\d)", re.I), "Mdy"),
)


def _iso(order: str, groups: tuple[str, ...]) -> Optional[str]:
    try:
        if order == "ymd":
            y, m, d = int(groups[0]), int(groups[1]), int(groups[2])
        elif order == "dmy":
            d, m, y = int(groups[0]), int(groups[1]), int(groups[2])
        elif order == "dMy":
            d, m, y = int(groups[0]), MONTHS[groups[1].lower()], int(groups[2])
        else:
            m, d, y = MONTHS[groups[0].lower()], int(groups[1]), int(groups[2])
        if not 1800 <= y <= 2100:
            return None
        return date(y, m, d).isoformat()
    except (KeyError, ValueError):
        return None


# Parole con la maiuscola che aprono una frase senza far parte del nome.
LEADING = {
    "la", "il", "lo", "le", "i", "gli", "l", "un", "una", "the", "a", "an",
    "der", "die", "das", "les", "el", "los", "las", "con", "tra", "fra", "per",
    "da", "dalla", "dal", "di", "della", "del", "alla", "al", "e", "and", "et",
    "of", "in", "nella", "nel", "su", "sulla", "sul", "by", "with", "from",
}  # fmt: skip


def _organization_name(raw: str) -> Optional[str]:
    words = raw.split()
    while len(words) > 2 and words[0].casefold().strip("'’") in LEADING:
        words.pop(0)
    if not words[0][0].isalpha() or words[0].casefold() in LEADING:
        return None
    return " ".join(words)


def _snippet(text: str, start: int, end: int, margin: int = 70) -> str:
    left = max(0, start - margin)
    right = min(len(text), end + margin)
    return " ".join(text[left:right].split())


def extract_mentions(pages: list[str]) -> list[Mention]:
    found: dict[tuple[str, str], Mention] = {}

    def add(kind: str, value: str, page: int, text: str, match: re.Match) -> None:
        key = (kind, value.casefold() if kind != "date" else value)
        if key in found:
            found[key].count += 1
        else:
            found[key] = Mention(
                kind, value, page, _snippet(text, match.start(), match.end())
            )

    for number, text in enumerate(pages, start=1):
        for match in ORGANIZATION.finditer(text):
            name = _organization_name(match.group(1))
            if name:
                add("organization", name, number, text, match)
        for match in DOMAIN.finditer(text):
            value = match.group(1).lower().removeprefix("www.")
            tld = value.rsplit(".", 1)[-1]
            if "." not in value or tld in NOT_TLDS:
                continue
            if len(tld) != 2 and tld not in GENERIC_TLDS:
                continue
            add("domain", value, number, text, match)
        for match in IPV4.finditer(text):
            try:
                ipaddress.ip_address(match.group(1))
            except ValueError:
                continue
            add("ip", match.group(1), number, text, match)
        for pattern, order in DATES:
            for match in pattern.finditer(text):
                iso = _iso(order, match.groups())
                if iso:
                    add("date", iso, number, text, match)
    return list(found.values())


# ---- ingestione ------------------------------------------------------------


@dataclass
class Ingested:
    source_id: str
    sha256: str
    pages: int
    characters: int
    counts: dict[str, int] = field(default_factory=dict)
    metadata: dict[str, str] = field(default_factory=dict)


def _node(mention: Mention) -> Optional[Any]:
    try:
        if mention.kind == "organization":
            return Organization(name=mention.value)
        if mention.kind == "domain":
            return Domain(domain=mention.value)
        if mention.kind == "ip":
            return Ip(address=mention.value)
    except Exception:
        return None
    return None


def ingest(
    store: Store,
    case_id: str,
    filename: str,
    content: bytes,
    graph: Optional[Any] = None,
    media_type: str = "",
) -> Ingested:
    """Archivia il documento come fonte del caso e ne registra le menzioni.

    Con `graph` (il servizio del grafo di uno sketch) crea anche i nodi: il
    documento, ciò che menziona, e il legame MENTIONS tra i due.
    """
    pages = extract_text(filename, content)
    mentions = extract_mentions(pages)
    meta = extract_metadata(filename, content)
    store.log_query(case_id, "document", filename)
    source = store.add_source(
        case_id,
        f"upload:{filename}",
        content,
        publisher="documento caricato",
        reliability=Reliability.F,
        media_type=media_type,
    )
    document = File(
        filename=filename, file_size=len(content), hash_sha256=source.sha256, **meta
    )
    doc_id = entity_id(document)
    if graph is not None:
        graph.create_node_from_flowsint_type(node_obj=document)

    def claim(eid: str, schema: str, prop: str, value: str, m: Mention) -> None:
        times = f", {m.count} occorrenze" if m.count > 1 else ""
        store.assert_(
            case_id,
            eid,
            schema,
            prop,
            value,
            source_id=source.id,
            kind=Kind.FACT,
            note=f"p. {m.page}{times}: «{m.snippet}»",
        )

    store.assert_(
        case_id, doc_id, "File", "hash_sha256", source.sha256, source_id=source.id
    )
    for key, value in meta.items():
        store.assert_(
            case_id,
            doc_id,
            "File",
            key,
            value,
            source_id=source.id,
            note="dichiarato dal file stesso",
        )
    counts: dict[str, int] = {}
    for mention in mentions:
        counts[mention.kind] = counts.get(mention.kind, 0) + 1
        if mention.kind == "date":
            claim(doc_id, "File", "mentions_date", mention.value, mention)
            continue
        node = _node(mention)
        if node is None:
            counts[mention.kind] -= 1
            continue
        eid = entity_id(node)
        claim(doc_id, "File", "rel:MENTIONS", eid, mention)
        claim(eid, node.__class__.__name__, "mentioned_in", filename, mention)
        if graph is not None:
            graph.create_node_from_flowsint_type(node_obj=node)
            graph.create_relationship(
                from_obj=document, to_obj=node, rel_label="MENTIONS"
            )
    if graph is not None and hasattr(graph, "flush"):
        graph.flush()
    return Ingested(
        source_id=source.id,
        sha256=source.sha256,
        pages=len(pages),
        characters=sum(len(p) for p in pages),
        counts={k: v for k, v in counts.items() if v},
        metadata=meta,
    )


# ---- ricerca nelle copie archiviate ----------------------------------------

MAX_SEARCHED = 10 * 1024 * 1024


@dataclass
class Hit:
    source_id: str
    source: str
    page: int
    snippet: str


def _archived_pages(store: Store, source: Any) -> list[str]:
    content = store.read_archived(source)
    if len(content) > MAX_SEARCHED:
        return []
    if source.url.startswith("upload:"):
        try:
            return extract_text(source.url.removeprefix("upload:"), content)
        except UnsupportedDocument:
            return []
    return [_decode(content)]


def search_archive(store: Store, case_id: str, text: str, limit: int = 50) -> list[Hit]:
    """Passi delle copie archiviate del caso che contengono `text`: documenti
    caricati (pagina per pagina) e risposte grezze dei servizi."""
    needle = text.strip().casefold()
    if len(needle) < 2:
        return []
    hits: list[Hit] = []
    for source in store.sources(case_id):
        if not source.sha256:
            continue
        try:
            pages = _archived_pages(store, source)
        except Exception:
            continue
        for number, page in enumerate(pages, start=1):
            folded = page.casefold()
            start = folded.find(needle)
            while start != -1 and len(hits) < limit:
                hits.append(
                    Hit(
                        source_id=source.id,
                        source=source.publisher or source.url,
                        page=number,
                        snippet=_snippet(page, start, start + len(needle)),
                    )
                )
                start = folded.find(needle, start + len(needle) + 140)
            if len(hits) >= limit:
                return hits
    return hits
