"""Osiris: ricontrollo periodico delle entità sotto osservazione.

Un'osservazione lega un caso, uno sketch, un modulo e un'entità. A ogni giro
il modulo viene rilanciato su quell'entità come farebbe chi indaga: passa dal
caso, va a registro, scrive asserzioni con fonte. Ciò che il caso afferma dopo
e non affermava prima è la novità.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from osiris_core import CaseNotCollectable, Store

from .provenance import archive_dir

log = logging.getLogger(__name__)

Runner = Callable[[Any], None]


def _run_enricher(watch: Any, session: Session) -> None:
    from flowsint_enrichers import ENRICHER_REGISTRY, load_all_enrichers

    from .services import create_vault_service

    load_all_enrichers()
    if not ENRICHER_REGISTRY.enricher_exists(watch.module):
        raise ValueError(f"Modulo sconosciuto: {watch.module}")
    vault = None
    if watch.owner_id:
        try:
            vault = create_vault_service(session).for_user(uuid.UUID(watch.owner_id))
        except Exception as e:
            log.warning("Osiris: vault non disponibile per l'osservazione: %s", e)
    enricher = ENRICHER_REGISTRY.get_enricher(
        name=watch.module,
        sketch_id=watch.sketch_id,
        scan_id=uuid.uuid4(),
        vault=vault,
        params={},
    )
    asyncio.run(enricher.execute(values=[watch.target]))


def run_watch(
    session: Session, watch_id: str, runner: Optional[Runner] = None
) -> dict[str, Any]:
    """Esegue un'osservazione e restituisce l'esito: novità, errore o salto."""
    store = Store(session=session, archive_dir=archive_dir())
    watch = next((w for w in store.watches() if w.id == watch_id), None)
    if watch is None:
        return {"watch": watch_id, "skipped": "osservazione inesistente"}
    case = store.get_case(watch.case_id)
    summary: dict[str, Any] = {"watch": watch.id, "target": watch.target}
    try:
        if case is None or not case.investigation_id:
            raise CaseNotCollectable("caso senza indagine")
        store.authorize_collection(
            case.investigation_id, f"monitor:{watch.module}", [watch.target]
        )
    except CaseNotCollectable as e:
        return {**summary, "skipped": str(e)}
    before = store.triples(watch.case_id)
    error = ""
    try:
        if runner is not None:
            runner(watch)
        else:
            _run_enricher(watch, session)
    except Exception as e:
        session.rollback()
        error = str(e) or e.__class__.__name__
    changes = store.record_watch_run(watch.id, before, error=error)
    return {**summary, "changes": len(changes), "error": error}


def run_all_watches(
    session: Session, runner: Optional[Runner] = None
) -> list[dict[str, Any]]:
    store = Store(session=session, archive_dir=archive_dir())
    return [run_watch(session, w.id, runner) for w in store.watches()]
