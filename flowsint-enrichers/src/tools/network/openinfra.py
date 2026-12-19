"""Tre fonti pubbliche e senza chiave sull'infrastruttura di un dominio:

- RDAP, il protocollo dei registri che sostituisce WHOIS (via rdap.org);
- Certificate Transparency, attraverso crt.sh;
- Wayback Machine, l'archivio storico del web (API CDX).

Ogni chiamata restituisce indirizzo e risposta grezza, che l'arricchitore
archivia come fonte.
"""

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlencode

from flowsint_core.core.url_safety import safe_get

from ..base import Tool


@dataclass
class Reply:
    url: str
    raw: bytes
    data: Any  # None se il servizio non conosce il dominio


def _get(url: str, timeout: int) -> Reply:
    resp = safe_get(url, timeout=timeout, headers={"Accept": "application/json"})
    if resp.status_code == 404:
        return Reply(url=url, raw=resp.content, data=None)
    resp.raise_for_status()
    try:
        data = resp.json()
    except ValueError:
        data = None
    return Reply(url=url, raw=resp.content, data=data)


class _Base(Tool):
    @classmethod
    def version(cls) -> str:
        return "1.0.0"

    @classmethod
    def category(cls) -> str:
        return "Network intelligence"


# ---- RDAP ------------------------------------------------------------------


class RdapTool(_Base):
    PUBLISHER = "RDAP (registro del dominio)"

    @classmethod
    def name(cls) -> str:
        return "rdap"

    @classmethod
    def description(cls) -> str:
        return "Registration data of a domain from its registry, through RDAP."

    def launch(self, domain: str) -> Reply:
        return _get(f"https://rdap.org/domain/{quote(domain)}", timeout=20)


def _day(value: Any) -> Optional[str]:
    return value[:10] if isinstance(value, str) and len(value) >= 10 else None


def _vcard_name(entity: Dict[str, Any]) -> Optional[str]:
    card = entity.get("vcardArray") or []
    for item in card[1] if len(card) > 1 else []:
        if isinstance(item, list) and len(item) >= 4 and item[0] in ("fn", "org"):
            value = item[3]
            if isinstance(value, list):
                value = " ".join(str(v) for v in value if v)
            if value:
                return str(value)
    return None


def rdap_fields(data: Dict[str, Any]) -> Dict[str, Any]:
    """Proprietà di registrazione di un dominio. I contatti dell'intestatario
    non vengono letti: qui interessa il registro, non la persona."""
    events = {
        e.get("eventAction"): _day(e.get("eventDate"))
        for e in data.get("events") or []
        if isinstance(e, dict)
    }
    registrar = None
    registrar_id = None
    for entity in data.get("entities") or []:
        if "registrar" in (entity.get("roles") or []):
            registrar = _vcard_name(entity) or entity.get("handle")
            for public in entity.get("publicIds") or []:
                if "IANA" in str(public.get("type", "")):
                    registrar_id = public.get("identifier")
            break
    servers = sorted(
        {
            str(ns.get("ldhName")).lower().rstrip(".")
            for ns in data.get("nameservers") or []
            if ns.get("ldhName")
        }
    )
    fields = {
        "registered_on": events.get("registration"),
        "expires_on": events.get("expiration"),
        "registration_updated_on": events.get("last changed"),
        "registrar": registrar,
        "registrar_iana_id": str(registrar_id) if registrar_id else None,
        "registration_status": ", ".join(data.get("status") or []) or None,
        "nameservers": ", ".join(servers) or None,
    }
    return {k: v for k, v in fields.items() if v}


# ---- Certificate Transparency ---------------------------------------------


class CrtShTool(_Base):
    PUBLISHER = "crt.sh (Certificate Transparency)"

    @classmethod
    def name(cls) -> str:
        return "crtsh"

    @classmethod
    def description(cls) -> str:
        return "Certificates logged for a domain and its subdomains."

    def launch(self, domain: str) -> Reply:
        return _get(f"https://crt.sh/?q={quote('%.' + domain)}&output=json", timeout=60)


def certificate_names(rows: List[Dict[str, Any]], domain: str) -> Dict[str, Dict]:
    """Per ogni nome sotto `domain` visto in un certificato: prima e ultima
    data di emissione e quanti certificati lo riportano."""
    domain = domain.lower()
    names: Dict[str, Dict[str, Any]] = {}
    for row in rows or []:
        issued = _day(row.get("not_before"))
        for raw in str(row.get("name_value") or "").splitlines():
            name = raw.strip().lower().removeprefix("*.")
            if not name or name == domain or not name.endswith("." + domain):
                continue
            seen = names.setdefault(
                name, {"first": issued, "last": issued, "certificates": 0}
            )
            seen["certificates"] += 1
            if issued:
                seen["first"] = min(filter(None, [seen["first"], issued]))
                seen["last"] = max(filter(None, [seen["last"], issued]))
    return names


def certificate_issuers(rows: List[Dict[str, Any]]) -> List[str]:
    found = set()
    for row in rows or []:
        for part in str(row.get("issuer_name") or "").split(","):
            key, _, value = part.strip().partition("=")
            if key == "O" and value:
                found.add(value.strip('"'))
    return sorted(found)


# ---- Wayback Machine -------------------------------------------------------


class WaybackTool(_Base):
    PUBLISHER = "Internet Archive (Wayback Machine)"
    CDX = "https://web.archive.org/cdx/search/cdx"

    @classmethod
    def name(cls) -> str:
        return "wayback"

    @classmethod
    def description(cls) -> str:
        return "Capture history of a domain's home page in the Wayback Machine."

    def launch(self, domain: str) -> Reply:
        """Una cattura per anno della pagina iniziale, e in coda l'ultima."""
        base = {"url": domain, "output": "json", "fl": "timestamp,original,statuscode"}
        yearly = _get(
            f"{self.CDX}?{urlencode({**base, 'collapse': 'timestamp:4', 'limit': 60})}",
            timeout=45,
        )
        latest = _get(f"{self.CDX}?{urlencode({**base, 'limit': -1})}", timeout=45)
        rows = (yearly.data or [])[1:] + (latest.data or [])[1:]
        raw = json.dumps(
            {"yearly": yearly.data, "latest": latest.data, "latest_url": latest.url}
        ).encode()
        return Reply(url=yearly.url, raw=raw, data=rows)


def snapshot_url(timestamp: str, original: str) -> str:
    return f"https://web.archive.org/web/{timestamp}/{original}"


def _stamp_day(timestamp: str) -> Optional[str]:
    if len(timestamp) < 8 or not timestamp[:8].isdigit():
        return None
    return f"{timestamp[:4]}-{timestamp[4:6]}-{timestamp[6:8]}"


def archive_fields(rows: List[List[str]]) -> Dict[str, Any]:
    captures = sorted(
        (r for r in rows or [] if len(r) >= 2 and _stamp_day(str(r[0]))),
        key=lambda r: str(r[0]),
    )
    if not captures:
        return {}
    first, last = captures[0], captures[-1]
    years = sorted({str(r[0])[:4] for r in captures})
    return {
        "archive_first_capture": _stamp_day(str(first[0])),
        "archive_first_capture_url": snapshot_url(str(first[0]), str(first[1])),
        "archive_last_capture": _stamp_day(str(last[0])),
        "archive_last_capture_url": snapshot_url(str(last[0]), str(last[1])),
        "archive_years": ", ".join(years),
    }
