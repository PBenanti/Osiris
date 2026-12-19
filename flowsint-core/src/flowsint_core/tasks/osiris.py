"""Osiris: manutenzione periodica dei casi."""

from typing import List

from osiris_core import Store

from ..core.celery import celery
from ..core.postgre_db import SessionLocal
from ..core.provenance import archive_dir


@celery.task(name="osiris_purge_expired")
def purge_expired() -> List[str]:
    """Cancella asserzioni, fonti e copie dei casi oltre la data di conservazione."""
    session = SessionLocal()
    try:
        return Store(session=session, archive_dir=archive_dir()).purge_expired()
    finally:
        session.close()
