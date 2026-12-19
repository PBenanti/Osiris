"""Tabelle del nucleo di Osiris.

Quattro oggetti: il caso (perché si raccoglie), la fonte (da dove viene un dato,
con copia archiviata), l'asserzione (che cosa si afferma di un'entità, e con
quale forza) e la voce di registro (che cosa è stato interrogato, e quando).
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import JSON, Date, DateTime, Enum, Float, ForeignKey, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return uuid.uuid4().hex


class Base(DeclarativeBase):
    pass


class CaseStatus(str, enum.Enum):
    OPEN = "open"
    CLOSED = "closed"
    PURGED = "purged"


class Kind(str, enum.Enum):
    """Statuto epistemico di un'asserzione."""

    FACT = "fact"  # letto in una fonte
    INFERENCE = "inference"  # dedotto da altre asserzioni
    HYPOTHESIS = "hypothesis"  # pista da verificare


class Reliability(str, enum.Enum):
    """Affidabilità della fonte (scala Admiralty, A = pienamente affidabile)."""

    A = "A"
    B = "B"
    C = "C"
    D = "D"
    E = "E"
    F = "F"  # non valutabile


class Case(Base):
    __tablename__ = "osiris_case"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(200))
    purpose: Mapped[str] = mapped_column(Text)
    scope: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[CaseStatus] = mapped_column(
        Enum(CaseStatus, name="osiris_case_status"), default=CaseStatus.OPEN
    )
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    retain_until: Mapped[date] = mapped_column(Date)
    # Indagine dell'interfaccia a cui il caso è legato (al più un caso ciascuna).
    investigation_id: Mapped[str | None] = mapped_column(
        String(36), nullable=True, unique=True, index=True
    )

    assertions: Mapped[list[Assertion]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )
    sources: Mapped[list[Source]] = relationship(
        back_populates="case", cascade="all, delete-orphan"
    )


class Source(Base):
    __tablename__ = "osiris_source"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("osiris_case.id"))
    url: Mapped[str] = mapped_column(Text)
    publisher: Mapped[str] = mapped_column(String(200), default="")
    license: Mapped[str] = mapped_column(String(200), default="")
    reliability: Mapped[Reliability] = mapped_column(
        Enum(Reliability, name="osiris_reliability"), default=Reliability.F
    )
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    media_type: Mapped[str] = mapped_column(String(100), default="")

    case: Mapped[Case] = relationship(back_populates="sources")


class Assertion(Base):
    __tablename__ = "osiris_assertion"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("osiris_case.id"), index=True)
    entity_id: Mapped[str] = mapped_column(String(200), index=True)
    schema: Mapped[str] = mapped_column(String(100))
    prop: Mapped[str] = mapped_column(String(100))
    value: Mapped[str] = mapped_column(Text)
    kind: Mapped[Kind] = mapped_column(
        Enum(Kind, name="osiris_kind"), default=Kind.FACT
    )
    source_id: Mapped[str | None] = mapped_column(
        ForeignKey("osiris_source.id"), nullable=True
    )
    derived_from: Mapped[list[str]] = mapped_column(JSON, default=list)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    valid_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    valid_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    note: Mapped[str] = mapped_column(Text, default="")
    # Vaglio di un'ipotesi da parte di chi indaga: "confirmed" o "rejected".
    review: Mapped[str | None] = mapped_column(String(16), nullable=True)
    review_note: Mapped[str] = mapped_column(Text, default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    case: Mapped[Case] = relationship(back_populates="assertions")
    source: Mapped[Source | None] = relationship()


class Watch(Base):
    """Un'entità da ricontrollare periodicamente con un dato modulo."""

    __tablename__ = "osiris_watch"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    case_id: Mapped[str] = mapped_column(ForeignKey("osiris_case.id"), index=True)
    sketch_id: Mapped[str] = mapped_column(String(36))
    owner_id: Mapped[str] = mapped_column(String(36), default="")
    module: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    changed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_changes: Mapped[list[dict]] = mapped_column(JSON, default=list)
    last_error: Mapped[str] = mapped_column(Text, default="")


class AuditEntry(Base):
    """Registro a catena: ogni voce contiene l'hash della precedente."""

    __tablename__ = "osiris_audit"

    seq: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    case_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    module: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(100))
    target: Mapped[str] = mapped_column(Text, default="")
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))
