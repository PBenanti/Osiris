<p align="center">
  <img src="flowsint-app/public/logo-wordmark.svg" alt="Osiris" width="320" />
</p>

# Osiris

Osiris è una piattaforma personale d'indagine su fonti aperte. Lavora su
organizzazioni, infrastruttura digitale, documenti e persone nel loro ruolo
pubblico, e tiene per ogni dato la fonte da cui proviene.

È un fork privato di [Flowsint](https://github.com/reconurge/flowsint)
(Apache 2.0), da cui eredita il grafo, l'interfaccia e i moduli
sull'infrastruttura di rete.

## Che cosa lo distingue

- **Si raccoglie solo dentro un caso.** Un caso ha una finalità dichiarata e
  una data di conservazione. Senza un caso aperto nessun modulo parte; alla
  scadenza dati, fonti e copie vengono cancellati.
- **Ogni dato ha una fonte.** La risposta di ogni servizio interrogato è
  archiviata con la sua impronta SHA-256 e con un grado di affidabilità. Un
  fatto senza fonte non si può registrare.
- **Fatti, inferenze e ipotesi restano distinti.** Una somiglianza di nome
  produce un'ipotesi, che chi indaga conferma o scarta. Nulla viene fuso in
  automatico.
- **Tutto va a registro.** Ogni interrogazione è una voce concatenata per hash
  alla precedente: una modifica successiva si rileva.
- **Le persone entrano solo per la carica che ricoprono.** Di un
  amministratore o di un eletto si registrano nome, ruolo e periodo. Non ci
  sono moduli che cercano account, recapiti, indirizzi o credenziali.

## Che cosa fa

| Ambito | Fonti |
| --- | --- |
| Organizzazioni | GLEIF (LEI e controllanti), Companies House, OpenCorporates, OpenSanctions, Wikidata |
| Appalti | TED (Unione europea), ANAC (Italia, da archivi caricati in locale) |
| Infrastruttura | RDAP, Certificate Transparency (crt.sh), Wayback Machine, DNS, WHOIS, ASN |
| Cariche | Wikidata, Companies House, OpenCorporates |
| Stampa | GDELT |
| Documenti | PDF, DOCX, TXT, MD, HTML; metadati di XLSX, PPTX e immagini |

Sul caso, inoltre: cronologia, ricerca nelle asserzioni e nelle copie
archiviate, vaglio delle ipotesi, osservazione periodica di domini e nomi,
assistente d'indagine su modello locale, rapporto DOCX con le fonti in nota.

## Avvio

Servono Docker (su Windows: Docker Desktop con WSL 2) e Git.

Windows, da PowerShell:

    git clone https://github.com/PBenanti/Osiris.git
    cd Osiris
    .\osiris.ps1

Linux e macOS:

    git clone https://github.com/PBenanti/Osiris.git
    cd Osiris
    ./osiris.sh

Il primo avvio costruisce le immagini e richiede alcuni minuti. Poi
l'interfaccia è su http://localhost:5173. Per fermare: `.\osiris.ps1 stop`
oppure `./osiris.sh stop`.

Su GitHub Codespaces l'ambiente si avvia da solo: vedere la
[guida](docs/GUIDA.md).

## Documentazione

| Documento | Per che cosa |
| --- | --- |
| [Guida rapida](docs/GUIDA.md) | installazione e prima indagine, passo per passo |
| [Manuale d'uso](docs/MANUALE.md) | tutte le funzioni, i moduli, le chiavi, la manutenzione |
| [Riferimento tecnico](OSIRIS.md) | architettura, nucleo, rotte API, limiti noti |
| [Principi d'uso](ETHICS.md) | perimetro: che cosa Osiris fa e che cosa esclude |
| [Registro delle modifiche](CHANGELOG.md) | che cosa è cambiato rispetto a Flowsint |
| [Documentazione per sviluppatori](docs/developers/getting-started.mdx) | scrivere moduli, strumenti e tipi |

## Stato

Osiris è in sviluppo. La base (avvio, casi, blocco della raccolta, provenienza,
registro) è stata provata su GitHub Codespaces. I moduli aggiunti in seguito
passano le prove automatiche su risposte simulate ma non sono ancora stati
provati contro i servizi veri: l'elenco è nel
[riferimento tecnico](OSIRIS.md#stato-delle-verifiche).

## Struttura del repository

| Cartella | Contenuto |
| --- | --- |
| `osiris-core` | casi, fonti, asserzioni, registro, rapporto |
| `flowsint-core` | orchestrazione, grafo, provenienza, documenti, ANAC, osservazioni, assistente |
| `flowsint-types` | tipi di entità |
| `flowsint-enrichers` | moduli di raccolta e strumenti |
| `flowsint-api` | API (FastAPI) e migrazioni |
| `flowsint-app` | interfaccia (React) |

I nomi `flowsint-*` sono quelli del progetto d'origine e restano per poter
seguire i suoi aggiornamenti.

## Licenza e attribuzione

Apache License 2.0. Osiris deriva da Flowsint, © dei suoi autori; le modifiche
sono elencate in [NOTICE](NOTICE). L'uso è regolato anche dai
[principi d'uso](ETHICS.md) e dall'[avvertenza](DISCLAIMER.md).
