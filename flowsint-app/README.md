# flowsint-app

L'interfaccia di Osiris: applicazione web in React e Vite. Il nome del
pacchetto è quello del progetto d'origine, Flowsint.

Librerie principali: TanStack Query, TanStack Router, XYFlow,
react-force-graph.

Le parti proprie di Osiris:

| File | Contenuto |
| --- | --- |
| `src/api/case-service.ts` | chiamate a `/api/cases` |
| `src/components/dashboard/investigation/case-section.tsx` | riquadro del caso e registro |
| `src/components/dashboard/investigation/hypotheses.tsx` | vaglio delle ipotesi |
| `src/components/dashboard/investigation/case-tools.tsx` | fonti, ricerca, osservazioni, assistente |
| `src/components/sketches/details-panel/provenance.tsx` | scheda «Fonti» del nodo |
| `public/logo.svg`, `public/logo-wordmark.svg` | marchio |

## Sviluppo

Di norma l'interfaccia parte con il resto dei servizi (`./osiris.sh`) su
http://localhost:5173. Da sola:

```bash
yarn install
yarn dev
```

## Controlli

```bash
yarn typecheck
npx vitest run
yarn build
```

Il controllo dei tipi riporta errori ereditati da Flowsint; nessuno nei file
elencati sopra.
