"""Due fonti di riferimento pubbliche e senza chiave:

- Wikidata, per gli identificativi incrociati di un'organizzazione;
- GDELT, per gli articoli di stampa che la nominano.
"""

import json
from dataclasses import dataclass
from datetime import date
from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from flowsint_core.core.url_safety import safe_get

from ..base import Tool

USER_AGENT = "Osiris/0.1 (personal research tool)"


@dataclass
class Reply:
    url: str
    raw: bytes
    data: Any


def _get(url: str, timeout: int = 30) -> Reply:
    resp = safe_get(
        url,
        timeout=timeout,
        headers={"Accept": "application/json", "User-Agent": USER_AGENT},
    )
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
        return "Reference data"


# ---- Wikidata --------------------------------------------------------------

# Proprietà lette da una scheda: identificativi e dati d'anagrafe.
P_INSTANCE, P_COUNTRY, P_INCEPTION, P_WEBSITE = "P31", "P17", "P571", "P856"
P_LEI, P_PARENT, P_HQ, P_ISIN = "P1278", "P749", "P159", "P946"
Q_HUMAN = "Q5"


class WikidataTool(_Base):
    PUBLISHER = "Wikidata"
    LICENSE = "CC0 1.0"
    API = "https://www.wikidata.org/w/api.php"

    @classmethod
    def name(cls) -> str:
        return "wikidata"

    @classmethod
    def description(cls) -> str:
        return "Wikidata items matching a name, with their cross-identifiers."

    def launch(self, name: str, language: str = "it", limit: int = 5) -> Reply:
        """Cerca per nome e, in una sola seconda chiamata, legge le schede."""
        found = _get(
            f"{self.API}?"
            + urlencode(
                {
                    "action": "wbsearchentities",
                    "search": name,
                    "language": language,
                    "uselang": language,
                    "type": "item",
                    "limit": limit,
                    "format": "json",
                }
            )
        )
        ids = [hit["id"] for hit in (found.data or {}).get("search", []) if "id" in hit]
        if not ids:
            return Reply(url=found.url, raw=found.raw, data={})
        items = _get(
            f"{self.API}?"
            + urlencode(
                {
                    "action": "wbgetentities",
                    "ids": "|".join(ids),
                    "props": "labels|descriptions|claims",
                    "languages": f"{language}|en",
                    "format": "json",
                }
            )
        )
        entities = (items.data or {}).get("entities", {})
        ordered = {qid: entities[qid] for qid in ids if qid in entities}
        raw = json.dumps({"search": found.data, "entities": items.data}).encode()
        return Reply(url=items.url, raw=raw, data=ordered)

    def entities(
        self, ids: List[str], language: str = "it", props: str = "labels|claims"
    ) -> Reply:
        """Legge fino a 50 schede per identificativo."""
        ids = list(dict.fromkeys(ids))[:50]
        reply = _get(
            f"{self.API}?"
            + urlencode(
                {
                    "action": "wbgetentities",
                    "ids": "|".join(ids),
                    "props": props,
                    "languages": f"{language}|en",
                    "format": "json",
                }
            )
        )
        found = (reply.data or {}).get("entities", {})
        return Reply(
            url=reply.url,
            raw=reply.raw,
            data={
                q: found[q]
                for q in ids
                if "missing" not in found.get(q, {"missing": 1})
            },
        )


def _values(entity: Dict[str, Any], prop: str) -> List[Any]:
    out = []
    for claim in (entity.get("claims") or {}).get(prop, []):
        if claim.get("rank") == "deprecated":
            continue
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if value is not None:
            out.append(value)
    return out


def _text(entity: Dict[str, Any], prop: str) -> Optional[str]:
    for value in _values(entity, prop):
        if isinstance(value, str):
            return value
    return None


def _ids(entity: Dict[str, Any], prop: str) -> List[str]:
    return [v["id"] for v in _values(entity, prop) if isinstance(v, dict) and "id" in v]


def _local(entity: Dict[str, Any], field: str, language: str) -> Optional[str]:
    texts = entity.get(field) or {}
    for lang in (language, "en"):
        if lang in texts and texts[lang].get("value"):
            return texts[lang]["value"]
    return None


def wikidata_fields(
    qid: str, entity: Dict[str, Any], language: str = "it"
) -> Optional[Dict[str, Any]]:
    """Campi di Organization da una scheda. None per le persone e per le
    schede senza nome: qui si cercano organizzazioni."""
    if Q_HUMAN in _ids(entity, P_INSTANCE):
        return None
    name = _local(entity, "labels", language)
    if not name:
        return None
    inception = None
    for value in _values(entity, P_INCEPTION):
        if isinstance(value, dict) and value.get("time"):
            stamp = value["time"].lstrip("+")
            precision = value.get("precision", 11)
            inception = stamp[:10] if precision >= 11 else stamp[:4]
            break
    fields = {
        "name": name,
        "wikidata_id": qid,
        "wikidata_url": f"https://www.wikidata.org/wiki/{qid}",
        "wikidata_description": _local(entity, "descriptions", language),
        "lei": _text(entity, P_LEI),
        "website": _text(entity, P_WEBSITE),
        "founded": inception,
        "isin": _text(entity, P_ISIN),
        "wikidata_country": ", ".join(_ids(entity, P_COUNTRY)) or None,
        "wikidata_parent": ", ".join(_ids(entity, P_PARENT)) or None,
        "wikidata_headquarters": ", ".join(_ids(entity, P_HQ)) or None,
    }
    return {k: v for k, v in fields.items() if v}


