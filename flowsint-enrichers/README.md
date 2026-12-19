# flowsint-enrichers

I moduli di raccolta di Osiris (*enricher*) e gli strumenti che usano. Il nome
del pacchetto è quello del progetto d'origine, Flowsint.

- `src/flowsint_enrichers/<tipo>/`: un file per modulo, raggruppati per tipo
  dell'entità di partenza.
- `src/tools/`: gli strumenti, cioè i client dei servizi interrogati.

I moduli aggiunti da Osiris archiviano la risposta grezza della fonte con
`self.evidence(...)` e registrano le corrispondenze per nome come ipotesi.
Elenco completo: `docs/sources/available-enrichers.mdx`.

## Prove

```bash
uv run pytest
```

Le prove non usano la rete, salvo tre ereditate che richiedono rete e Redis.
