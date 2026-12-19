"""Casi: la dichiarazione di finalità e scadenza che autorizza la raccolta."""

import os
from datetime import date, datetime
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from flowsint_core.core.celery import celery
from flowsint_core.core.documents import UnsupportedDocument, ingest, search_archive
from flowsint_core.core.graph import create_graph_service
from flowsint_core.core.models import Profile, Sketch
from flowsint_core.core.postgre_db import get_db
from flowsint_core.core.provenance import reflect_review
from flowsint_core.core.services import (
    NotFoundError,
    PermissionDeniedError,
    create_investigation_service,
)
from osiris_core import CaseNotCollectable, OsirisError, Reliability, Store
from osiris_core.report import build_report, timeline

router = APIRouter()


def get_store(db: Session = Depends(get_db)) -> Store:
    return Store(
        session=db,
        archive_dir=os.environ.get("OSIRIS_ARCHIVE_DIR", "osiris-archive"),
    )


class CaseCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    purpose: str
    retain_until: date
    scope: str = ""


class CaseRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    investigation_id: Optional[str]
    title: str
    purpose: str
    scope: str
    status: str
    opened_at: datetime
    retain_until: date
    collectable: bool = False
    n_assertions: int = 0
    n_entities: int = 0
    n_sources: int = 0
    n_pending: int = 0


class AssertionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    entity_id: str
    schema_name: str = Field(validation_alias="schema")
    prop: str
    value: str
    kind: str
    confidence: float
    valid_from: Optional[date]
    valid_to: Optional[date]
    collected_at: datetime
    source_id: Optional[str]
    source_url: Optional[str] = None
    source_publisher: Optional[str] = None
    note: str = ""
    review: Optional[str] = None
    review_note: str = ""
    graph_changes: Optional[int] = None


class ReviewBody(BaseModel):
    confirmed: bool
    note: str = ""


class AuditRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    seq: int
    at: datetime
    module: str
    action: str
    target: str


def _require(db: Session, user: Profile, investigation_id: UUID, action: str) -> None:
    """Stessi permessi dell'indagine: chi la legge vede il caso, chi la
    modifica lo apre e lo chiude."""
    service = create_investigation_service(db)
    try:
        service.get_by_id(investigation_id, user.id)
        service._check_permission(user.id, investigation_id, actions=[action])
    except NotFoundError:
        raise HTTPException(status_code=404, detail="Investigation not found")
    except PermissionDeniedError:
        raise HTTPException(status_code=403, detail="Forbidden")


def _read(case, store: Store) -> CaseRead:
    out = CaseRead.model_validate(case)
    out.status = case.status.value
    out.collectable = case.status.value == "open" and case.retain_until >= date.today()
    for key, value in store.stats(case.id).items():
        setattr(out, f"n_{key}", value)
    return out


def authorize_launch(
    store: Store, investigation_id: UUID, module: str, entities: List[dict]
) -> None:
    """Chiamata dalle rotte di lancio: senza caso aperto, niente raccolta."""
    targets = [
        str(e.get("nodeLabel") or e.get("label") or e.get("id") or "?")
        for e in entities
    ]
    try:
        store.authorize_collection(str(investigation_id), module, targets)
    except CaseNotCollectable as e:
        raise HTTPException(status_code=409, detail=str(e))


