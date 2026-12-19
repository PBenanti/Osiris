from celery import Celery

from .config import settings

celery = Celery(
    "flowsint",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "flowsint_core.tasks.event",
        "flowsint_core.tasks.enricher",
        "flowsint_core.tasks.flow",
        "flowsint_core.tasks.osiris",
    ],
)

celery.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_time_limit=3600,  # 1 hour
    worker_max_tasks_per_child=1000,
    # Osiris: una volta al giorno cancella i dati dei casi scaduti. Gira solo
    # se il worker è avviato con -B (vedi docker-compose.dev.yml).
    beat_schedule={
        "osiris-purge-expired": {
            "task": "osiris_purge_expired",
            "schedule": 24 * 60 * 60,
        },
        "osiris-run-watches": {
            "task": "osiris_run_watches",
            "schedule": 24 * 60 * 60,
        },
    },
    worker_prefetch_multiplier=4,  # Allow each worker to prefetch up to 4 tasks
)
