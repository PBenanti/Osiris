# Osiris: riferimento tecnico

Piattaforma personale d'indagine su fonti aperte: organizzazioni, infrastruttura
digitale, documenti e media, persone nel loro ruolo pubblico, reti informative.
È un fork privato di [Flowsint](https://github.com/reconurge/flowsint) (Apache 2.0),
dal commit `351dffa` del 12 dicembre 2026.

Questo documento descrive architettura, nucleo, moduli e rotte API. Per l'uso:
[guida rapida](docs/GUIDA.md) e [manuale](docs/MANUALE.md).

## Architettura

| Servizio | Ruolo |
| --- | --- |
| `app` | interfaccia React (Vite), porta 5173 |
| `api` | FastAPI, porta 5001; applica le migrazioni Alembic all'avvio |
| `celery` | esegue i moduli; con `-B` lancia i lavori giornalieri |
| `postgres` | utenti, indagini, casi, fonti, asserzioni, registro, archivi ANAC |
| `neo4j` | grafi degli sketch |
| `redis` | code ed eventi |
| `ollama` | modello linguistico locale dell'assistente |

Pacchetti Python (workspace `uv`): `osiris-core` (casi, fonti, asserzioni,
registro, rapporto), `flowsint-core` (orchestrazione, grafo, provenienza,
documenti, ANAC, osservazioni, assistente), `flowsint-types`,
`flowsint-enrichers`, `flowsint-api`. Interfaccia: `flowsint-app`.

Lavori giornalieri del worker: `osiris-purge-expired` (cancellazione dei casi
scaduti) e `osiris-run-watches` (ricontrollo delle osservazioni).

## Avvio

    .\osiris.ps1          # Windows (Docker Desktop con WSL 2)
    ./osiris.sh           # Linux, macOS, GitHub Codespaces

Gli script generano `.env` con segreti casuali al primo avvio (il file è
escluso da Git) e lanciano `docker compose -f docker-compose.dev.yml up -d --build`.
Per fermare: lo stesso script con `stop`.

Su Codespaces il devcontainer (`universal:2`, 4 core, 16 GB) lancia
`./osiris.sh` a ogni avvio. L'interfaccia chiama `/api` sulla propria origine
e il server di sviluppo inoltra al servizio `api` (`VITE_API_URL` vuoto,
`API_PROXY_TARGET`, `DEV_ALLOWED_HOSTS`). Si apre solo la porta 5173, privata.

## Che cosa cambia rispetto a Flowsint

- **Tolti** i moduli che cercano username e account social, operatori
  telefonici, profili Gravatar, database di violazioni e credenziali, e quelli
  centrati sull'individuo, con le dipendenze `sherlock-project` e `maigret`.
- **Aggiunto** `osiris-core` e, attorno a esso: blocco della raccolta senza
  caso, provenienza, vaglio delle ipotesi, documenti, cronologia, ricerca,
  valutazione delle fonti, osservazioni, assistente locale, rapporto DOCX.
- **Aggiunti** 15 moduli su fonti pubbliche e registri (tabelle sotto). In
  tutto i moduli sono 48, di cui 33 ereditati.
- **Aggiunti** i tipi `Tender`, `Officeholder`, `PublicOffice`.
- Marchio, logo e testi dell'interfaccia.

L'elenco puntuale è in [NOTICE](NOTICE) e nel [registro delle modifiche](CHANGELOG.md).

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

### Come si usa nell'interfaccia

Ogni indagine ha al più un caso. Nella pagina dell'indagine un riquadro chiede
finalità, perimetro e data di conservazione; finché il caso non è aperto,
arricchitori e flussi vengono rifiutati (HTTP 409) e l'interfaccia mostra il
motivo. Ogni lancio autorizzato scrive una voce di registro per ciascuna entità
interrogata; il registro si legge dallo stesso riquadro. Chiudere il caso
sospende la raccolta; cancellare l'indagine cancella asserzioni, fonti e copie.

Rotte: `GET` e `POST /api/cases/by-investigation/{id}`, `POST /api/cases/{id}/close`,
`GET /api/cases/{id}/audit`. I permessi sono quelli dell'indagine.

### Provenienza

Quando un arricchitore gira su uno sketch la cui indagine ha un caso aperto,
ogni nodo che crea produce un'asserzione per proprietà e ogni relazione
un'asserzione `rel:<TIPO>`, tutte legate a una fonte che rappresenta quella
esecuzione. A fine esecuzione l'estratto prodotto viene archiviato come copia
della fonte. Lo storico di un'entità si legge da
`GET /api/cases/{id}/assertions?entity_id=domain:example.org`.

Limiti noti:

- Per gli arricchitori ereditati da Flowsint la copia archiviata è ciò che
  l'arricchitore ha estratto, non la risposta grezza del servizio; quelli
  nuovi archiviano la risposta grezza.
- Le fonti dei moduli ereditati nascono con affidabilità F (non valutata);
  quelle dei moduli nuovi con il grado dichiarato dal modulo. Il grado si
  cambia dal riquadro del caso.
- Dopo la cancellazione a scadenza l'indagine resta, vuota, con il caso
  segnato come cancellato: per riprendere il lavoro serve una nuova indagine.
- Un errore nella registrazione non ferma l'arricchitore: finisce nel log
  dello sketch e per quell'esecuzione il nodo resta nel grafo senza asserzione.
- I tipi di entità sono ancora quelli di Flowsint. FollowTheMoney 4.13 richiede
  la libreria nativa ICU (pyicu), da aggiungere all'immagine Docker: rinviato.

I casi scaduti vengono cancellati una volta al giorno dal worker Celery
(avviato con `-B`): prima il grafo di ogni sketch dell'indagine, poi
asserzioni, fonti e copie. Se il grafo non si lascia svuotare, il caso resta
com'è e si riprova il giorno dopo.

Nello sketch, la scheda «Fonti» del pannello di un nodo mostra lo storico
dell'entità: ogni dato, la raccolta che lo sostiene e quando è stato raccolto.

## Modulo 1: organizzazioni

Prima fonte collegata: il registro LEI di [GLEIF](https://www.gleif.org/)
(API pubblica, senza chiave, dati CC0).

| Arricchitore | Da | A |
| --- | --- | --- |
| `org_to_lei` | nome di un'organizzazione | le entità giuridiche registrate con quel nome, legate al nodo di partenza da `POSSIBLY_SAME_AS` come **ipotesi** |
| `org_to_parents` | un'organizzazione con LEI | controllante diretta e ultima dichiarate, oppure il motivo per cui non ne dichiara |
| `org_to_children` | un'organizzazione con LEI | le entità che la dichiarano come controllante diretta (prime 200) |

| `org_to_sanctions` | un'organizzazione (meglio se con LEI e giurisdizione) | le voci di liste di sanzioni e di rischio che potrebbero corrisponderle, legate da `POSSIBLY_SAME_AS` come **ipotesi** |

`org_to_sanctions` interroga [OpenSanctions](https://www.opensanctions.org/)
e richiede una chiave, da salvare nel Vault con il nome `OPENSANCTIONS_API_KEY`.
Ogni organizzazione verificata consuma un credito del conto. I dati sono in
licenza CC BY-NC 4.0. Il punteggio riportato sul nodo misura la somiglianza
con l'entità cercata, non il rischio; l'assenza di risultati non prova
l'assenza da ogni lista.

`org_to_tenders` interroga [TED](https://ted.europa.eu/), il supplemento alla
Gazzetta ufficiale dell'UE per gli appalti (API pubblica, senza chiave), e
restituisce fino a 50 avvisi che nominano l'organizzazione tra gli offerenti,
come nodi **Tender**, con la stazione appaltante collegata da `BUYER_IN`. La
ricerca è per somiglianza del nome: il legame `TENDERED_IN` è un fatto solo
se l'avviso riporta proprio quel nome (a meno di maiuscole e punteggiatura) o
lo stesso numero di registro; altrimenti è un'ipotesi. Comparire tra gli
offerenti non significa avere vinto.

Uso tipico: nodo Organization con il nome, `org_to_lei`, scelta dell'entità
giusta tra i candidati, poi `org_to_parents` e `org_to_children` su quella.

Ogni risposta di GLEIF è archiviata per intero come fonte, con il suo
indirizzo, e i dati che ne derivano le sono attribuiti: nella scheda «Fonti»
il nome della fonte è un collegamento alla chiamata originale. Affidabilità
assegnata: B; il livello di corroborazione dichiarato da GLEIF è una proprietà
del nodo.

Da ricordare: le controllanti di GLEIF sono quelle del **consolidamento
contabile** dichiarate dall'entità stessa, non la titolarità effettiva.

### Appalti italiani (ANAC)

ANAC non offre un'interrogazione per impresa: pubblica archivi mensili della
Banca dati nazionale dei contratti pubblici, in licenza CC BY-SA 4.0. Osiris ne
carica due nel database locale e li interroga lì.

1. Scaricare dal [portale dei dati aperti di ANAC](https://dati.anticorruzione.it/opendata)
   i file completi `aggiudicatari_csv.zip` (dataset «Aggiudicatari») e
   `aggiudicazioni_csv.zip` (dataset «aggiudicazioni»). Sono alcune centinaia
   di megabyte l'uno. Il portale rifiuta gli scarichi automatici, quindi vanno
   presi dal browser.
2. Metterli nella cartella `anac-data/` del repository.
3. Caricarli:

       docker compose -f docker-compose.dev.yml exec api python -m flowsint_core.core.anac import /data/anac/aggiudicatari_csv.zip
       docker compose -f docker-compose.dev.yml exec api python -m flowsint_core.core.anac import /data/anac/aggiudicazioni_csv.zip
       docker compose -f docker-compose.dev.yml exec api python -m flowsint_core.core.anac status

Un file completo sostituisce i dati del suo tipo. I file di aggiornamento
mensile (nome che inizia con la data, come `20260901-aggiudicatari_csv.zip`)
sostituiscono solo i CIG che contengono. Il tracciato viene letto
dall'intestazione del file: se ANAC lo cambia, l'importazione si ferma ed
elenca le colonne trovate.

L'arricchitore `org_to_italian_awards` restituisce fino a 200 aggiudicazioni
come nodi **Tender** (CIG, data, importo, esito, ruolo nell'aggiudicazione),
legati da `AWARDED`. Cerca per codice fiscale se il nodo ha la proprietà
`tax_code`, altrimenti per nome: il legame è un fatto se il nome coincide a
meno della grafia della forma giuridica (S.p.A., SPA, SpA), un'ipotesi se solo
comincia allo stesso modo. Oggetto della gara e stazione appaltante non ci
sono: stanno negli archivi CIG mensili, molto più pesanti, non ancora caricati.

## Modulo 2: infrastruttura

Tre arricchitori sui domini, su servizi pubblici e senza chiave, che archiviano
la risposta grezza come fonte:

| Arricchitore | Fonte | Che cosa aggiunge al dominio |
| --- | --- | --- |
| `domain_to_registration` | RDAP, tramite rdap.org | date di registrazione, scadenza e ultimo aggiornamento, stato, server dei nomi; il registrar come nodo Organization (`REGISTERED_THROUGH`) |
| `domain_to_certificates` | Certificate Transparency, tramite crt.sh | i sottodomini nominati nei certificati (fino a 300), con prima e ultima emissione; le autorità emittenti |
| `domain_to_archive` | Wayback Machine | prima e ultima cattura della pagina iniziale, con gli indirizzi delle copie, e gli anni con catture |

I contatti dell'intestatario presenti in RDAP non vengono letti. Alcuni
registri nazionali non offrono RDAP: in quel caso l'arricchitore lo segnala e
non restituisce nulla. Gli arricchitori di Flowsint su WHOIS, DNS e sottodomini
restano disponibili, senza risposta grezza archiviata.

## Cronologia

«Cronologia» nel riquadro del caso mette in fila le asserzioni che portano una
data: costituzione di una società, registrazione di un dominio, primo
certificato, prima cattura in archivio, pubblicazione di un avviso, date citate
nei documenti. Le ipotesi scartate restano fuori. La stessa tabella apre il
rapporto DOCX. API: `GET /api/cases/{id}/timeline`.

## Fonti di riferimento

| Arricchitore | Fonte | Che cosa restituisce |
| --- | --- | --- |
| `org_to_wikidata` | Wikidata (senza chiave, CC0) | le schede con quel nome, escluse le persone, con LEI, sito ufficiale, data di fondazione, ISIN; legate da `POSSIBLY_SAME_AS` come ipotesi. Paese, controllante e sede arrivano come identificativi Wikidata (Q…), non come nomi |
| `org_to_news` | GDELT (senza chiave) | fino a 50 articoli recenti il cui testo contiene il nome esatto, come nodi Website datati, legati da `NAMED_IN` |

Wikidata è compilata da volontari: affidabilità assegnata C, utile per
incrociare identificativi da riscontrare poi sulla fonte primaria. GDELT è un
indice: attesta che l'articolo esiste e contiene il nome, non il suo contenuto
né che parli proprio di quell'organizzazione e non di un'omonima.

## Valutazione delle fonti e ricerca

«Fonti» nel riquadro del caso elenca le fonti con il grado di affidabilità
(scala A–F) assegnato in partenza dal modulo che le ha raccolte; chi indaga può
cambiarlo, e la modifica va a registro. Il grado compare nel rapporto accanto a
ogni citazione.

Il campo di ricerca del riquadro cerca un testo tra le asserzioni del caso
(entità, valori, note) e dentro le copie archiviate: documenti caricati, pagina
per pagina, e risposte grezze dei servizi. API: `GET /api/cases/{id}/sources`,
`POST /api/cases/{id}/sources/{source_id}/reliability`, `GET /api/cases/{id}/search?q=`.

## Osservazioni (monitoraggio)

«Osservazioni» nel riquadro del caso mette un dominio o un nome sotto
osservazione con un modulo a scelta (RDAP, certificati, archivio, LEI, TED,
stampa). Una volta al giorno il worker rilancia il modulo come farebbe chi
indaga: passa dal caso, scrive a registro con la sigla `monitor:`, produce
asserzioni con fonte. Ciò che il caso afferma dopo e non affermava prima è la
novità, mostrata sotto l'osservazione e annotata a registro.

- Il primo passaggio fa da riferimento e non segnala novità.
- «Controlla ora» lancia subito il ricontrollo.
- A caso chiuso o scaduto le osservazioni si fermano; con la cancellazione
  del caso spariscono.
- Non ci sono notifiche: le novità si leggono aprendo il riquadro.

API: `GET`/`POST /api/cases/{id}/watches`, `DELETE /api/cases/{id}/watches/{watch_id}`,
`POST /api/cases/{id}/watches/{watch_id}/run`.

## Vaglio delle ipotesi

Le ricerche per nome (LEI, liste di sanzioni, appalti) e l'ingestione non
decidono se due cose sono la stessa: propongono un legame come ipotesi. Nel
riquadro del caso, «Ipotesi da vagliare» le elenca con la fonte che le ha
proposte; chi indaga le conferma o le scarta, con un motivo facoltativo.

- L'ipotesi resta nello storico con il suo esito.
- Una conferma genera un'inferenza che cita l'ipotesi come premessa
  (`POSSIBLY_SAME_AS` diventa `SAME_AS`), con confidenza 0,9: è un giudizio di
  chi indaga, e come tale compare nel rapporto.
- Ogni esito va a registro.
- Il vaglio richiede un caso aperto.

Il vaglio si riflette sul grafo di ogni sketch dell'indagine: un legame
scartato viene tolto, e `POSSIBLY_SAME_AS` confermato diventa `SAME_AS`. Gli
altri legami confermati restano l'arco che erano. I due nodi non vengono fusi.
Se il grafo non risponde, il vaglio resta valido e l'errore va nel log.

API: `GET /api/cases/{id}/hypotheses`, `POST /api/cases/{id}/hypotheses/{assertion_id}/review`.

## Documenti

Dal riquadro del caso, «Carica un documento» accetta PDF, DOCX, TXT, MD e HTML
(e, per i soli metadati, XLSX, PPTX e immagini) fino a 25 MB. Il file viene archiviato per intero come fonte del caso e letto
pagina per pagina; ciò che vi si riconosce diventa asserzione, con la pagina e
il passo del testo in cui compare. Scegliendo uno sketch, il documento e le
entità riconosciute compaiono anche nel grafo, legati da `MENTIONS`.

Il riconoscimento è a regole:

| Che cosa | Come |
| --- | --- |
| Organizzazioni | solo quelle con una forma giuridica nel nome (S.p.A., S.r.l., GmbH, AG, SE, Ltd, LLC, Inc., SA, BV…) |
| Domini | nomi con dominio nazionale di due lettere o uno dei più comuni generici |
| Indirizzi IP | IPv4 validi |
| Date | `2024-03-12`, `12/03/2024`, `12 marzo 2024`, `March 12, 2024`; registrate come proprietà del documento |

Oltre al testo, l'ingestione legge ciò che il file dichiara di sé, e accetta
anche XLSX, PPTX e immagini (JPG, PNG, TIFF, WEBP), che non hanno testo da
leggere ma hanno metadati:

| File | Metadati letti |
| --- | --- |
| PDF | titolo, autore, programma di creazione e di produzione, date di creazione e modifica |
| DOCX, XLSX, PPTX | autore, ultimo a modificare, date, programma, organizzazione |
| Immagini | data di scatto, apparecchio, programma di elaborazione, coordinate GPS, dimensioni |

Sono registrati come proprietà del documento, con la nota «dichiarato dal file
stesso»: i metadati si alterano con facilità, quindi sono indizi e non prove.
Le date entrano nella cronologia. I nomi degli autori restano proprietà del
file e non diventano nodi.

Limiti: enti senza forma giuridica nel nome (ministeri, fondazioni, «Banca
d'Italia») non vengono riconosciuti; i PDF fatti di sole immagini non hanno
testo da leggere (manca l'OCR); le persone fisiche non vengono estratte, per
scelta. API: `POST /api/cases/{id}/documents`.

## Rapporto

«Rapporto DOCX» nel riquadro del caso scarica un documento Word (A4, Garamond,
giustificato) con: finalità e perimetro, metodo, entità raggruppate per tipo,
elenco delle fonti e registro delle interrogazioni. Ogni gruppo di dati porta
in nota a piè di pagina la fonte da cui proviene, con data di consultazione,
affidabilità e impronta della copia archiviata. Inferenze e ipotesi sono
marcate come tali. API: `GET /api/cases/{id}/report`.

Il rapporto è un'esposizione ordinata dei dati, non un testo argomentato.
Proprietà e relazioni note compaiono in italiano; quelle non ancora tradotte
restano con il nome tecnico.

## Persone nel ruolo pubblico

Una persona fisica entra nel caso solo come titolare di una carica presso un
ente indagato. Due tipi nuovi lo impongono nella struttura dei dati:
`Officeholder` ha nome, identificativo della scheda e fonte, e nessun campo
per nascita, residenza, famiglia, recapiti; `PublicOffice` è la carica.

- `org_to_officers`: dalla scheda Wikidata dell'ente legge amministratore
  delegato, presidente, consiglieri, direttore, capo del governo, fondatore,
  con inizio e fine di ciascun incarico. Richiede che il nodo abbia già la
  sua scheda (`org_to_wikidata`, poi rilancio sul nodo che corrisponde): per
  somiglianza di nome non si attribuiscono persone a un ente.
- `officeholder_to_offices`: dalla scheda del titolare legge le sole cariche
  ricoperte, con il periodo. Su un nodo creato a mano con il solo nome
  procede soltanto se una e una sola persona con quel nome risulta aver
  ricoperto cariche; altrimenti non attribuisce nulla e lo scrive nel log.

Il periodo è registrato nell'asserzione (non sull'arco del grafo) e porta la
carica nella cronologia e nel rapporto. Quando la fonte conosce solo l'anno,
l'inizio è riportato al 1° gennaio e la fine al 31 dicembre.

Wikidata è compilata da volontari (affidabilità C): le cariche vanno
riscontrate sulla fonte primaria (registro delle imprese, sito
dell'istituzione). I dati aperti di Camera, Senato e Parlamento europeo non
sono ancora interrogati direttamente. Il tipo `Individual` ereditato da
Flowsint, con i suoi campi anagrafici, resta nello schema ma nessun modulo di
Osiris lo produce.

## Registri societari (Companies House, OpenCorporates)

Due moduli interrogano i registri con chiave, e ciascuno ha un parametro
`registry` che sceglie: Companies House, OpenCorporates, oppure entrambi
(valore predefinito). Con «entrambi» viene interrogato ogni registro la cui
chiave è nel Vault; un registro scelto espressamente ma senza chiave è
segnalato nel log e saltato.

| Registro | Chiave nel Vault | Copertura | Affidabilità |
|---|---|---|---|
| Companies House | `COMPANIES_HOUSE_API_KEY` | Regno Unito, registro ufficiale | A |
| OpenCorporates | `OPENCORPORATES_API_KEY` | molte giurisdizioni, aggregatore | B |

- `org_to_registry`: cerca per nome e crea le società trovate con numero di
  registro, forma giuridica, stato, date di costituzione e cessazione, sede
  legale. Il legame con il nodo di partenza è un'ipotesi da vagliare: stesso
  nome non vuol dire stessa società.
- `org_to_registry_officers`: dei titolari di carica legge nome, ruolo e
  periodo. Lavora solo su un nodo che porta il numero di registro (quindi
  prodotto dal modulo precedente); un numero britannico vale per entrambi i
  registri. Gli amministratori che sono a loro volta società diventano nodi
  `Organization`.

Data di nascita, nazionalità, professione, paese di residenza e indirizzo di
recapito, che i registri espongono, non vengono letti. La chiave non entra
nell'indirizzo archiviato né nella copia della risposta.

Limiti: di Companies House si leggono i primi 100 titolari di una società;
OpenCorporates non distingue persone ed enti tra i titolari, e la distinzione
è fatta sulla ragione sociale (può sbagliare); nessuno dei due servizi è stato
interrogato dal vero, le prove usano risposte nella forma documentata.

## Assistente d'indagine (modello locale)

«Assistente» nel riquadro del caso fa leggere le asserzioni a un modello
linguistico eseguito in locale da Ollama (servizio `ollama` del compose) e ne
riceve lacune, contraddizioni e piste. Nessun dato del caso esce dalla
macchina: l'assistente non usa i fornitori esterni della chat di Flowsint.

- Il modello va scaricato una volta, a servizi avviati:
  `docker compose -f docker-compose.dev.yml exec ollama ollama pull llama3.2`
  (circa 2 GB). Per un altro modello impostare `OSIRIS_LLM_MODEL` nel file
  `.env` e scaricarlo allo stesso modo. Modelli più grandi ragionano meglio e
  chiedono più memoria: `llama3.2` gira con 8 GB, uno da 8 miliardi di
  parametri ne vuole 16.
- Senza scheda grafica la risposta arriva in minuti. La richiesta gira nel
  worker e l'interfaccia la attende.
- Ogni asserzione è passata al modello con una sigla; ogni osservazione deve
  citarne almeno una. Le osservazioni senza rinvio valido sono scartate e
  contate. Sotto ciascuna l'interfaccia mostra le asserzioni citate.
- L'assistente non scrive asserzioni. La consultazione va a registro con il
  nome del modello e il numero di osservazioni tenute e scartate.
- Al modello arrivano al più 300 asserzioni; le ipotesi scartate nel vaglio
  sono escluse.

Limite da tenere presente: il rinvio garantisce che l'osservazione poggi su
un'asserzione esistente, non che la legga correttamente. Un modello piccolo
può citare un'asserzione e travisarla; per questo il testo citato è sempre a
vista.

API: `POST /api/cases/{id}/assistant` restituisce un identificativo;
`GET /api/cases/{id}/assistant/{task_id}` restituisce la risposta quando è pronta.

## Scrivere un modulo con provenienza

Oltre a quanto descritto in `docs/developers/`, un modulo di Osiris:

    with self.evidence(reply.url, reply.raw, publisher="GLEIF",
                       license="CC0 1.0", reliability=Reliability.B):
        self.create_node(found)
        self.create_relationship(org, found, "POSSIBLY_SAME_AS", hypothesis=True)
        self.create_relationship(holder, org, "CHAIRS",
                                 valid_from=start, valid_to=end)

- `evidence(...)` archivia la risposta grezza e le attribuisce ciò che viene
  creato nel blocco. L'indirizzo e il contenuto non devono contenere chiavi.
- `hypothesis=True` registra la relazione come ipotesi da vagliare.
- `valid_from` e `valid_to` registrano il periodo nell'asserzione.
- Una corrispondenza per nome non è mai un fatto.
- Di una persona si creano solo nodi `Officeholder`, legati a un ente da un
  ruolo.

## Test

    uv sync --all-packages --all-groups
    for d in osiris-core flowsint-types flowsint-core flowsint-api flowsint-enrichers; do
      (cd $d && uv run pytest -q)
    done
    uv run ruff check .
    cd flowsint-app && yarn typecheck && yarn build

Le prove non usano la rete: i servizi esterni sono sostituiti da risposte
nella forma documentata. Tre prove ereditate di `flowsint-enrichers`
richiedono rete e Redis e falliscono dove mancano. Il controllo dei tipi
dell'interfaccia riporta 86 errori ereditati, nessuno nei file di Osiris.

## Stato delle verifiche

**Provato dal vero** (GitHub Codespaces, dicembre 2026): costruzione delle
immagini, prima migrazione su PostgreSQL, avvio dei servizi, registrazione e
accesso, riquadro del caso, rifiuto del lancio senza caso, lancio di
`domain_to_dns` con caso aperto, registrazione di asserzioni e registro.

**Provato solo con risposte simulate**:

- migrazioni successive alla prima su PostgreSQL;
- tutti i moduli su servizi esterni: GLEIF, OpenSanctions, TED, RDAP, crt.sh,
  Wayback, Wikidata, GDELT, Companies House, OpenCorporates. Le forme di GLEIF,
  OpenSanctions, TED, Companies House e OpenCorporates sono riscontrate sulla
  documentazione; RDAP, crt.sh, Wayback, Wikidata e GDELT sono scritte a memoria;
- importazione ANAC (i nomi veri delle colonne non sono verificati);
- scheda «Fonti» del nodo, documenti, rapporto, cronologia, ricerca,
  valutazione delle fonti, vaglio delle ipotesi sul grafo, osservazioni,
  cancellazione a scadenza;
- assistente con un modello vero;
- `osiris.ps1` su Windows.

## Limiti aperti

- Schema FollowTheMoney non adottato (richiede la libreria nativa ICU).
- Tipi ereditati fuori perimetro ancora nello schema: Individual, Phone,
  Username, SocialAccount, Credential, Leak, Breach, CreditCard, BankAccount,
  Gravatar. Nessun modulo li produce; si possono creare a mano.
- Tre moduli ereditati sono fuori dal perimetro e restano attivi per scelta:
  `domain_to_history`, `domain_to_whois_history`, `email_to_domains` possono
  restituire nomi e recapiti di intestatari di domini. Portano l'attributo
  `OUT_OF_SCOPE`: la descrizione comincia con `[FUORI PERIMETRO]` e ogni
  esecuzione scrive l'avviso nel log dello sketch.
- Cariche degli eletti solo da Wikidata; mancano Camera, Senato, Parlamento
  europeo.
- Nessuna notifica per le osservazioni; nessun OCR; nessuna mappa per le
  coordinate delle immagini.
- Identificativi Wikidata (Q…) non risolti in nomi per paese, sede,
  controllante.
- Confidenza del vaglio fissa a 0,9.
- Un caso cancellato lascia l'indagine inutilizzabile per un caso nuovo.
- Companies House: solo i primi 100 titolari di una società.