@router.get("/by-investigation/{investigation_id}", response_model=Optional[CaseRead])
def get_case(
    investigation_id: UUID,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    _require(db, current_user, investigation_id, "read")
    case = store.case_for_investigation(str(investigation_id))
    return _read(case, store) if case else None


@router.post("/by-investigation/{investigation_id}", response_model=CaseRead)
def open_case(
    investigation_id: UUID,
    payload: CaseCreate,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    _require(db, current_user, investigation_id, "update")
    try:
        case = store.open_case(
            payload.title,
            payload.purpose,
            payload.retain_until,
            scope=payload.scope,
            investigation_id=str(investigation_id),
        )
    except OsirisError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return _read(case, store)


def _owned_case(db: Session, store: Store, user: Profile, case_id: str, action: str):
    case = store.get_case(case_id)
    if case is None or not case.investigation_id:
        raise HTTPException(status_code=404, detail="Case not found")
    _require(db, user, UUID(case.investigation_id), action)
    return case


@router.post("/{case_id}/close", response_model=CaseRead)
def close_case(
    case_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    _owned_case(db, store, current_user, case_id, "update")
    store.close_case(case_id)
    return _read(store.get_case(case_id), store)


@router.get("/{case_id}/audit", response_model=List[AuditRead])
def get_audit(
    case_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    _owned_case(db, store, current_user, case_id, "read")
    return store.audit(case_id)


@router.get("/{case_id}/assertions", response_model=List[AssertionRead])
def get_assertions(
    case_id: str,
    entity_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Storico di un'entità: ogni asserzione con la fonte che la sostiene."""
    _owned_case(db, store, current_user, case_id, "read")
    return [_assertion(a) for a in store.history(case_id, entity_id)]


def _assertion(a) -> AssertionRead:
    row = AssertionRead.model_validate(a)
    row.kind = a.kind.value
    if a.source is not None:
        row.source_url = a.source.url
        row.source_publisher = a.source.publisher
    return row


@router.get("/{case_id}/hypotheses", response_model=List[AssertionRead])
def get_hypotheses(
    case_id: str,
    pending_only: bool = False,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Le ipotesi del caso: legami proposti da una ricerca, in attesa di vaglio."""
    _owned_case(db, store, current_user, case_id, "read")
    return [_assertion(a) for a in store.hypotheses(case_id, pending_only)]


@router.post(
    "/{case_id}/hypotheses/{assertion_id}/review", response_model=AssertionRead
)
def review_hypothesis(
    case_id: str,
    assertion_id: str,
    body: ReviewBody,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Chi indaga conferma o scarta un'ipotesi; l'esito va a registro."""
    _owned_case(db, store, current_user, case_id, "update")
    try:
        reviewed = store.review_hypothesis(
            case_id, assertion_id, body.confirmed, body.note
        )
    except CaseNotCollectable as e:
        raise HTTPException(status_code=409, detail=str(e))
    except OsirisError as e:
        raise HTTPException(status_code=422, detail=str(e))
    out = _assertion(reviewed)
    case = store.get_case(case_id)
    out.graph_changes = reflect_review(db, case.investigation_id, reviewed)
    return out


class IngestRead(BaseModel):
    filename: str
    sha256: str
    pages: int
    characters: int
    counts: dict[str, int]
    metadata: dict[str, str] = {}
    in_graph: bool


def get_sketch_graph(sketch_id: str):
    return create_graph_service(sketch_id=sketch_id, enable_batching=False)


@router.post("/{case_id}/documents", response_model=IngestRead)
async def upload_document(
    case_id: str,
    file: UploadFile = File(...),
    sketch_id: Optional[UUID] = Form(None),
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Archivia un documento come fonte del caso e ne registra le menzioni.
    Con `sketch_id`, le entità riconosciute compaiono anche nel grafo."""
    case = _owned_case(db, store, current_user, case_id, "update")
    graph = None
    if sketch_id is not None:
        sketch = db.get(Sketch, sketch_id)
        if sketch is None or str(sketch.investigation_id) != case.investigation_id:
            raise HTTPException(status_code=404, detail="Sketch not found")
        graph = get_sketch_graph(str(sketch_id))
    content = await file.read()
    try:
        result = ingest(
            store,
            case_id,
            file.filename or "documento",
            content,
            graph=graph,
            media_type=file.content_type or "",
        )
    except UnsupportedDocument as e:
        raise HTTPException(status_code=415, detail=str(e))
    except CaseNotCollectable as e:
        raise HTTPException(status_code=409, detail=str(e))
    return IngestRead(
        filename=file.filename or "documento",
        sha256=result.sha256,
        pages=result.pages,
        characters=result.characters,
        counts=result.counts,
        metadata=result.metadata,
        in_graph=graph is not None,
    )


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


@router.get("/{case_id}/report")
def download_report(
    case_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Rapporto del caso in DOCX, con le fonti in nota."""
    _owned_case(db, store, current_user, case_id, "read")
    return Response(
        content=build_report(store, case_id),
        media_type=DOCX,
        headers={"Content-Disposition": 'attachment; filename="rapporto.docx"'},
    )


class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    day: date
    entity_id: str
    schema_name: str = Field(validation_alias="schema")
    what: str
    kind: str
    note: str
    source: str


@router.get("/{case_id}/timeline", response_model=List[EventRead])
def get_timeline(
    case_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Le asserzioni datate del caso, in ordine di tempo."""
    _owned_case(db, store, current_user, case_id, "read")
    return timeline(store, case_id)


class SourceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    url: str
    publisher: str
    license: str
    reliability: str
    retrieved_at: datetime
    sha256: Optional[str]


class RatingBody(BaseModel):
    reliability: Reliability


def _source(source) -> SourceRead:
    out = SourceRead.model_validate(source)
    out.reliability = source.reliability.value
    return out


@router.get("/{case_id}/sources", response_model=List[SourceRead])
def get_sources(
    case_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    _owned_case(db, store, current_user, case_id, "read")
    return [_source(s) for s in store.sources(case_id)]


@router.post("/{case_id}/sources/{source_id}/reliability", response_model=SourceRead)
def rate_source(
    case_id: str,
    source_id: str,
    body: RatingBody,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Chi indaga assegna a una fonte il grado di affidabilità, da A a F."""
    _owned_case(db, store, current_user, case_id, "update")
    try:
        return _source(store.rate_source(case_id, source_id, body.reliability))
    except CaseNotCollectable as e:
        raise HTTPException(status_code=409, detail=str(e))
    except OsirisError as e:
        raise HTTPException(status_code=404, detail=str(e))


class SearchRead(BaseModel):
    assertions: List[AssertionRead]
    passages: List[dict]


@router.get("/{case_id}/search", response_model=SearchRead)
def search_case(
    case_id: str,
    q: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Cerca un testo tra le asserzioni del caso e dentro le copie archiviate."""
    _owned_case(db, store, current_user, case_id, "read")
    return SearchRead(
        assertions=[_assertion(a) for a in store.search(case_id, q)],
        passages=[
            {
                "source_id": h.source_id,
                "source": h.source,
                "page": h.page,
                "snippet": h.snippet,
            }
            for h in search_archive(store, case_id, q)
        ],
    )


class WatchBody(BaseModel):
    sketch_id: UUID
    module: str = Field(min_length=1, max_length=100)
    target: str = Field(min_length=1)


class WatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    sketch_id: str
    module: str
    target: str
    created_at: datetime
    last_run_at: Optional[datetime]
    changed_at: Optional[datetime]
    last_changes: List[dict]
    last_error: str


@router.get("/{case_id}/watches", response_model=List[WatchRead])
def get_watches(
    case_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    _owned_case(db, store, current_user, case_id, "read")
    return store.watches(case_id)


@router.post("/{case_id}/watches", response_model=WatchRead)
def add_watch(
    case_id: str,
    body: WatchBody,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Mette un'entità sotto osservazione: il modulo la ricontrolla ogni giorno."""
    case = _owned_case(db, store, current_user, case_id, "update")
    sketch = db.get(Sketch, body.sketch_id)
    if sketch is None or str(sketch.investigation_id) != case.investigation_id:
        raise HTTPException(status_code=404, detail="Sketch not found")
    try:
        return store.add_watch(
            case_id, str(body.sketch_id), body.module, body.target, str(current_user.id)
        )
    except CaseNotCollectable as e:
        raise HTTPException(status_code=409, detail=str(e))
    except OsirisError as e:
        raise HTTPException(status_code=422, detail=str(e))


@router.delete("/{case_id}/watches/{watch_id}", status_code=204)
def remove_watch(
    case_id: str,
    watch_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    _owned_case(db, store, current_user, case_id, "update")
    try:
        store.remove_watch(case_id, watch_id)
    except OsirisError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/{case_id}/watches/{watch_id}/run", status_code=202)
def run_watch_now(
    case_id: str,
    watch_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Ricontrolla subito, senza attendere il giro giornaliero."""
    _owned_case(db, store, current_user, case_id, "update")
    if watch_id not in {w.id for w in store.watches(case_id)}:
        raise HTTPException(status_code=404, detail="Osservazione non trovata.")
    task = celery.send_task("osiris_run_watch", args=[watch_id])
    return {"id": task.id}


@router.post("/{case_id}/assistant", status_code=202)
def ask_assistant(
    case_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    """Chiede al modello locale lacune, contraddizioni e piste. La risposta
    arriva dopo: si legge con la rotta sottostante."""
    _owned_case(db, store, current_user, case_id, "update")
    task = celery.send_task("osiris_advise", args=[case_id])
    return {"id": task.id}


@router.get("/{case_id}/assistant/{task_id}")
def read_assistant(
    case_id: str,
    task_id: str,
    db: Session = Depends(get_db),
    store: Store = Depends(get_store),
    current_user: Profile = Depends(get_current_user),
):
    _owned_case(db, store, current_user, case_id, "read")
    result = celery.AsyncResult(task_id)
    if not result.ready():
        return {"ready": False}
    if result.failed():
        return {"ready": True, "error": "L'assistente si è interrotto."}
    return {"ready": True, **(result.result or {})}
