"""Osiris: ciò che un arricchitore scrive nel grafo diventa asserzione con fonte.

Ogni esecuzione apre un `Recorder` legato al caso dell'indagine. Il recorder
registra una fonte per l'esecuzione, un'asserzione per ogni proprietà di ogni
nodo creato e una per ogni relazione, e alla fine archivia come copia della
fonte l'insieme di ciò che l'arricchitore ha prodotto.

Limite noto: la copia archiviata è l'estratto prodotto dall'arricchitore, non
la risposta grezza del servizio interrogato, che la classe base non vede.
"""

from __future__ import annotations

import json
import logging
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Any, Callable, Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session

from osiris_core import CaseNotCollectable, Kind, Reliability, Store

from .logger import Logger
from .models import Sketch

log = logging.getLogger(__name__)

SKIPPED_PROPS = {"nodeLabel"}


def entity_id(obj: BaseModel) -> str:
    label = getattr(obj, "nodeLabel", None) or ""
    return f"{obj.__class__.__name__.lower()}:{label}"


def _scalars(prefix: str, value: Any):
    """Appiattisce dizionari annidati in coppie (proprietà, valore testuale)."""
    if value is None or value == "" or value == [] or value == {}:
        return
    if isinstance(value, dict):
        for key, inner in value.items():
            if key in SKIPPED_PROPS:
                continue
            yield from _scalars(f"{prefix}.{key}" if prefix else str(key), inner)
    elif isinstance(value, list):
        if all(not isinstance(v, (dict, list)) for v in value):
            for v in value:
                yield from _scalars(prefix, v)
        else:
            yield prefix, json.dumps(value, ensure_ascii=False, sort_keys=True)
    else:
        yield prefix, value if isinstance(value, str) else json.dumps(value)


class Recorder:
    def __init__(self, store: Store, case_id: str, module: str, scan_id: str):
        self._store = store
        self._case_id = case_id
        self._module = module
        self._seen: set[tuple] = set()
        self._produced: list[dict[str, Any]] = []
        self._evidence = None
        self._source = store.add_source(
            case_id,
            f"osiris:enricher/{module}?scan={scan_id}",
            publisher=module,
            media_type="application/json",
        )

    def _assert(
        self,
        eid: str,
        schema: str,
        prop: str,
        value: str,
        kind: Kind = Kind.FACT,
        valid_from: Optional[date] = None,
        valid_to: Optional[date] = None,
    ) -> None:
        source = self._evidence or self._source
        key = (eid, prop, value, source.id, valid_from, valid_to)
        if key in self._seen:
            return
        self._seen.add(key)
        self._store.assert_(
            self._case_id,
            eid,
            schema,
            prop,
            value,
            source_id=source.id,
            kind=kind,
            valid_from=valid_from,
            valid_to=valid_to,
        )

    @contextmanager
    def evidence(
        self,
        url: str,
        content: bytes,
        *,
        publisher: str = "",
        license: str = "",
        reliability: Reliability = Reliability.F,
        media_type: str = "application/json",
    ) -> Iterator[None]:
        """Attribuisce ciò che viene creato nel blocco a un documento preciso:
        la risposta grezza di un servizio, archiviata con il suo indirizzo."""
        previous = self._evidence
        self._evidence = self._store.add_source(
            self._case_id,
            url,
            content,
            publisher=publisher,
            license=license,
            reliability=reliability,
            media_type=media_type,
        )
        try:
            yield
        finally:
            self._evidence = previous

    def node(self, obj: BaseModel) -> None:
        eid = entity_id(obj)
        schema = obj.__class__.__name__
        data = obj.model_dump(mode="json", exclude_unset=True)
        self._produced.append({"entity": eid, "schema": schema, "properties": data})
        for prop, value in _scalars("", data):
            self._assert(eid, schema, prop, value)

    def relationship(
        self,
        from_obj: BaseModel,
        to_obj: BaseModel,
        label: str,
        kind: Kind = Kind.FACT,
        valid_from: Optional[date] = None,
        valid_to: Optional[date] = None,
    ) -> None:
        src, dst = entity_id(from_obj), entity_id(to_obj)
        produced = {"from": src, "to": dst, "relationship": label}
        if valid_from:
            produced["from_date"] = valid_from.isoformat()
        if valid_to:
            produced["to_date"] = valid_to.isoformat()
        self._produced.append(produced)
        self._assert(
            src,
            from_obj.__class__.__name__,
            f"rel:{label}",
            dst,
            kind,
            valid_from,
            valid_to,
        )

    def finish(self) -> None:
        """Archivia la copia dell'esecuzione. Senza prodotti non archivia nulla."""
        if not self._produced:
            return
        body = json.dumps(
            {"module": self._module, "produced": self._produced},
            ensure_ascii=False,
            sort_keys=True,
        ).encode()
        self._store.attach_content(self._source.id, body)


def archive_dir() -> str:
    return os.environ.get("OSIRIS_ARCHIVE_DIR", "osiris-archive")


