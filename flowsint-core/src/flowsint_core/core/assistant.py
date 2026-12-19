"""Osiris: assistente d'indagine su modello locale.

Un modello linguistico eseguito in locale (Ollama) legge le asserzioni del
caso e propone lacune, contraddizioni e piste. Tre regole:

- i dati del caso non lasciano la macchina;
- ogni osservazione deve rinviare ad almeno un'asserzione esistente: quelle
  senza rinvio valido vengono scartate prima di arrivare a chi indaga;
- l'assistente non scrive nel caso: propone, e basta.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass
from typing import Any, Callable, Optional

import requests

from osiris_core import Kind, Store
from osiris_core.report import PROP, REL

DEFAULT_URL = "http://ollama:11434"
DEFAULT_MODEL = "llama3.2"
MAX_ASSERTIONS = 300
KINDS = {"lacuna", "contraddizione", "pista"}
KIND_WORD = {
    Kind.FACT: "fatto",
    Kind.INFERENCE: "inferenza",
    Kind.HYPOTHESIS: "ipotesi",
}

SYSTEM = """Sei l'assistente di chi conduce un'indagine su fonti aperte. Ricevi \
l'elenco delle asserzioni di un caso, ciascuna con una sigla tra parentesi quadre \
(per esempio [A12]), e la finalità dichiarata dell'indagine.

Il tuo compito è segnalare, in italiano:
- lacune: ciò che manca per rispondere alla finalità;
- contraddizioni: asserzioni che non possono essere vere insieme;
- piste: verifiche concrete che i dati suggeriscono.

Regole inderogabili:
1. Usa solo ciò che è nell'elenco. Non aggiungere fatti che conosci da altre fonti.
2. Ogni osservazione deve citare le sigle delle asserzioni su cui poggia.
3. Un'ipotesi non è un fatto: non trattarla come accertata.
4. Non trarre conclusioni su persone fisiche.
5. Al massimo otto osservazioni, ciascuna di una o due frasi.

Rispondi solo con un oggetto JSON di questa forma:
{"osservazioni": [{"tipo": "lacuna|contraddizione|pista", "testo": "...", "rinvii": ["A1", "A7"]}]}"""


class AssistantError(RuntimeError):
    pass


@dataclass
class Observation:
    kind: str
    text: str
    references: list[dict[str, str]]


@dataclass
class Advice:
    model: str
    observations: list[Observation]
    discarded: int  # osservazioni scartate perché senza rinvio valido
    considered: int  # asserzioni passate al modello
    truncated: bool  # il caso ne aveva di più

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _label(entity_id: str) -> str:
    return entity_id.split(":", 1)[1] if ":" in entity_id else entity_id


def describe(a: Any) -> str:
    """Un'asserzione in una riga leggibile dal modello."""
    if a.prop.startswith("rel:"):
        body = f"{_label(a.entity_id)} — {REL.get(a.prop[4:], a.prop[4:])} — {_label(a.value)}"
    else:
        body = f"{_label(a.entity_id)} — {PROP.get(a.prop, a.prop)}: {a.value}"
    status = KIND_WORD[a.kind]
    if a.review == "confirmed":
        status += " confermata"
    elif a.review == "rejected":
        status += " scartata"
    return f"{body} ({status})"


def build_prompt(store: Store, case_id: str) -> tuple[str, dict[str, Any], bool]:
    """Il testo da dare al modello e la mappa sigla → asserzione."""
    case = store.get_case(case_id)
    if case is None:
        raise AssistantError("Caso inesistente.")
    rows = [a for a in store.assertions(case_id) if a.review != "rejected"]
    truncated = len(rows) > MAX_ASSERTIONS
    rows = rows[:MAX_ASSERTIONS]
    index = {f"A{n}": a for n, a in enumerate(rows, start=1)}
    lines = [f"[{sigla}] {describe(a)}" for sigla, a in index.items()]
    text = (
        f"Finalità dell'indagine: {case.purpose}\n"
        + (f"Perimetro: {case.scope}\n" if case.scope else "")
        + "\nAsserzioni del caso:\n"
        + "\n".join(lines)
    )
    return text, index, truncated


def call_ollama(system: str, user: str, model: str, url: str) -> str:
    """Una sola risposta, non in flusso, vincolata a JSON."""
    try:
        resp = requests.post(
            f"{url.rstrip('/')}/api/chat",
            json={
                "model": model,
                "stream": False,
                "format": "json",
                "options": {"temperature": 0.2},
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
            },
            timeout=1800,
        )
    except requests.RequestException as e:
        raise AssistantError(
            f"Il modello locale non risponde ({url}): {e}. Verificare che il "
            "servizio ollama sia attivo."
        )
    if resp.status_code == 404:
        raise AssistantError(
            f"Il modello «{model}» non è stato scaricato. Eseguire: docker compose "
            f"-f docker-compose.dev.yml exec ollama ollama pull {model}"
        )
    if not resp.ok:
        raise AssistantError(f"Errore del modello locale: {resp.text[:300]}")
    return ((resp.json().get("message") or {}).get("content")) or ""


def parse(answer: str, index: dict[str, Any]) -> tuple[list[Observation], int]:
    """Tiene solo le osservazioni ben formate che rinviano ad asserzioni vere."""
    try:
        data = json.loads(answer)
    except ValueError:
        match = re.search(r"\{.*\}", answer, re.S)
        if not match:
            raise AssistantError("Il modello non ha risposto nel formato atteso.")
        try:
            data = json.loads(match.group(0))
        except ValueError:
            raise AssistantError("Il modello non ha risposto nel formato atteso.")
    items = data.get("osservazioni") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise AssistantError("Il modello non ha risposto nel formato atteso.")
    kept: list[Observation] = []
    discarded = 0
    for item in items:
        if not isinstance(item, dict):
            discarded += 1
            continue
        text = str(item.get("testo") or "").strip()
        kind = str(item.get("tipo") or "").strip().lower()
        cited = item.get("rinvii")
        cited = cited if isinstance(cited, list) else []
        valid = []
        for ref in cited:
            sigla = str(ref).strip().strip("[]").upper()
            if sigla in index and sigla not in [v["id"] for v in valid]:
                valid.append({"id": sigla, "text": describe(index[sigla])})
        if not text or not valid:
            discarded += 1
            continue
        kept.append(Observation(kind if kind in KINDS else "pista", text[:600], valid))
    return kept, discarded


def advise(
    store: Store,
    case_id: str,
    ask: Optional[Callable[[str, str, str, str], str]] = None,
) -> Advice:
    """Interroga il modello locale sul caso e ne filtra la risposta."""
    model = os.environ.get("OSIRIS_LLM_MODEL", DEFAULT_MODEL)
    url = os.environ.get("OLLAMA_URL", DEFAULT_URL)
    prompt, index, truncated = build_prompt(store, case_id)
    if not index:
        raise AssistantError("Il caso non ha ancora asserzioni su cui ragionare.")
    answer = (ask or call_ollama)(SYSTEM, prompt, model, url)
    observations, discarded = parse(answer, index)
    with store._tx() as s:
        store._log(
            s,
            "assistant",
            "advise",
            f"{model}: {len(observations)} osservazioni, {discarded} scartate",
            case_id,
        )
    return Advice(
        model=model,
        observations=observations,
        discarded=discarded,
        considered=len(index),
        truncated=truncated,
    )
