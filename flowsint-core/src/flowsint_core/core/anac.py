"""Osiris: appalti italiani dagli archivi aperti di ANAC.

ANAC non offre un'interrogazione per impresa: pubblica archivi mensili della
Banca dati nazionale dei contratti pubblici. Questo modulo ne carica due nel
database locale e li interroga lì:

- `aggiudicatari`: chi si è aggiudicato quale lotto (CIG);
- `aggiudicazioni`: data, importo ed esito dell'aggiudicazione di ogni CIG.

Uso, da dentro il servizio `api`:

    python -m flowsint_core.core.anac import /data/anac/aggiudicatari_csv.zip
    python -m flowsint_core.core.anac import /data/anac/aggiudicazioni_csv.zip
    python -m flowsint_core.core.anac status

Il tracciato viene letto dall'intestazione del file, non presupposto: servono
solo le colonne indispensabili, le altre sono conservate così come sono.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    delete,
    func,
    insert,
    select,
)
from sqlalchemy.orm import Session

DATASET_URL = "https://dati.anticorruzione.it/opendata/dataset"
PUBLISHER = "ANAC (Banca dati nazionale dei contratti pubblici)"
LICENSE = "CC BY-SA 4.0"
BATCH = 5000

metadata = MetaData()

awardees = Table(
    "anac_aggiudicatari",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("cig", String(20), nullable=False, index=True),
    Column("codice_fiscale", String(32), nullable=True, index=True),
    Column("denominazione", Text, nullable=True),
    Column("denominazione_norm", Text, nullable=True, index=True),
    Column("ruolo", String(120), nullable=True),
    Column("id_aggiudicazione", String(40), nullable=True),
    Column("extra", JSON, nullable=False),
)
awards = Table(
    "anac_aggiudicazioni",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("cig", String(20), nullable=False, index=True),
    Column("id_aggiudicazione", String(40), nullable=True),
    Column("data_aggiudicazione", String(10), nullable=True),
    Column("importo", String(40), nullable=True),
    Column("esito", String(200), nullable=True),
    Column("extra", JSON, nullable=False),
)
imports = Table(
    "anac_import",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("kind", String(20), nullable=False),
    Column("filename", Text, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("rows", Integer, nullable=False),
    Column("delta", Integer, nullable=False),
    Column("imported_at", DateTime(timezone=True), nullable=False),
)
Index("ix_anac_aggiudicazioni_pair", awards.c.cig, awards.c.id_aggiudicazione)

KINDS = {
    "aggiudicatari": (awardees, {"cig", "denominazione"}),
    "aggiudicazioni": (awards, {"cig", "importo_aggiudicazione"}),
}


class AnacError(ValueError):
    pass


_INITIALS = re.compile(r"\b(?:[a-z]\.\s?){2,}")
LEGAL_FORMS = {
    "spa", "srl", "srls", "sas", "snc", "scarl", "scpa", "sapa", "scrl", "sc",
    "ss", "gmbh", "ag", "sa", "sarl", "ltd", "limited", "llc", "inc", "plc",
    "bv", "nv", "se",
}  # fmt: skip


def normalize(name: str) -> str:
    """Nome in minuscolo, senza punteggiatura, con le sigle puntate ricomposte:
    «S.p.A.», «S.P.A.» e «SpA» diventano tutte «spa»."""
    lowered = name.casefold()
    lowered = _INITIALS.sub(lambda m: re.sub(r"[.\s]", "", m.group(0)) + " ", lowered)
    return " ".join(re.sub(r"[^\w]+", " ", lowered).split())


def core_name(normalized: str) -> str:
    """Il nome senza la forma giuridica finale, per cercare anche le varianti."""
    words = normalized.split()
    while len(words) > 1 and words[-1] in LEGAL_FORMS:
        words.pop()
    return " ".join(words)


def _open_csv(path: Path) -> tuple[io.TextIOBase, Any]:
    if path.suffix.lower() == ".zip":
        archive = zipfile.ZipFile(path)
        members = [n for n in archive.namelist() if n.lower().endswith(".csv")]
        if not members:
            raise AnacError(f"Nessun CSV dentro {path.name}.")
        raw = archive.open(members[0])
    else:
        archive, raw = None, path.open("rb")
    return io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline=""), (
        archive
    )


def read_rows(path: Path) -> Iterator[dict[str, str]]:
    """Righe del CSV come dizionari, con i nomi di colonna in minuscolo. Il
    separatore (`;` o `,`) è dedotto dall'intestazione."""
    text, archive = _open_csv(path)
    try:
        header = text.readline()
        if not header.strip():
            raise AnacError(f"{path.name} è vuoto.")
        delimiter = ";" if header.count(";") >= header.count(",") else ","
        names = [
            h.strip().strip('"').lower()
            for h in next(csv.reader([header], delimiter=delimiter))
        ]
        for values in csv.reader(text, delimiter=delimiter):
            if not values:
                continue
            yield {
                name: (value or "").strip()
                for name, value in zip(names, values)
                if name
            }
    finally:
        text.close()
        if archive is not None:
            archive.close()


