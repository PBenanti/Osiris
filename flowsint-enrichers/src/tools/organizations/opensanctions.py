"""Client dell'API di confronto di OpenSanctions (https://api.opensanctions.org).

Richiede una chiave. Ogni interrogazione consuma un credito del conto, quindi
l'arricchitore ne fa una sola per organizzazione. Dati in licenza CC BY-NC 4.0:
l'uso commerciale richiede una licenza a parte.
"""

import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from flowsint_core.core.url_safety import safe_session

from ..base import Tool

API = "https://api.opensanctions.org"
ENTITY_PAGE = "https://www.opensanctions.org/entities"
PUBLISHER = "OpenSanctions"
LICENSE = "CC BY-NC 4.0"


@dataclass
class Reply:
    url: str
    raw: bytes
    results: List[Dict[str, Any]]


class OpenSanctionsTool(Tool):
    @classmethod
    def name(cls) -> str:
        return "opensanctions"

    @classmethod
    def version(cls) -> str:
        return "1.0.0"

    @classmethod
    def description(cls) -> str:
        return "Screens a legal entity against sanctions and other risk lists consolidated by OpenSanctions."

    @classmethod
    def category(cls) -> str:
        return "Business intelligence"

    def launch(self, api_key: str, properties: Dict[str, List[str]]) -> Reply:
        url = f"{API}/match/default"
        body = {"queries": {"q": {"schema": "Organization", "properties": properties}}}
        with safe_session() as session:
            resp = session.post(
                url,
                json=body,
                headers={"Authorization": f"ApiKey {api_key}"},
                timeout=30,
            )
        resp.raise_for_status()
        answer = (resp.json().get("responses") or {}).get("q") or {}
        # La copia archiviata porta anche la domanda: senza, la risposta di un
        # confronto non dice a che cosa risponde.
        raw = json.dumps(
            {"request": body, "response": resp.json()}, ensure_ascii=False
        ).encode()
        return Reply(url=url, raw=raw, results=answer.get("results") or [])


def query_properties(
    name: str, lei: Optional[str] = None, jurisdiction: Optional[str] = None
) -> Dict[str, List[str]]:
    props: Dict[str, List[str]] = {"name": [name]}
    if lei:
        props["leiCode"] = [lei]
    if jurisdiction:
        # GLEIF usa codici come US-CA: a OpenSanctions basta il paese.
        props["jurisdiction"] = [jurisdiction.split("-")[0]]
    return props


def _joined(values: Any) -> Optional[str]:
    if not values:
        return None
    return ", ".join(sorted({str(v) for v in values}))


def to_fields(result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Campi di Organization da un risultato. None per persone e risultati
    senza nome: questo modulo riguarda le organizzazioni."""
    if result.get("schema") == "Person" or not result.get("caption"):
        return None
    props = result.get("properties") or {}
    entity_id = result.get("id")
    fields = {
        "name": result["caption"],
        "opensanctions_id": entity_id,
        "opensanctions_url": f"{ENTITY_PAGE}/{entity_id}/" if entity_id else None,
        "watchlist_topics": _joined(props.get("topics")),
        "watchlist_programs": _joined(props.get("programId")),
        "watchlist_datasets": _joined(result.get("datasets")),
        "watchlist_target": result.get("target"),
        "match_score": result.get("score"),
        "lei": (props.get("leiCode") or [None])[0],
        "country": _joined(props.get("country")),
    }
    return {k: v for k, v in fields.items() if v not in (None, "")}