# ---- Wikidata: cariche -----------------------------------------------------

# Dichiarazioni della scheda di un ente che nominano chi vi ricopre un ruolo.
ROLES = {
    "P169": "CHIEF_EXECUTIVE_OF",
    "P488": "CHAIRS",
    "P3320": "BOARD_MEMBER_OF",
    "P1037": "DIRECTS",
    "P6": "HEADS_GOVERNMENT_OF",
    "P112": "FOUNDED",
}
P_POSITION, P_START, P_END = "P39", "P580", "P582"


@dataclass
class Tenure:
    """Una carica: chi o che cosa (identificativo), in quale ruolo, quando."""

    qid: str
    role: str
    start: Optional[date] = None
    end: Optional[date] = None


def _day(value: Any, closing: bool = False) -> Optional[date]:
    """Una data di Wikidata. Quando è noto solo l'anno (o il mese) l'inizio è
    riportato al primo giorno e la fine all'ultimo."""
    if not isinstance(value, dict) or not value.get("time"):
        return None
    stamp, precision = value["time"], value.get("precision", 11)
    if not stamp.startswith("+") or precision < 9:
        return None
    try:
        year, month, day = int(stamp[1:5]), int(stamp[6:8]), int(stamp[9:11])
        if precision == 9:
            return date(year, 12, 31) if closing else date(year, 1, 1)
        if precision == 10:
            if not closing:
                return date(year, month, 1)
            following = date(year + month // 12, month % 12 + 1, 1)
            return date.fromordinal(following.toordinal() - 1)
        return date(year, month, day)
    except ValueError:
        return None


def _qualifier(
    claim: Dict[str, Any], prop: str, closing: bool = False
) -> Optional[date]:
    for snak in (claim.get("qualifiers") or {}).get(prop, []):
        found = _day((snak.get("datavalue") or {}).get("value"), closing)
        if found:
            return found
    return None


def _tenures(entity: Dict[str, Any], prop: str, role: str) -> List[Tenure]:
    out = []
    for claim in (entity.get("claims") or {}).get(prop, []):
        if claim.get("rank") == "deprecated":
            continue
        value = ((claim.get("mainsnak") or {}).get("datavalue") or {}).get("value")
        if isinstance(value, dict) and value.get("id"):
            out.append(
                Tenure(
                    qid=value["id"],
                    role=role,
                    start=_qualifier(claim, P_START),
                    end=_qualifier(claim, P_END, closing=True),
                )
            )
    return out


def wikidata_officers(entity: Dict[str, Any]) -> List[Tenure]:
    """Chi ricopre o ha ricoperto un ruolo nell'ente, secondo la sua scheda."""
    return [t for prop, role in ROLES.items() for t in _tenures(entity, prop, role)]


def wikidata_offices(entity: Dict[str, Any]) -> List[Tenure]:
    """Le cariche ricoperte secondo la scheda di una persona. Si legge solo
    questa dichiarazione: il resto della scheda non entra nel caso."""
    return _tenures(entity, P_POSITION, "HELD_OFFICE")


def is_human(entity: Dict[str, Any]) -> bool:
    return Q_HUMAN in _ids(entity, P_INSTANCE)


def label(entity: Dict[str, Any], language: str = "it") -> Optional[str]:
    return _local(entity, "labels", language)


# ---- GDELT -----------------------------------------------------------------


class GdeltTool(_Base):
    PUBLISHER = "GDELT Project"
    API = "https://api.gdeltproject.org/api/v2/doc/doc"

    @classmethod
    def name(cls) -> str:
        return "gdelt"

    @classmethod
    def description(cls) -> str:
        return "Recent news articles that mention a name, from the GDELT index."

    def launch(self, name: str, limit: int = 50) -> Reply:
        phrase = name.replace('"', " ").strip()
        return _get(
            f"{self.API}?"
            + urlencode(
                {
                    "query": f'"{phrase}"',
                    "mode": "artlist",
                    "format": "json",
                    "maxrecords": limit,
                    "sort": "datedesc",
                }
            ),
            timeout=45,
        )


def article_fields(article: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    url = article.get("url")
    if not url or not str(url).startswith(("http://", "https://")):
        return None
    seen = str(article.get("seendate") or "")
    day = f"{seen[:4]}-{seen[4:6]}-{seen[6:8]}" if seen[:8].isdigit() else None
    fields = {
        "url": url,
        "title": article.get("title"),
        "published_on": day,
        "outlet": article.get("domain"),
        "language": article.get("language"),
        "outlet_country": article.get("sourcecountry"),
    }
    return {k: v for k, v in fields.items() if v}