def detect_kind(columns: set[str]) -> str:
    for kind, (_, required) in KINDS.items():
        if required <= columns:
            return kind
    raise AnacError(
        "Tracciato non riconosciuto. Colonne trovate: "
        + ", ".join(sorted(columns))
        + ". Attese: cig e denominazione (aggiudicatari) oppure cig e "
        "importo_aggiudicazione (aggiudicazioni)."
    )


def _first(row: dict[str, str], *names: str) -> Optional[str]:
    for name in names:
        if row.get(name):
            return row[name]
    return None


def _record(kind: str, row: dict[str, str]) -> Optional[dict[str, Any]]:
    cig = row.get("cig")
    if not cig:
        return None
    if kind == "aggiudicatari":
        name = row.get("denominazione") or None
        known = {"cig", "codice_fiscale", "denominazione", "ruolo", "id_aggiudicazione"}
        return {
            "cig": cig[:20],
            "codice_fiscale": (row.get("codice_fiscale") or None),
            "denominazione": name,
            "denominazione_norm": normalize(name) if name else None,
            "ruolo": (row.get("ruolo") or None),
            "id_aggiudicazione": (row.get("id_aggiudicazione") or None),
            "extra": {k: v for k, v in row.items() if k not in known and v},
        }
    day = _first(row, "data_aggiudicazione_definitiva", "data_aggiudicazione")
    known = {
        "cig",
        "id_aggiudicazione",
        "data_aggiudicazione_definitiva",
        "data_aggiudicazione",
        "importo_aggiudicazione",
        "esito",
    }
    return {
        "cig": cig[:20],
        "id_aggiudicazione": (row.get("id_aggiudicazione") or None),
        "data_aggiudicazione": day[:10] if day else None,
        "importo": (row.get("importo_aggiudicazione") or None),
        "esito": (row.get("esito") or None),
        "extra": {k: v for k, v in row.items() if k not in known and v},
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def import_file(session: Session, path: str | Path, progress=None) -> dict[str, Any]:
    """Carica un archivio ANAC. Un file completo sostituisce i dati del suo
    tipo; un file di aggiornamento (nome che inizia con la data, come
    `20260901-aggiudicatari_csv.zip`) sostituisce solo i CIG che contiene."""
    path = Path(path)
    if not path.exists():
        raise AnacError(f"File non trovato: {path}")
    rows = read_rows(path)
    first = next(rows, None)
    if first is None:
        raise AnacError(f"{path.name} non contiene righe.")
    kind = detect_kind(set(first))
    table = KINDS[kind][0]
    delta = bool(re.match(r"^\d{8}-", path.name))
    if not delta:
        session.execute(delete(table))
    total = 0
    batch: list[dict[str, Any]] = []

    def flush() -> None:
        nonlocal total
        if not batch:
            return
        if delta:
            session.execute(
                delete(table).where(table.c.cig.in_({r["cig"] for r in batch}))
            )
        session.execute(insert(table), batch)
        total += len(batch)
        batch.clear()
        if progress:
            progress(total)

    def all_rows() -> Iterator[dict[str, str]]:
        yield first
        yield from rows

    for row in all_rows():
        record = _record(kind, row)
        if record is None:
            continue
        batch.append(record)
        if len(batch) >= BATCH:
            flush()
    flush()
    summary = {
        "kind": kind,
        "filename": path.name,
        "sha256": _sha256(path),
        "rows": total,
        "delta": int(delta),
        "imported_at": datetime.now(timezone.utc),
    }
    session.execute(insert(imports), [summary])
    session.commit()
    return summary


def status(session: Session) -> dict[str, Any]:
    """Che cosa è stato caricato, e quando."""
    out: dict[str, Any] = {}
    for kind, (table, _) in KINDS.items():
        last = session.execute(
            select(imports)
            .where(imports.c.kind == kind)
            .order_by(imports.c.id.desc())
            .limit(1)
        ).first()
        out[kind] = {
            "rows": session.scalar(select(func.count()).select_from(table)),
            "last_file": last.filename if last else None,
            "last_sha256": last.sha256 if last else None,
            "last_import": last.imported_at.isoformat() if last else None,
        }
    return out


def find_awards(
    session: Session,
    name: str,
    tax_code: Optional[str] = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Aggiudicazioni di un'impresa: per codice fiscale se noto, altrimenti per
    nome che comincia come quello cercato. Ogni riga dice se il nome coincide
    (`exact`) o solo somiglia."""
    wanted = normalize(name)
    if tax_code:
        condition = awardees.c.codice_fiscale == tax_code.strip()
    elif wanted:
        condition = awardees.c.denominazione_norm.like(
            core_name(wanted).replace("%", "").replace("_", " ") + "%"
        )
    else:
        return []
    found = session.execute(
        select(awardees).where(condition).order_by(awardees.c.cig).limit(limit)
    ).all()
    if not found:
        return []
    details: dict[tuple[str, Optional[str]], Any] = {}
    by_cig: dict[str, Any] = {}
    cigs = sorted({r.cig for r in found})
    for start in range(0, len(cigs), 500):
        chunk = cigs[start : start + 500]
        for a in session.execute(select(awards).where(awards.c.cig.in_(chunk))):
            details[(a.cig, a.id_aggiudicazione)] = a
            by_cig.setdefault(a.cig, a)
    out = []
    for r in found:
        award = details.get((r.cig, r.id_aggiudicazione)) or by_cig.get(r.cig)
        out.append(
            {
                "cig": r.cig,
                "denominazione": r.denominazione,
                "codice_fiscale": r.codice_fiscale,
                "ruolo": r.ruolo,
                "data_aggiudicazione": award.data_aggiudicazione if award else None,
                "importo": award.importo if award else None,
                "esito": award.esito if award else None,
                "exact": bool(tax_code) or r.denominazione_norm == wanted,
            }
        )
    return out


def main(argv: list[str]) -> int:
    from .postgre_db import SessionLocal

    if len(argv) < 1 or argv[0] not in ("import", "status"):
        print(__doc__)
        return 2
    session = SessionLocal()
    try:
        if argv[0] == "status":
            print(json.dumps(status(session), indent=2, ensure_ascii=False))
            return 0
        if len(argv) < 2:
            print("Indicare il file da caricare.")
            return 2
        summary = import_file(
            session,
            argv[1],
            progress=lambda n: (
                print(f"  {n} righe…", flush=True) if n % 100000 == 0 else None
            ),
        )
        kind = "aggiornamento" if summary["delta"] else "archivio completo"
        print(
            f"Caricato {summary['filename']} ({summary['kind']}, {kind}): "
            f"{summary['rows']} righe."
        )
        return 0
    except AnacError as e:
        print(f"Errore: {e}")
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
