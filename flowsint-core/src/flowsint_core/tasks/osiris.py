"""Osiris: manutenzione periodica dei casi."""

from typing import Any, Dict, List

from osiris_core import Store

from ..core.assistant import AssistantError, advise
from ..core.celery import celery
from ..core.monitor import run_all_watches, run_watch
from ..core.postgre_db import SessionLocal
from ..core.provenance import archive_dir, purge_expired_cases


@celery.task(name="osiris_purge_expired")
def purge_expired() -> List[str]:
    """Cancella grafo, asserzioni, fonti e copie dei casi oltre la data di
    conservazione."""
    session = SessionLocal()
    try:
        return purge_expired_cases(session)
    finally:
        session.close()


@celery.task(name="osiris_run_watches")
def run_watches() -> List[Dict[str, Any]]:
    """Ricontrolla ogni entità sotto osservazione nei casi ancora aperti."""
    session = SessionLocal()
    try:
        return run_all_watches(session)
    finally:
        session.close()


@celery.task(name="osiris_run_watch")
def run_one_watch(watch_id: str) -> Dict[str, Any]:
    """Ricontrolla subito una sola osservazione."""
    session = SessionLocal()
    try:
        return run_watch(session, watch_id)
    finally:
        session.close()


@celery.task(name="osiris_advise")
def advise_on_case(case_id: str) -> Dict[str, Any]:
    """Interroga il modello locale sul caso. Può richiedere minuti."""
    session = SessionLocal()
    try:
        store = Store(session=session, archive_dir=archive_dir())
        return advise(store, case_id).to_dict()
    except AssistantError as e:
        return {"error": str(e)}
    finally:
        session.close()