def open_recorder(
    sketch_id: str,
    module: str,
    scan_id: Any,
    session_factory: Optional[Callable[[], Session]] = None,
) -> tuple[Optional[Recorder], Optional[Session]]:
    """Recorder per l'esecuzione, oppure (None, None) se lo sketch non ha un
    caso aperto: i lanci dall'API sono già filtrati, qui restano i test e le
    esecuzioni di sistema."""
    try:
        sketch_uuid = uuid.UUID(str(sketch_id))
    except ValueError:
        return None, None
    if session_factory is None:
        from .postgre_db import SessionLocal

        session_factory = SessionLocal
    session = session_factory()
    try:
        sketch = session.get(Sketch, sketch_uuid)
        if sketch is None or sketch.investigation_id is None:
            session.close()
            return None, None
        store = Store(session=session, archive_dir=archive_dir())
        case = store.case_for_investigation(str(sketch.investigation_id))
        if case is None:
            session.close()
            return None, None
        return Recorder(store, case.id, module, str(scan_id)), session
    except CaseNotCollectable:
        session.close()
        return None, None
    except Exception as e:  # il database non raggiungibile non ferma l'arricchitore
        session.close()
        Logger.error(str(sketch_id), {"message": f"Osiris: registro non aperto: {e}"})
        return None, None


def purge_expired_cases(
    session: Session,
    clear_graph: Optional[Callable[[str], Any]] = None,
    today: Optional[date] = None,
) -> list[str]:
    """Cancella i dati dei casi scaduti: prima il grafo di ogni sketch
    dell'indagine, poi asserzioni, fonti e copie. Se il grafo non si lascia
    svuotare il caso resta com'è e si riprova al giro successivo, così non
    restano nodi senza più un caso che ne risponda."""
    if clear_graph is None:
        from .graph import create_graph_service

        def clear_graph(sketch_id: str) -> Any:
            return create_graph_service(
                sketch_id=sketch_id, enable_batching=False
            ).delete_all_sketch_nodes()

    store = Store(session=session, archive_dir=archive_dir())
    purged = []
    for case in store.expired_cases(today):
        case_id, investigation_id = case.id, case.investigation_id
        try:
            if investigation_id:
                sketches = session.query(Sketch).filter(
                    Sketch.investigation_id == uuid.UUID(investigation_id)
                )
                for sketch in sketches:
                    clear_graph(str(sketch.id))
            store.purge_case(case_id)
            purged.append(case_id)
        except Exception as e:
            session.rollback()
            log.error("Osiris: caso %s non cancellato: %s", case_id, e)
    return purged


# Il vaglio di un'ipotesi si riflette sul grafo: l'arco scartato sparisce,
# «forse coincide con» confermato diventa «coincide con».
_MATCH_EDGE = """
MATCH (a:$($from_type) {nodeLabel: $from_label, sketch_id: $sketch_id})
      -[r:$($rel_label) {sketch_id: $sketch_id}]->
      (b {nodeLabel: $to_label, sketch_id: $sketch_id})
WHERE r.deleted_at IS NULL AND a.deleted_at IS NULL AND b.deleted_at IS NULL
"""
RETIRE_EDGE = _MATCH_EDGE + "SET r.deleted_at = $now RETURN count(r) AS changed"
REPLACE_EDGE = (
    _MATCH_EDGE
    + """SET r.deleted_at = $now
MERGE (a)-[n:$($new_label) {sketch_id: $sketch_id}]->(b)
SET n.deleted_at = null
RETURN count(n) AS changed"""
)


def reflect_review(
    session: Session,
    investigation_id: str,
    hypothesis: Any,
    run_query: Optional[Callable[[str, str, dict], list]] = None,
) -> int:
    """Porta sul grafo l'esito del vaglio di un'ipotesi su una relazione.
    Restituisce il numero di archi modificati negli sketch dell'indagine;
    un errore del grafo va nel log e non annulla il vaglio, già registrato."""
    if not hypothesis.prop.startswith("rel:") or hypothesis.review is None:
        return 0
    rel_label = hypothesis.prop[4:]
    if hypothesis.review == "rejected":
        cypher, extra = RETIRE_EDGE, {}
    elif rel_label == "POSSIBLY_SAME_AS":
        cypher, extra = REPLACE_EDGE, {"new_label": "SAME_AS"}
    else:
        return 0  # un legame confermato resta l'arco che era
    if run_query is None:
        from .graph import create_graph_service

        def run_query(sketch_id: str, query: str, params: dict) -> list:
            service = create_graph_service(sketch_id=sketch_id, enable_batching=False)
            return service.repository.query(query, params)

    params = {
        "from_type": hypothesis.schema,
        "from_label": hypothesis.entity_id.split(":", 1)[-1],
        "to_label": hypothesis.value.split(":", 1)[-1],
        "rel_label": rel_label,
        "now": datetime.now(timezone.utc).isoformat(),
        **extra,
    }
    changed = 0
    sketches = session.query(Sketch).filter(
        Sketch.investigation_id == uuid.UUID(str(investigation_id))
    )
    for sketch in sketches:
        try:
            rows = run_query(
                str(sketch.id), cypher, {**params, "sketch_id": str(sketch.id)}
            )
            changed += int(rows[0]["changed"]) if rows else 0
        except Exception as e:
            log.error("Osiris: grafo non aggiornato dopo il vaglio: %s", e)
    return changed
