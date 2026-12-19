"""Client del registro LEI di GLEIF (https://api.gleif.org/api/v1).

API pubblica, senza chiave, dati in licenza CC0. Ogni chiamata restituisce
anche l'indirizzo interrogato e la risposta grezza, che l'arricchitore archivia
come fonte.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from flowsint_core.core.url_safety import safe_get

from ..base import Tool

API = "https://api.gleif.org/api/v1"
PUBLISHER = "GLEIF"
LICENSE = "CC0 1.0"
MAX_CHILDREN = 200


@dataclass
class Reply:
    url: str
    raw: bytes
    data: Any  # il campo "data" della risposta JSON:API; None se 404


class GleifTool(Tool):
    @classmethod
    def name(cls) -> str:
        return "gleif"

    @classmethod
    def version(cls) -> str:
        return "1.0.0"

    @classmethod
    def description(cls) -> str:
        return "Global LEI Index: legal entities, their registration and their reported parents and children."

    @classmethod
    def category(cls) -> str:
        return "Business intelligence"

    def launch(self, path: str, params: Optional[Dict[str, Any]] = None) -> Reply:
        url = path if path.startswith("https://") else f"{API}{path}"
        if params:
            url = f"{url}?{urlencode(params)}"
        resp = safe_get(url, timeout=20, headers={"Accept": "application/vnd.api+json"})
        if resp.status_code == 404:
            return Reply(url=url, raw=resp.content, data=None)
        resp.raise_for_status()
        return Reply(url=url, raw=resp.content, data=resp.json().get("data"))

    def record(self, lei: str) -> Reply:
        return self.launch(f"/lei-records/{lei}")

    def search(self, legal_name: str, limit: int = 10) -> Reply:
        return self.launch(
            "/lei-records",
            {"filter[entity.legalName]": legal_name, "page[size]": limit},
        )

    def children(self, lei: str) -> Reply:
        return self.launch(
            f"/lei-records/{lei}/direct-children", {"page[size]": MAX_CHILDREN}
        )


def is_lei(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 20 and value.isalnum()


def _address(addr: Optional[Dict[str, Any]]) -> Optional[str]:
    if not addr:
        return None
    parts: List[str] = list(addr.get("addressLines") or [])
    parts += [addr.get("postalCode"), addr.get("city"), addr.get("region")]
    parts.append(addr.get("country"))
    text = ", ".join(str(p) for p in parts if p)
    return text or None


def _day(value: Optional[str]) -> Optional[str]:
    return value[:10] if value else None


def to_fields(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Campi di Organization da un lei-record. None se manca il nome."""
    attrs = record.get("attributes") or {}
    entity = attrs.get("entity") or {}
    registration = attrs.get("registration") or {}
    name = (entity.get("legalName") or {}).get("name")
    lei = attrs.get("lei") or record.get("id")
    if not name or not lei:
        return None
    legal = entity.get("legalAddress") or {}
    fields = {
        "name": name,
        "lei": lei,
        "jurisdiction": entity.get("jurisdiction"),
        "country": legal.get("country"),
        "legal_form": (entity.get("legalForm") or {}).get("id"),
        "entity_status": entity.get("status"),
        "legal_address": _address(legal),
        "headquarters_address": _address(entity.get("headquartersAddress")),
        "registration_authority": (entity.get("registeredAt") or {}).get("id"),
        "registration_number": entity.get("registeredAs"),
        "founded": _day(entity.get("creationDate")),
        "lei_status": registration.get("status"),
        "lei_corroboration": registration.get("corroborationLevel"),
        "lei_last_update": _day(registration.get("lastUpdateDate")),
    }
    return {k: v for k, v in fields.items() if v not in (None, "")}


def parent_links(record: Dict[str, Any], level: str) -> Dict[str, str]:
    """Collegamenti della relazione `direct-parent` o `ultimate-parent`:
    contengono `lei-record` se il genitore è dichiarato, `reporting-exception`
    se l'entità dichiara di non averne o di non poterlo indicare."""
    rel = (record.get("relationships") or {}).get(f"{level}-parent") or {}
    return rel.get("links") or {}
