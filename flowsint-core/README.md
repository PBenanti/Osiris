# flowsint-core

I componenti centrali di Osiris. Il nome del pacchetto è quello del progetto
d'origine, Flowsint.

Ereditati: attività Celery, autenticazione, connettori Neo4j e PostgreSQL,
classe base e orchestratore dei moduli, Vault cifrato.

Aggiunti da Osiris, in `src/flowsint_core/core/`:

| Modulo | Contenuto |
| --- | --- |
| `provenance.py` | registrazione di nodi e relazioni come asserzioni con fonte; cancellazione a scadenza; riflesso del vaglio sul grafo |
| `documents.py` | ingestione di documenti, metadati, ricerca nelle copie archiviate |
| `anac.py` | importazione e interrogazione degli archivi ANAC |
| `monitor.py` | osservazioni |
| `assistant.py` | assistente d'indagine su modello locale |

e in `src/flowsint_core/tasks/osiris.py` i lavori del worker.

## Prove

```bash
uv run pytest
```
