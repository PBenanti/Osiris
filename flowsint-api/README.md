# flowsint-api

L'API di Osiris (FastAPI) e le migrazioni del database (Alembic). Il nome del
pacchetto è quello del progetto d'origine, Flowsint.

Le rotte proprie di Osiris sono in `app/api/routes/cases.py`, sotto
`/api/cases`: casi, registro, asserzioni, ipotesi, documenti, fonti, ricerca,
cronologia, osservazioni, assistente, rapporto. Le rotte di lancio di moduli e
flussi rifiutano la richiesta (HTTP 409) se l'indagine non ha un caso aperto.

## Avvio

Di norma l'API parte con il resto dei servizi (`./osiris.sh`). Da sola:

```bash
uv sync
uv run uvicorn app.main:app --host 0.0.0.0 --port 5001 --reload
```

## Migrazioni

```bash
uv run alembic upgrade head
```

Le migrazioni di Osiris sono quelle con prefisso `0519`.

## Prove

```bash
uv run pytest
```
