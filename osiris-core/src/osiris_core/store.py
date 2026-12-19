"""Operazioni sul nucleo: aprire un caso, archiviare una fonte, asserire, leggere."""

from __future__ import annotations

import hashlib
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from .models import (
    Assertion,
    AuditEntry,
    Base,
    Case,
    CaseStatus,
    Kind,
    Reliability,
    Source,
    Watch,
    utcnow,
)

GENESIS = "0" * 64


class OsirisError(Exception):
    pass


class CaseNotCollectable(OsirisError):
    """Il caso è chiuso, scaduto o cancellato: non si raccoglie più."""


class UnsourcedAssertion(OsirisError):
    """Un fatto senza fonte, o un'inferenza senza premesse, non entra nel grafo."""


class Store:
    """Accesso al nucleo.

    Due modi d'uso: autonomo, con un proprio database (``Store(url, archivio)``),
    oppure appoggiato alla sessione di chi chiama (``Store(session=db)``), come
    fa l'API: in quel caso le tabelle le crea la migrazione, non lo Store.
    """

    def __init__(
        self,
        database_url: str | None = None,
        archive_dir: str | Path = "osiris-archive",
        *,
        session: Session | None = None,
    ):
        if (database_url is None) == (session is None):
            raise OsirisError("Indicare un database oppure una sessione, non entrambi.")
        self._external = session
        if session is None:
            self.engine = create_engine(database_url)
            Base.metadata.create_all(self.engine)
            self._factory = sessionmaker(self.engine, expire_on_commit=False)
        else:
            self.engine = session.get_bind()
        self.archive_dir = Path(archive_dir)

    @contextmanager
    def _tx(self) -> Iterator[Session]:
        """Sessione in scrittura: conferma all'uscita, annulla in caso d'errore."""
        if self._external is not None:
            try:
                yield self._external
                self._external.commit()
            except BaseException:
                self._external.rollback()
                raise
        else:
            with self._factory.begin() as s:
                yield s

    @contextmanager
    def _read(self) -> Iterator[Session]:
        if self._external is not None:
            yield self._external
        else:
            with self._factory() as s:
                yield s

    # ---- registro -------------------------------------------------------

    def _log(
        self, s: Session, module: str, action: str, target: str, case_id: str | None
    ) -> None:
        last = s.scalars(
            select(AuditEntry).order_by(AuditEntry.seq.desc()).limit(1)
        ).first()
        prev = last.hash if last else GENESIS
        at = utcnow()
        digest = _entry_hash(prev, at, case_id, module, action, target)
        s.add(
            AuditEntry(
                at=at,
                case_id=case_id,
                module=module,
                action=action,
                target=target,
                prev_hash=prev,
                hash=digest,
            )
        )

    def log_query(self, case_id: str, module: str, target: str) -> None:
        """Da chiamare prima di ogni interrogazione esterna di un modulo."""
        with self._tx() as s:
            self._collectable(s, case_id)
            self._log(s, module, "query", target, case_id)

    def audit(self, case_id: str | None = None) -> list[AuditEntry]:
        with self._read() as s:
            q = select(AuditEntry).order_by(AuditEntry.seq)
            if case_id:
                q = q.where(AuditEntry.case_id == case_id)
            return list(s.scalars(q))

    def verify_audit(self) -> bool:
        """Vero se nessuna voce del registro è stata alterata o rimossa."""
        prev = GENESIS
        for e in self.audit():
            expected = _entry_hash(prev, e.at, e.case_id, e.module, e.action, e.target)
            if e.prev_hash != prev or e.hash != expected:
                return False
            prev = e.hash
        return True

    # ---- casi -----------------------------------------------------------

    def open_case(
        self,
        title: str,
        purpose: str,
        retain_until: date,
        scope: str = "",
        investigation_id: str | None = None,
    ) -> Case:
        if len(purpose.strip()) < 20:
            raise OsirisError(
                "La finalità del caso va dichiarata per esteso (almeno 20 caratteri)."
            )
        if retain_until <= date.today():
            raise OsirisError("La data di conservazione deve essere futura.")
        with self._tx() as s:
            if investigation_id and self._case_of(s, investigation_id):
                raise OsirisError("Questa indagine ha già un caso.")
            case = Case(
                title=title,
                purpose=purpose,
                scope=scope,
                retain_until=retain_until,
                investigation_id=investigation_id,
            )
            s.add(case)
            s.flush()
            self._log(s, "core", "open_case", title, case.id)
            return case

    @staticmethod
    def _case_of(s: Session, investigation_id: str) -> Case | None:
        return s.scalars(
            select(Case).where(Case.investigation_id == str(investigation_id))
        ).first()

    def get_case(self, case_id: str) -> Case | None:
        with self._read() as s:
            return s.get(Case, case_id)

    def case_for_investigation(self, investigation_id: str) -> Case | None:
        with self._read() as s:
            return self._case_of(s, str(investigation_id))

    def authorize_collection(
        self, investigation_id: str, module: str, targets: list[str]
    ) -> Case:
        """Passaggio obbligato prima di una raccolta lanciata da un'indagine.

        Rifiuta se l'indagine non ha un caso aperto e in corso di validità;
        altrimenti scrive a registro una voce per ogni bersaglio.
        """
        with self._tx() as s:
            case = self._case_of(s, str(investigation_id))
            if case is None:
                raise CaseNotCollectable(
                    "Questa indagine non ha ancora un caso: dichiarare finalità "
                    "e scadenza prima di raccogliere."
                )
            self._collectable(s, case.id)
            for target in targets:
                self._log(s, module, "query", target, case.id)
            return case

    def close_case(self, case_id: str) -> None:
        with self._tx() as s:
            case = s.get_one(Case, case_id)
            case.status = CaseStatus.CLOSED
            self._log(s, "core", "close_case", case.title, case_id)

    def purge_case(self, case_id: str) -> int:
        """Cancella asserzioni, fonti e copie archiviate. Resta il registro."""
        with self._tx() as s:
            case = s.get_one(Case, case_id)
            hashes = {src.sha256 for src in case.sources if src.sha256}
            n = len(case.assertions)
            for a in list(case.assertions):
                s.delete(a)
            for w in s.scalars(select(Watch).where(Watch.case_id == case_id)):
                s.delete(w)
            for src in list(case.sources):
                s.delete(src)
            s.flush()
            still_used = set(
                s.scalars(select(Source.sha256).where(Source.sha256.in_(hashes)))
            )
            for h in hashes - still_used:
                self._blob_path(h).unlink(missing_ok=True)
            case.status = CaseStatus.PURGED
            self._log(s, "core", "purge_case", f"{n} assertions", case_id)
            return n

    def expired_cases(self, today: date | None = None) -> list[Case]:
        """Casi oltre la data di conservazione e non ancora cancellati."""
        today = today or date.today()
        with self._read() as s:
            return list(
                s.scalars(
                    select(Case).where(
                        Case.retain_until < today, Case.status != CaseStatus.PURGED
                    )
                )
            )

    def purge_expired(self, today: date | None = None) -> list[str]:
        ids = [case.id for case in self.expired_cases(today)]
        for cid in ids:
            self.purge_case(cid)
        return ids

    def _collectable(self, s: Session, case_id: str) -> Case:
        case = s.get(Case, case_id)
        if case is None:
            raise CaseNotCollectable(f"Caso inesistente: {case_id}")
        if case.status != CaseStatus.OPEN:
            raise CaseNotCollectable(f"Il caso «{case.title}» è {case.status.value}.")
        if case.retain_until < date.today():
            raise CaseNotCollectable(
                f"Il caso «{case.title}» ha superato la data di conservazione."
            )
        return case

    # ---- fonti ----------------------------------------------------------

    def _blob_path(self, sha256: str) -> Path:
        return self.archive_dir / sha256[:2] / sha256

    def add_source(
        self,
        case_id: str,
        url: str,
        content: bytes | None = None,
        *,
        publisher: str = "",
        license: str = "",
        reliability: Reliability = Reliability.F,
        media_type: str = "",
        retrieved_at: datetime | None = None,
    ) -> Source:
        with self._tx() as s:
            self._collectable(s, case_id)
            digest = None
            if content is not None:
                digest = hashlib.sha256(content).hexdigest()
                path = self._blob_path(digest)
                if not path.exists():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(content)
            src = Source(
                case_id=case_id,
                url=url,
                publisher=publisher,
                license=license,
                reliability=reliability,
                media_type=media_type,
                sha256=digest,
                retrieved_at=retrieved_at or utcnow(),
            )
            s.add(src)
            s.flush()
            self._log(s, "core", "add_source", url, case_id)
            return src

    def attach_content(self, source_id: str, content: bytes) -> Source:
        """Archivia la copia di una fonte registrata prima di averne il contenuto."""
        with self._tx() as s:
            src = s.get_one(Source, source_id)
            if src.sha256:
                raise OsirisError("Questa fonte ha già una copia archiviata.")
            self._collectable(s, src.case_id)
            digest = hashlib.sha256(content).hexdigest()
            path = self._blob_path(digest)
            if not path.exists():
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            src.sha256 = digest
            return src

    def read_archived(self, source: Source) -> bytes:
        """Restituisce la copia archiviata, dopo averne verificato l'integrità."""
        if not source.sha256:
            raise OsirisError("Questa fonte non ha una copia archiviata.")
        data = self._blob_path(source.sha256).read_bytes()
        if hashlib.sha256(data).hexdigest() != source.sha256:
            raise OsirisError("La copia archiviata non corrisponde più al suo hash.")
        return data

    # ---- asserzioni -----------------------------------------------------

    def assert_(
        self,
        case_id: str,
        entity_id: str,
        schema: str,
        prop: str,
        value: str,
        *,
        source_id: str | None = None,
        kind: Kind = Kind.FACT,
        derived_from: list[str] | None = None,
        confidence: float = 1.0,
        valid_from: date | None = None,
        valid_to: date | None = None,
        note: str = "",
    ) -> Assertion:
        derived_from = derived_from or []
        if not 0.0 <= confidence <= 1.0:
            raise OsirisError("La confidenza va da 0 a 1.")
        if kind is Kind.FACT and not source_id:
            raise UnsourcedAssertion("Un fatto richiede una fonte.")
        if kind is Kind.INFERENCE and not derived_from:
            raise UnsourcedAssertion(
                "Un'inferenza richiede le asserzioni da cui è dedotta."
            )
        with self._tx() as s:
            self._collectable(s, case_id)
            if source_id:
                src = s.get(Source, source_id)
                if src is None or src.case_id != case_id:
                    raise UnsourcedAssertion("La fonte non appartiene a questo caso.")
            if derived_from:
                found = set(
                    s.scalars(
                        select(Assertion.id).where(
                            Assertion.id.in_(derived_from),
                            Assertion.case_id == case_id,
                        )
                    )
                )
                missing = set(derived_from) - found
                if missing:
                    raise UnsourcedAssertion(
                        f"Premesse non trovate nel caso: {sorted(missing)}"
                    )
            a = Assertion(
                case_id=case_id,
                entity_id=entity_id,
                schema=schema,
                prop=prop,
                value=value,
                kind=kind,
                source_id=source_id,
                derived_from=derived_from,
                confidence=confidence,
                valid_from=valid_from,
                valid_to=valid_to,
                note=note,
            )
            s.add(a)
            s.flush()
            return a

    def hypotheses(self, case_id: str, pending_only: bool = False) -> list[Assertion]:
        with self._read() as s:
            q = select(Assertion).where(
                Assertion.case_id == case_id, Assertion.kind == Kind.HYPOTHESIS
            )
            if pending_only:
                q = q.where(Assertion.review.is_(None))
            return list(s.scalars(q.order_by(Assertion.collected_at, Assertion.id)))

    def review_hypothesis(
        self,
        case_id: str,
        assertion_id: str,
        confirmed: bool,
        note: str = "",
        confidence: float = 0.9,
    ) -> Assertion:
        """Chi indaga conferma o scarta un'ipotesi.

        L'ipotesi resta nello storico con il suo esito. Se confermata, ne nasce
        un'inferenza che la cita come premessa: è un giudizio di chi indaga,
        non un dato letto in una fonte, e come tale compare nel rapporto.
        """
        if not 0.0 <= confidence <= 1.0:
            raise OsirisError("La confidenza va da 0 a 1.")
        with self._tx() as s:
            self._collectable(s, case_id)
            hyp = s.get(Assertion, assertion_id)
            if hyp is None or hyp.case_id != case_id or hyp.kind is not Kind.HYPOTHESIS:
                raise OsirisError("Ipotesi non trovata in questo caso.")
            if hyp.review is not None:
                raise OsirisError("Questa ipotesi è già stata vagliata.")
            hyp.review = "confirmed" if confirmed else "rejected"
            hyp.review_note = note.strip()
            hyp.reviewed_at = utcnow()
            if confirmed:
                prop = "rel:SAME_AS" if hyp.prop == "rel:POSSIBLY_SAME_AS" else hyp.prop
                s.add(
                    Assertion(
                        case_id=case_id,
                        entity_id=hyp.entity_id,
                        schema=hyp.schema,
                        prop=prop,
                        value=hyp.value,
                        kind=Kind.INFERENCE,
                        derived_from=[hyp.id],
                        confidence=confidence,
                        note=(
                            "confermata da chi indaga"
                            + (f": {note.strip()}" if note.strip() else "")
                        ),
                    )
                )
            self._log(
                s,
                "core",
                "confirm_hypothesis" if confirmed else "reject_hypothesis",
                f"{hyp.entity_id} {hyp.prop} {hyp.value}",
                case_id,
            )
            s.flush()
            return hyp

    # ---- monitoraggio ---------------------------------------------------

    def add_watch(
        self, case_id: str, sketch_id: str, module: str, target: str, owner_id: str = ""
    ) -> Watch:
        """Mette un'entità sotto osservazione: il modulo la ricontrollerà a
        cadenza fissa finché il caso resta aperto."""
        target, module = target.strip(), module.strip()
        if not target or not module:
            raise OsirisError("Servono il modulo e l'entità da osservare.")
        with self._tx() as s:
            self._collectable(s, case_id)
            duplicate = s.scalars(
                select(Watch).where(
                    Watch.case_id == case_id,
                    Watch.module == module,
                    Watch.target == target,
                )
            ).first()
            if duplicate is not None:
                raise OsirisError("Questa osservazione esiste già.")
            watch = Watch(
                case_id=case_id,
                sketch_id=str(sketch_id),
                owner_id=str(owner_id),
                module=module,
                target=target,
            )
            s.add(watch)
            self._log(s, "core", "add_watch", f"{module} su {target}", case_id)
            s.flush()
            return watch

    def watches(self, case_id: str | None = None) -> list[Watch]:
        with self._read() as s:
            q = select(Watch).order_by(Watch.created_at, Watch.id)
            if case_id:
                q = q.where(Watch.case_id == case_id)
            return list(s.scalars(q))

    def remove_watch(self, case_id: str, watch_id: str) -> None:
        with self._tx() as s:
            watch = s.get(Watch, watch_id)
            if watch is None or watch.case_id != case_id:
                raise OsirisError("Osservazione non trovata in questo caso.")
            self._log(
                s, "core", "remove_watch", f"{watch.module} su {watch.target}", case_id
            )
            s.delete(watch)

    def triples(self, case_id: str) -> set[tuple[str, str, str]]:
        """Ciò che il caso afferma, senza riguardo a fonte e data: serve a
        riconoscere che cosa una nuova raccolta ha aggiunto."""
        with self._read() as s:
            rows = s.execute(
                select(Assertion.entity_id, Assertion.prop, Assertion.value).where(
                    Assertion.case_id == case_id
                )
            )
            return {tuple(row) for row in rows}

    def record_watch_run(
        self,
        watch_id: str,
        before: set[tuple[str, str, str]],
        error: str = "",
        keep: int = 50,
    ) -> list[dict]:
        """Chiude un ricontrollo: confronta il caso con com'era prima e annota
        le novità. Il primo passaggio fa da riferimento e non ne segnala."""
        with self._tx() as s:
            watch = s.get_one(Watch, watch_id)
            first_run = watch.last_run_at is None
            watch.last_run_at = utcnow()
            watch.last_error = error[:500]
            if error or first_run:
                return []
            rows = s.execute(
                select(Assertion.entity_id, Assertion.prop, Assertion.value).where(
                    Assertion.case_id == watch.case_id
                )
            )
            fresh = sorted({tuple(row) for row in rows} - before)
            if fresh:
                watch.last_changes = [
                    {"entity": e, "prop": p, "value": v} for e, p, v in fresh[:keep]
                ]
                watch.changed_at = watch.last_run_at
                self._log(
                    s,
                    "core",
                    "watch_change",
                    f"{watch.module} su {watch.target}: {len(fresh)} novità",
                    watch.case_id,
                )
            return watch.last_changes if fresh else []

    def rate_source(
        self, case_id: str, source_id: str, reliability: Reliability
    ) -> Source:
        """Chi indaga assegna a una fonte il suo grado di affidabilità (A–F).
        La valutazione va a registro, con il grado precedente e quello nuovo."""
        with self._tx() as s:
            self._collectable(s, case_id)
            src = s.get(Source, source_id)
            if src is None or src.case_id != case_id:
                raise OsirisError("Fonte non trovata in questo caso.")
            before = src.reliability
            src.reliability = reliability
            self._log(
                s,
                "core",
                "rate_source",
                f"{src.publisher or src.url}: {before.value} → {reliability.value}",
                case_id,
            )
            s.flush()
            return src

    def search(self, case_id: str, text: str, limit: int = 100) -> list[Assertion]:
        """Asserzioni del caso che contengono `text` nell'entità, nel valore o
        nella nota, senza distinguere maiuscole e minuscole."""
        needle = text.strip().lower()
        if len(needle) < 2:
            return []
        like = "%" + needle.replace("%", "").replace("_", " ") + "%"
        with self._read() as s:
            return list(
                s.scalars(
                    select(Assertion)
                    .where(
                        Assertion.case_id == case_id,
                        func.lower(Assertion.entity_id).like(like)
                        | func.lower(Assertion.value).like(like)
                        | func.lower(Assertion.note).like(like),
                    )
                    .order_by(Assertion.entity_id, Assertion.collected_at)
                    .limit(limit)
                )
            )

    def sources(self, case_id: str) -> list[Source]:
        with self._read() as s:
            return list(
                s.scalars(
                    select(Source)
                    .where(Source.case_id == case_id)
                    .order_by(Source.retrieved_at, Source.id)
                )
            )

    def assertions(self, case_id: str) -> list[Assertion]:
        with self._read() as s:
            return list(
                s.scalars(
                    select(Assertion)
                    .where(Assertion.case_id == case_id)
                    .order_by(Assertion.entity_id, Assertion.collected_at)
                )
            )

    def stats(self, case_id: str) -> dict[str, int]:
        with self._read() as s:
            count = lambda col: s.scalar(  # noqa: E731
                select(func.count(col)).where(col.table.c.case_id == case_id)
            )
            return {
                "assertions": count(Assertion.id),
                "entities": s.scalar(
                    select(func.count(func.distinct(Assertion.entity_id))).where(
                        Assertion.case_id == case_id
                    )
                ),
                "sources": count(Source.id),
                "pending": s.scalar(
                    select(func.count(Assertion.id)).where(
                        Assertion.case_id == case_id,
                        Assertion.kind == Kind.HYPOTHESIS,
                        Assertion.review.is_(None),
                    )
                ),
            }

    def history(self, case_id: str, entity_id: str) -> list[Assertion]:
        """Tutte le asserzioni su un'entità, in ordine di validità e raccolta."""
        with self._read() as s:
            rows = s.scalars(
                select(Assertion).where(
                    Assertion.case_id == case_id, Assertion.entity_id == entity_id
                )
            )
            return sorted(
                rows, key=lambda a: (a.valid_from or date.min, a.collected_at)
            )

    def view(
        self, case_id: str, entity_id: str, on: date | None = None
    ) -> dict[str, list[Assertion]]:
        """Stato di un'entità a una data: per proprietà, le asserzioni valide.

        Fonti discordanti restano affiancate; la più attendibile viene per prima.
        """
        on = on or date.today()
        out: dict[str, list[Assertion]] = defaultdict(list)
        for a in self.history(case_id, entity_id):
            if a.valid_from and a.valid_from > on:
                continue
            if a.valid_to and a.valid_to < on:
                continue
            out[a.prop].append(a)
        for prop in out:
            out[prop].sort(key=lambda a: (a.kind is not Kind.FACT, -a.confidence))
        return dict(out)

    def conflicts(self, case_id: str, entity_id: str, on: date | None = None):
        """Proprietà per cui, alla data, i fatti dichiarano valori diversi."""
        return {
            prop: rows
            for prop, rows in self.view(case_id, entity_id, on).items()
            if len({r.value for r in rows if r.kind is Kind.FACT}) > 1
        }


def _entry_hash(
    prev: str,
    at: datetime,
    case_id: str | None,
    module: str,
    action: str,
    target: str,
) -> str:
    if at.tzinfo is not None:
        at = at.astimezone(timezone.utc).replace(tzinfo=None)
    stamp = at.isoformat(timespec="microseconds")
    payload = "\x1f".join([prev, stamp, case_id or "", module, action, target])
    return hashlib.sha256(payload.encode()).hexdigest()
