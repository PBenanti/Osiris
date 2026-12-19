"""Osiris: manutenzione periodica dei casi."""

from typing import List

from ..core.celery import celery
from ..core.postgre_db import SessionLocal
from ..core.provenance import purge_expired_cases


@celery.task(name="osiris_purge_expired")
def purge_expired() -> List[str]:
    """Cancella grafo, asserzioni, fonti e copie dei casi oltre la data di
    conservazione."""
    session = SessionLocal()
    try:
        return purge_expired_cases(session)
    finally:
        session.close()
