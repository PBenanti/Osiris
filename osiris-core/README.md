# osiris-core

Il nucleo di Osiris: casi, fonti, asserzioni, registro e rapporto. Non dipende
dagli altri pacchetti e si può usare da solo, anche su SQLite.

| Modulo | Contenuto |
| --- | --- |
| `models.py` | `Case`, `Source`, `Assertion`, `Watch`, `AuditEntry` |
| `store.py` | `Store`: apertura e chiusura dei casi, archivio per impronta SHA-256, asserzioni, vaglio, osservazioni, ricerca, registro concatenato per hash |
| `report.py` | cronologia e rapporto DOCX con le fonti in nota |

Regole imposte dal codice: un fatto richiede una fonte dello stesso caso;
un'inferenza richiede le asserzioni da cui è dedotta; nulla viene
sovrascritto; a caso chiuso o scaduto non si raccoglie.

    from datetime import date
    from osiris_core import Store, Reliability

    store = Store("sqlite:///osiris.db", "archive")
    case = store.open_case(
        "Alfa", "Verificare la catena di controllo di Alfa S.p.A.", date(2027, 6, 30)
    )
    src = store.add_source(case.id, "https://example.org/lei", b"...", reliability=Reliability.A)
    store.assert_(case.id, "organization:Alfa S.p.A.", "Organization", "lei", "L1", source_id=src.id)

## Prove

    uv run pytest

Descrizione completa: [OSIRIS.md](../OSIRIS.md).
