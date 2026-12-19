# Contribuire

Osiris è un repository privato a uso personale. Queste note servono a chi vi
mette mano, persona o assistente, perché le modifiche restino coerenti.

## Regole di progetto

1. **Perimetro.** Nessun modulo che cerchi recapiti, account, indirizzi,
   credenziali o dati da violazioni. Una persona entra solo come
   `Officeholder`, legata a un ente da un ruolo. Vedere [ETHICS.md](ETHICS.md).
   Un modulo che resta attivo fuori dal perimetro lo dichiara con l'attributo
   `OUT_OF_SCOPE` e con `[FUORI PERIMETRO]` in testa alla descrizione.
2. **Provenienza.** Un modulo nuovo archivia la risposta grezza con
   `self.evidence(...)` e dichiara un grado di affidabilità.
3. **Nomi.** Una corrispondenza per nome si registra con `hypothesis=True`.
   Per attribuire dati ulteriori serve un identificativo.
4. **Chiavi.** Si leggono dal Vault. Non compaiono mai negli indirizzi o nei
   contenuti archiviati, né nel repository.
5. **Fonti.** Solo interfacce ufficiali. Un blocco all'accesso automatico non
   si aggira.
6. **Onestà sulle verifiche.** Ciò che è provato solo con risposte simulate va
   detto, nel messaggio di commit e in
   [OSIRIS.md](OSIRIS.md#stato-delle-verifiche).

Come si scrive un modulo: [OSIRIS.md](OSIRIS.md#scrivere-un-modulo-con-provenienza)
e `docs/developers/`.

## Prima di ogni commit

Python, dalla radice:

    uv run ruff check --fix .
    uv run ruff format .
    for d in osiris-core flowsint-types flowsint-core flowsint-api flowsint-enrichers; do
      (cd $d && uv run pytest -q)
    done

Le prove chiedono alcune variabili d'ambiente fittizie (`AUTH_SECRET`,
`MASTER_VAULT_KEY_V1`, `DATABASE_URL`, `REDIS_URL`, `NEO4J_*`). Tre prove
ereditate di `flowsint-enrichers` richiedono rete e Redis.

Interfaccia, da `flowsint-app/`:

    yarn typecheck      # 86 errori ereditati: nessuno nuovo nei file toccati
    npx vitest run
    yarn build

`make lint` e `make typecheck`, ereditati da Flowsint, restano utilizzabili.

## Database

Ogni modifica ai modelli richiede una migrazione Alembic in
`flowsint-api/alembic/versions/`, in coda all'ultima. Le tabelle di Osiris
hanno il prefisso `osiris_` o `anac_`.

## Documentazione

Una funzione nuova si documenta in tre posti: [manuale](docs/MANUALE.md) (come
si usa), [OSIRIS.md](OSIRIS.md) (come è fatta, rotte, limiti),
[CHANGELOG.md](CHANGELOG.md).

## Stile dei commit

Un cambiamento logico per commit. Il messaggio dice che cosa cambia e perché.

## Aggiornamenti da Flowsint

I nomi dei pacchetti `flowsint-*` restano quelli d'origine per poter integrare
gli aggiornamenti a monte. Dopo un'integrazione: verificare che i moduli
rimossi non siano rientrati e che ogni lancio passi ancora dal controllo del
caso.
