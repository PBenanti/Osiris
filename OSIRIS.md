# Osiris

Piattaforma personale d'indagine su fonti aperte: organizzazioni, infrastruttura
digitale, documenti e media, persone nel loro ruolo pubblico, reti informative.
È un fork privato di [Flowsint](https://github.com/reconurge/flowsint) (Apache 2.0).

## Avvio su Windows

Servono Docker Desktop (con WSL 2) e Git.

    git clone https://github.com/PBenanti/Osiris.git
    cd Osiris
    .\osiris.ps1

Se PowerShell rifiuta lo script: `powershell -ExecutionPolicy Bypass -File .\osiris.ps1`.
Il primo avvio costruisce le immagini e richiede alcuni minuti; poi l'interfaccia
è su http://localhost:5173. Per fermare: `.\osiris.ps1 stop`.

Lo script genera `.env` con segreti casuali al primo avvio. Il file non va
caricato su GitHub (è già escluso).

## Che cosa cambia rispetto a Flowsint

- **Tolti** gli arricchitori che cercano username e account social, operatori
  telefonici, profili Gravatar, database di violazioni e credenziali, e quelli
  centrati sull'individuo. Restano 33 arricchitori su domini, IP, ASN, siti,
  WHOIS, organizzazioni e wallet.
- **Aggiunto** `osiris-core`, il nucleo descritto sotto.
- La documentazione in `docs/` e il `README.md` sono ancora quelli di Flowsint
  e citano funzioni rimosse.

## Il nucleo (`osiris-core`)

| Oggetto | Regola |
| --- | --- |
| Caso | Si apre solo con una finalità dichiarata e una data di conservazione; chiuso o scaduto, non accetta più raccolta. |
| Fonte | Ogni copia archiviata è indirizzata dal suo SHA-256 e riverificata a ogni lettura. |
| Asserzione | Un fatto richiede una fonte dello stesso caso; un'inferenza richiede le asserzioni da cui è dedotta; un'ipotesi è marcata come tale. |
| Storico | Nessuna sovrascrittura: fonti discordanti restano affiancate, la vista si chiede a una data. |
| Registro | Ogni interrogazione è una voce concatenata per hash alla precedente; una modifica si rileva. |
| Cancellazione | A scadenza il caso perde asserzioni, fonti e copie; il registro resta. |

Esempio:

    from datetime import date
    from osiris_core import Store, Reliability

    store = Store("sqlite:///osiris.db", "archive")
    case = store.open_case(
        "Alfa", "Verificare la catena di controllo di Alfa S.p.A.", date(2027, 6, 30)
    )
    store.log_query(case.id, "gleif", "Alfa S.p.A.")
    src = store.add_source(case.id, "https://example.org/lei", b"...", reliability=Reliability.A)
    store.assert_(case.id, "alfa", "Company", "name", "Alfa S.p.A.", source_id=src.id)

Il nucleo è per ora una libreria con i suoi test: non è ancora collegato
all'API e all'interfaccia.

## Test

    uv sync --all-packages --all-groups
    cd osiris-core && uv run pytest

## Prossimi passi

1. Collegare il nucleo all'API e al database (migrazione, rotte, selettore del caso nell'interfaccia).
2. Sostituire i tipi di entità con lo schema FollowTheMoney e togliere i tipi residui fuori perimetro (Phone, Username, SocialAccount, Credential, Leak, Breach, CreditCard, BankAccount, Gravatar).
3. Modulo 1: OpenCorporates, GLEIF, OpenSanctions, TED, ANAC.
