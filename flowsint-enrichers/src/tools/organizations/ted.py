"""Client dell'API di ricerca di TED, il supplemento alla Gazzetta ufficiale
dell'UE per gli appalti (https://api.ted.europa.eu/v3/notices/search).

Pubblica, senza chiave. La ricerca usa la sintassi della ricerca esperta di
TED; i valori testuali tornano come oggetti indicizzati per lingua.
"""

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from flowsint_core.core.url_safety import safe_session

from ..base import Tool

API = "https://api.ted.europa.eu/v3/notices/search"
NOTICE_PAGE = "https://ted.europa.eu/en/notice/-/detail"
PUBLISHER = "TED (Publications Office of the EU)"
LICENSE = "TED legal notice: https://ted.europa.eu/en/legal-notice"
FIELDS = [
    "publication-number",
    "notice-title",
    "notice-type",
    "publication-date",
    "buyer-name",
    "organisation-name-tenderer",
    "organisation-identifier-tenderer",
    "tender-value",
]
PREFERRED_LANGUAGES = ("ita", "eng", "fra", "deu", "spa")


@dataclass
class Reply:
    url: str
    raw: bytes
    notices: List[Dict[str, Any]]
    total: Optional[int]


class TedTool(Tool):
    @classmethod
    def name(cls) -> str:
        return "ted"

    @classmethod
    def version(cls) -> str:
        return "1.0.0"

    @classmethod
    def description(cls) -> str:
        return "Tenders Electronic Daily: EU public procurement notices."

    @classmethod
    def category(cls) -> str:
        return "Business intelligence"

    def launch(self, query: str, limit: int = 50) -> Reply:
        body = {
            "query": query,
            "fields": FIELDS,
            "page": 1,
            "limit": limit,
            "scope": "ALL",
            "paginationMode": "PAGE_NUMBER",
        }
        with safe_session() as session:
            resp = session.post(API, json=body, timeout=30)
        if resp.status_code == 400:
            # TED spiega nel corpo quale campo o operatore non ha accettato.
            raise ValueError(f"TED rejected the query: {resp.text[:300]}")
        resp.raise_for_status()
        answer = resp.json()
        raw = json.dumps(
            {"request": body, "response": answer}, ensure_ascii=False
        ).encode()
        return Reply(
            url=API,
            raw=raw,
            notices=answer.get("notices") or [],
            total=answer.get("totalNoticeCount"),
        )


def tenderer_query(name: str) -> str:
    cleaned = name.replace('"', " ").strip()
    return f'organisation-name-tenderer ~ "{cleaned}"'


def texts(value: Any) -> List[str]:
    """Tutti i testi di un valore TED: stringa, lista, o oggetto per lingua."""
    if value is None:
        return []
    if isinstance(value, (str, int, float)):
        return [str(value)]
    if isinstance(value, list):
        out: List[str] = []
        for item in value:
            for text in texts(item):
                if text not in out:
                    out.append(text)
        return out
    if isinstance(value, dict):
        ordered = [k for k in PREFERRED_LANGUAGES if k in value]
        ordered += [k for k in value if k not in ordered]
        return texts([value[k] for k in ordered])
    return []


def text(value: Any) -> Optional[str]:
    """Un solo testo, nella lingua preferita disponibile."""
    if isinstance(value, dict):
        for lang in PREFERRED_LANGUAGES:
            found = texts(value.get(lang))
            if found:
                return found[0]
    found = texts(value)
    return found[0] if found else None


def to_fields(notice: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    number = text(notice.get("publication-number"))
    if not number:
        return None
    date = text(notice.get("publication-date"))
    fields = {
        "publication_number": number,
        "title": text(notice.get("notice-title")),
        "notice_type": text(notice.get("notice-type")),
        "publication_date": date[:10] if date else None,
        "buyer": text(notice.get("buyer-name")),
        "value": ", ".join(texts(notice.get("tender-value"))) or None,
        "url": f"{NOTICE_PAGE}/{number}",
        "source": "TED",
    }
    return {k: v for k, v in fields.items() if v not in (None, "")}


def normalize(name: str) -> str:
    return " ".join(name.casefold().replace(".", " ").replace(",", " ").split())


def names_the_organization(
    notice: Dict[str, Any], name: str, registration_number: Optional[str] = None
) -> bool:
    """Vero se l'avviso nomina proprio questa organizzazione tra gli offerenti:
    stesso nome, a meno di maiuscole e punteggiatura, o stesso identificativo.
    Altrimenti la ricerca ha trovato solo un nome somigliante."""
    if registration_number and registration_number in texts(
        notice.get("organisation-identifier-tenderer")
    ):
        return True
    wanted = normalize(name)
    return any(
        normalize(t) == wanted for t in texts(notice.get("organisation-name-tenderer"))
    )
