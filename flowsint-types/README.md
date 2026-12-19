# flowsint-types

I tipi di entità usati dai moduli e dal nucleo di Osiris. Il nome del
pacchetto è quello del progetto d'origine, Flowsint.

Tipi aggiunti da Osiris: `Tender` (avviso o aggiudicazione di gara),
`Officeholder` (titolare di carica: nome, scheda, fonte) e `PublicOffice`
(carica pubblica). `Organization` ha in più i campi di registro, LEI e liste.

Restano nello schema alcuni tipi ereditati che nessun modulo di Osiris produce
(`Individual`, `Phone`, `Username`, `SocialAccount` e altri): vedere i limiti
aperti in `OSIRIS.md`.

## Prove

```bash
uv run pytest
```
