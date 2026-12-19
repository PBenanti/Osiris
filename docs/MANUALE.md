# Osiris: manuale d'uso

Questo manuale descrive come si lavora con Osiris. Per installare e fare una
prima prova c'è la [guida rapida](GUIDA.md); per architettura, rotte API e
dettagli d'implementazione c'è il [riferimento tecnico](../OSIRIS.md).

## Indice

1. [Concetti](#concetti)
2. [Perimetro](#perimetro)
3. [Avvio, arresto, aggiornamento](#avvio-arresto-aggiornamento)
4. [Indagini, casi, sketch](#indagini-casi-sketch)
5. [Il riquadro del caso](#il-riquadro-del-caso)
6. [Lanciare i moduli](#lanciare-i-moduli)
7. [Catalogo dei moduli](#catalogo-dei-moduli)
8. [Vaglio delle ipotesi](#vaglio-delle-ipotesi)
9. [Fonti e affidabilità](#fonti-e-affidabilità)
10. [Documenti](#documenti)
11. [Cronologia e ricerca](#cronologia-e-ricerca)
12. [Osservazioni](#osservazioni)
13. [Assistente d'indagine](#assistente-dindagine)
14. [Rapporto](#rapporto)
15. [Chiavi e Vault](#chiavi-e-vault)
16. [Appalti italiani: caricare gli archivi ANAC](#appalti-italiani-caricare-gli-archivi-anac)
17. [Dati, copie di sicurezza, cancellazione](#dati-copie-di-sicurezza-cancellazione)
18. [Risoluzione dei problemi](#risoluzione-dei-problemi)
19. [Limiti noti](#limiti-noti)
20. [Glossario](#glossario)

## Concetti

| Termine | Che cos'è |
| --- | --- |
| Indagine | il contenitore del lavoro: sketch, documenti, un caso |
| Caso | la dichiarazione che autorizza la raccolta: finalità, perimetro, data di conservazione |
| Sketch | una tavola con il grafo di nodi e relazioni |
| Modulo | un'operazione che da un nodo ne ricava altri interrogando una fonte (nel codice e nei menu: *enricher*) |
| Fonte | la copia archiviata di ciò che un servizio o un documento ha restituito |
| Asserzione | un singolo dato su un'entità, legato alla sua fonte |
| Registro | l'elenco non modificabile di ciò che è stato fatto nel caso |

Un'asserzione è di tre specie, e Osiris non le confonde mai:

- **fatto**: lo dice una fonte archiviata;
- **inferenza**: lo deduce chi indaga, da asserzioni precise che vengono citate;
- **ipotesi**: una proposta da verificare, tipicamente una somiglianza di nome.

Nulla viene sovrascritto. Se due fonti dicono cose diverse, le due asserzioni
restano affiancate, ciascuna con la sua fonte e la sua data.

## Perimetro

Osiris indaga organizzazioni, infrastruttura, documenti e reti informative.
Una persona fisica entra nel caso solo per la carica che ricopre presso un
ente indagato: amministratore, presidente, eletto, firmatario.

Per costruzione restano fuori: indirizzi di residenza, familiari, recapiti e
account personali, salute, vita privata, credenziali e dati da violazioni. I
moduli di Flowsint che cercavano queste cose sono stati tolti. Quando una
fonte espone dati di questo tipo insieme alla carica (data di nascita,
indirizzo di recapito, nazionalità nei registri societari), Osiris non li
legge.

I servizi sono interrogati solo attraverso le loro interfacce ufficiali. Se un
sito rifiuta l'accesso automatico, Osiris non lo aggira: è il caso del portale
ANAC, i cui archivi vanno scaricati a mano.

I principi completi sono in [ETHICS.md](../ETHICS.md).

## Avvio, arresto, aggiornamento

| Operazione | Windows | Linux, macOS, Codespaces |
| --- | --- | --- |
| Avviare | `.\osiris.ps1` | `./osiris.sh` |
| Fermare | `.\osiris.ps1 stop` | `./osiris.sh stop` |
| Stato dei servizi | `docker compose -f docker-compose.dev.yml ps` | lo stesso |
| Log dell'API | `docker compose -f docker-compose.dev.yml logs api` | lo stesso |

Per aggiornare: fermare, eseguire `git pull`, riavviare. Lo script ricostruisce
le immagini e all'avvio l'API applica le migrazioni del database.

I servizi sono sette: `postgres` (dati), `neo4j` (grafo), `redis` (code),
`api`, `celery` (esecuzione dei moduli e lavori giornalieri), `app`
(interfaccia), `ollama` (modello locale dell'assistente).

Al primo avvio lo script genera `.env` con i segreti della macchina, tra cui
la chiave che cifra il Vault. Chi perde quel file perde l'accesso alle chiavi
salvate. Non va caricato su GitHub: è già escluso.

Su Codespaces si apre solo la porta 5173, e resta privata.

## Indagini, casi, sketch

Ogni indagine ha al più un caso. Il caso si apre dalla pagina dell'indagine,
nel riquadro «Caso non dichiarato», compilando:

- **Finalità** (obbligatoria, almeno venti caratteri): che cosa si vuole
  accertare, e perché.
- **Perimetro** (facoltativo): entità e fonti ammesse.
- **Conservare fino al** (obbligatoria, nel futuro): il giorno della
  cancellazione.

Stati del caso:

| Stato | Che cosa si può fare |
| --- | --- |
| Aperto | raccogliere, caricare documenti, vagliare, osservare |
| Chiuso | consultare, cercare, scaricare il rapporto; nessuna nuova raccolta |
| Cancellato | resta solo il registro |

Un caso si chiude a mano, o scade da solo alla data di conservazione. Una
volta al giorno i casi scaduti vengono cancellati: prima il grafo degli sketch,
poi asserzioni, fonti e copie archiviate. La cancellazione non si annulla.
Dopo la cancellazione l'indagine resta vuota e non accetta un caso nuovo: per
riprendere il lavoro se ne crea un'altra.

Cancellare l'indagine cancella subito anche il caso e i suoi dati.

## Il riquadro del caso

Nella pagina dell'indagine, a caso aperto, il riquadro mostra finalità,
scadenza e quattro contatori (asserzioni, entità, raccolte, ipotesi da
vagliare), e dà accesso a:

| Voce | Funzione |
| --- | --- |
| Campo di ricerca | cerca nei dati e nei documenti del caso |
| Ipotesi da vagliare | conferma o scarto delle corrispondenze proposte |
| Carica un documento | ingestione di un file |
| Fonti | elenco delle fonti con il grado di affidabilità |
| Cronologia | i fatti datati, in ordine |
| Osservazioni | ricontrollo giornaliero di domini e nomi |
| Assistente | lacune, contraddizioni e piste proposte dal modello locale |
| Rapporto DOCX | il documento del caso |
| Registro | ciò che è stato fatto, voce per voce |

## Lanciare i moduli

Nello sketch: clic destro su un nodo (o su una selezione di nodi), poi il
modulo. I moduli proposti sono quelli che accettano quel tipo di nodo. Se il
modulo ha parametri o chiavi, si apre una scheda per sceglierli.

A ogni lancio Osiris:

1. controlla che l'indagine abbia un caso aperto e non scaduto, altrimenti
   rifiuta;
2. scrive a registro un'interrogazione per ciascuna entità;
3. archivia la risposta della fonte;
4. registra un'asserzione per ogni proprietà e per ogni relazione prodotta.

Il pannello di un nodo ha la scheda «Fonti»: per ogni dato mostra quale
raccolta lo sostiene e quando. Per i moduli nuovi il nome della fonte è il
collegamento alla chiamata originale.

Le sequenze di moduli (*flow*) ereditate da Flowsint funzionano, e passano
dallo stesso controllo.

**Regola generale sui nomi.** Un modulo che cerca per nome non decide che cosa
corrisponde a che cosa: crea i candidati e li lega al nodo di partenza con
`POSSIBLY_SAME_AS`, come ipotesi. I moduli che ricavano dati ulteriori
(controllanti, cariche, titolari) vanno lanciati sul candidato giusto, perché
è quello a portare l'identificativo.

## Catalogo dei moduli

«Raccolta grezza» indica che la risposta del servizio è archiviata per intero;
per i moduli ereditati la copia è ciò che il modulo ha estratto.

### Organizzazioni

| Modulo | Fonte | Chiave | Che cosa restituisce |
| --- | --- | --- | --- |
| `org_to_lei` | GLEIF | no | entità giuridiche con quel nome, come ipotesi |
| `org_to_parents` | GLEIF | no | controllante diretta e ultima dichiarate, o il motivo per cui mancano |
| `org_to_children` | GLEIF | no | entità che la dichiarano controllante (prime 200) |
| `org_to_registry` | Companies House, OpenCorporates | sì | società con quel nome: numero, forma, stato, date, sede |
| `org_to_registry_officers` | Companies House, OpenCorporates | sì | titolari di carica: nome, ruolo, periodo |
| `org_to_sanctions` | OpenSanctions | sì | possibili voci in liste di sanzioni e di rischio, come ipotesi |
| `org_to_wikidata` | Wikidata | no | schede con quel nome: LEI, sito, fondazione, ISIN |
| `org_to_officers` | Wikidata | no | amministratore delegato, presidente, consiglieri, direttore, capo del governo, fondatore, con periodo |
| `org_to_tenders` | TED | no | fino a 50 avvisi di gara europei che la nominano tra gli offerenti |
| `org_to_italian_awards` | ANAC, in locale | no | fino a 200 aggiudicazioni italiane |
| `org_to_news` | GDELT | no | fino a 50 articoli recenti che contengono il nome esatto |
| `org_to_infos` | SIRENE (Francia) | no | anagrafe d'impresa francese (ereditato) |
| `org_to_domains` | Whoxy | sì | domini registrati a suo nome (ereditato) |
| `org_to_asn` | ProjectDiscovery | sì | sistemi autonomi (ereditato) |

Avvertenze di lettura:

- Le controllanti di GLEIF sono quelle del consolidamento contabile dichiarate
  dall'entità: non sono la titolarità effettiva.
- Il punteggio di OpenSanctions misura la somiglianza con l'entità cercata,
  non il rischio. Nessun risultato non prova l'assenza da ogni lista. Ogni
  organizzazione verificata consuma un credito.
- Comparire tra gli offerenti di un avviso TED non significa avere vinto.
- GDELT attesta che un articolo esiste e contiene il nome: non che parli di
  quell'organizzazione e non di un'omonima.
- `org_to_registry` e `org_to_registry_officers` hanno il parametro
  **registry**: Companies House, OpenCorporates o entrambi. «Entrambi» usa
  ogni registro la cui chiave è nel Vault.

### Cariche

| Modulo | Fonte | Che cosa restituisce |
| --- | --- | --- |
| `officeholder_to_offices` | Wikidata | le cariche pubbliche ricoperte dal titolare, con periodo |

Di una persona il nodo porta nome, identificativo della scheda e fonte. Su un
nome inserito a mano il modulo procede solo se una e una sola persona con quel
nome risulta aver ricoperto cariche; altrimenti non attribuisce nulla.

Quando la fonte conosce solo l'anno di una carica, l'inizio è riportato al
1° gennaio e la fine al 31 dicembre.

### Domini e infrastruttura

| Modulo | Fonte | Chiave | Che cosa restituisce |
| --- | --- | --- | --- |
| `domain_to_registration` | RDAP | no | date di registrazione e scadenza, stato, server dei nomi, registrar (raccolta grezza) |
| `domain_to_certificates` | crt.sh | no | sottodomini nominati nei certificati, fino a 300 (raccolta grezza) |
| `domain_to_archive` | Wayback Machine | no | prima e ultima cattura, anni con catture (raccolta grezza) |
| `domain_to_dns`, `domain_to_ip` | DNS | facoltativa | indirizzi IP |
| `domain_to_subdomains` | più fonti | no | sottodomini |
| `domain_to_root_domain` | calcolo | no | dominio principale |
| `domain_to_whois` | WHOIS | no | scheda WHOIS |
| `domain_to_tls`, `domain_to_website` | richiesta diretta | no | certificato, sito |
| `domain_to_asn` | ProjectDiscovery | sì | sistema autonomo |
| `domain_to_history` | Whoxy | sì | storico delle registrazioni |
| `domain_to_whois_history` | WhoisXML | sì | storico WHOIS |
| `ip_to_infos` | ip-api.com | no | rete, operatore, paese |
| `ip_to_domain` | DNS inverso, certificati | no | domini |
| `ip_to_asn`, `ip_to_ports` | ProjectDiscovery | sì | sistema autonomo, porte aperte |
| `ip_to_fraudscore` | Scamalytics | sì | punteggio di rischio |
| `asn_to_cidrs`, `cidr_to_ips` | ProjectDiscovery | sì | blocchi e indirizzi |
| `email_to_domain` | calcolo | no | dominio dell'indirizzo |
| `email_to_domains` | Whoxy | sì | domini registrati con quell'indirizzo |

I contatti dell'intestatario presenti in RDAP non vengono letti.

**Moduli fuori perimetro.** Tre moduli ereditati restano attivi per scelta e
sono marcati `[FUORI PERIMETRO]`: `domain_to_history`,
`domain_to_whois_history` ed `email_to_domains`. Possono restituire nomi e
recapiti di intestatari di domini, cioè dati personali che il perimetro di
Osiris esclude. L'avviso compare nella descrizione del modulo, al momento di
sceglierlo, e nel log dello sketch a ogni esecuzione. Per il resto funzionano
come gli altri: passano dal caso e vanno a registro.

`ip_to_ports` esegue una scansione attiva: va usato solo su sistemi per cui
si ha titolo.

### Siti

| Modulo | Che cosa restituisce |
| --- | --- |
| `website_to_domain` | dominio |
| `website_to_links`, `website_to_crawler` | collegamenti interni ed esterni |
| `website_to_text` | testo della pagina |
| `website_to_webtrackers` | codici di tracciamento |
| `tech_detect` | tecnologie in uso |
| `website_to_subdomains` | sottodomini (chiave C99) |

### Altro, ereditato

`cryptowallet_to_transactions` e `cryptowallet_to_nfts` (Etherscan, con
chiave), `n8n_connector` (collegamento a flussi n8n propri).

## Vaglio delle ipotesi

«Ipotesi da vagliare» elenca le corrispondenze proposte, ciascuna con la fonte
che l'ha suggerita. Per ognuna: confermare o scartare, con un motivo
facoltativo.

- **Conferma**: nasce un'inferenza che cita l'ipotesi come premessa. Nel grafo
  `POSSIBLY_SAME_AS` diventa `SAME_AS`. Nel rapporto compare come giudizio di
  chi indaga.
- **Scarto**: il legame viene tolto dal grafo. L'ipotesi resta nello storico
  con il suo esito ed esce da cronologia e assistente; nel rapporto compare
  come ipotesi scartata, con il motivo.

I due nodi non vengono mai fusi. Ogni esito va a registro. Il vaglio richiede
un caso aperto.

## Fonti e affidabilità

Ogni fonte ha un grado sulla scala A–F, assegnato in partenza dal modulo che
l'ha raccolta:

| Grado | Significato | Assegnato in partenza a |
| --- | --- | --- |
| A | completamente affidabile | Companies House, TED, ANAC, RDAP, crt.sh, Wayback Machine |
| B | di norma affidabile | GLEIF, OpenSanctions, OpenCorporates, GDELT |
| C | abbastanza affidabile | Wikidata |
| D | di norma non affidabile | |
| E | inaffidabile | |
| F | non valutabile | documenti caricati e moduli ereditati, finché non valutati |

Il grado riguarda la fonte, non il singolo dato: un registro ufficiale riporta
fedelmente ciò che gli è stato dichiarato, vero o no.

«Fonti» nel riquadro del caso le elenca; il grado si può cambiare e la
modifica va a registro. Il grado compare nel rapporto accanto a ogni citazione.

Ogni copia archiviata ha un'impronta SHA-256, riverificata a ogni lettura.

## Documenti

«Carica un documento» accetta file fino a 25 MB:

| Formato | Che cosa si legge |
| --- | --- |
| PDF, DOCX, TXT, MD, HTML | testo e metadati |
| XLSX, PPTX | solo metadati |
| JPG, PNG, TIFF, WEBP | solo metadati (data di scatto, apparecchio, coordinate) |

Il file è archiviato per intero come fonte del caso. Nel testo vengono
riconosciuti, a regole:

- organizzazioni con una forma giuridica nel nome (S.p.A., S.r.l., GmbH, Ltd,
  Inc., SA…);
- domini;
- indirizzi IPv4;
- date, nei formati italiani e inglesi più comuni.

Ogni entità riconosciuta porta la pagina e il passo in cui compare. Scegliendo
uno sketch, documento ed entità entrano anche nel grafo, legati da `MENTIONS`.
Con «Solo archivio e asserzioni» restano fuori dal grafo.

I metadati sono registrati come «dichiarati dal file stesso»: si alterano con
facilità, sono indizi. I nomi degli autori restano proprietà del file e non
diventano nodi. Le persone citate nel testo non vengono estratte.

## Cronologia e ricerca

**Cronologia** mette in fila tutto ciò che nel caso porta una data:
costituzioni, registrazioni di domini, certificati, catture d'archivio, avvisi
pubblicati, inizio delle cariche, date citate nei documenti. È la stessa
tabella che apre il rapporto.

**Ricerca** (campo in alto nel riquadro, Invio per lanciare) cerca un testo:

- tra le asserzioni: entità, valori, note;
- dentro le copie archiviate: documenti, pagina per pagina, e risposte dei
  servizi.

## Osservazioni

Un'osservazione ricontrolla ogni giorno un dominio o un nome con un modulo a
scelta:

| Su | Moduli disponibili |
| --- | --- |
| Dominio | registrazione (RDAP), certificati (crt.sh), catture in archivio (Wayback) |
| Nome | registro LEI (GLEIF), avvisi di gara (TED), articoli di stampa (GDELT) |

Il ricontrollo passa dal caso come ogni altro lancio e va a registro con la
sigla `monitor:`. Ciò che il caso afferma dopo e non affermava prima è la
novità, mostrata sotto l'osservazione.

- Il primo passaggio fa da riferimento e non segnala novità.
- «Controlla ora» lancia subito il ricontrollo.
- A caso chiuso o scaduto le osservazioni si fermano.
- Non ci sono notifiche: le novità si leggono aprendo il riquadro.

## Assistente d'indagine

L'assistente fa leggere le asserzioni del caso a un modello linguistico che
gira sulla macchina (servizio `ollama`). Nessun dato esce dal computer.

**Preparazione**, una sola volta, a servizi avviati:

    docker compose -f docker-compose.dev.yml exec ollama ollama pull llama3.2

Lo scarico è di circa 2 GB. Per un modello diverso: aggiungere
`OSIRIS_LLM_MODEL=<nome>` al file `.env`, scaricarlo allo stesso modo,
riavviare. Modelli più grandi ragionano meglio e chiedono più memoria.

**Uso**: «Assistente», poi «Chiedi all'assistente». Senza scheda grafica la
risposta arriva in alcuni minuti; la pagina resta in attesa.

Il modello restituisce osservazioni di tre tipi: **lacuna** (ciò che manca
rispetto alla finalità), **contraddizione** (asserzioni che non possono essere
vere insieme), **pista** (una verifica che i dati suggeriscono).

Garanzie e limiti:

- ogni osservazione deve citare almeno un'asserzione del caso; quelle che non
  lo fanno sono scartate e contate;
- sotto ogni osservazione c'è il testo delle asserzioni citate: va letto,
  perché un modello piccolo può citare un'asserzione e travisarla;
- l'assistente non scrive nel caso: propone;
- legge al più 300 asserzioni, escluse le ipotesi scartate;
- ogni consultazione va a registro.

## Rapporto

«Rapporto DOCX» scarica un documento Word in A4, Garamond, giustificato, con:

1. finalità e perimetro;
2. metodo;
3. cronologia;
4. entità, raggruppate per tipo;
5. elenco delle fonti;
6. registro delle interrogazioni.

Ogni gruppo di dati ha in nota a piè di pagina la fonte, con data di
consultazione, affidabilità e impronta della copia. Inferenze e ipotesi sono
marcate come tali; le ipotesi scartate sono riportate come scartate, con il
motivo.

Il rapporto espone i dati in ordine: non è un testo argomentato. Le proprietà
non ancora tradotte restano con il nome tecnico.

## Chiavi e Vault

Le chiavi dei servizi si salvano nella pagina **Vault** dell'interfaccia, con
il nome esatto che il modulo si aspetta. Sono cifrate con la chiave contenuta
in `.env`.

| Nome nel Vault | Servizio | Serve a | Note |
| --- | --- | --- | --- |
| `COMPANIES_HOUSE_API_KEY` | Companies House | registri societari, Regno Unito | gratuita |
| `OPENCORPORATES_API_KEY` | OpenCorporates | registri societari, molte giurisdizioni | su richiesta |
| `OPENSANCTIONS_API_KEY` | OpenSanctions | liste di sanzioni | a crediti; dati CC BY-NC 4.0 |
| `PDCP_API_KEY` | ProjectDiscovery | ASN, blocchi, porte, DNS | moduli ereditati |
| `WHOXY_API_KEY` | Whoxy | storico e ricerca inversa WHOIS | moduli ereditati |
| `WHOISXML_API_KEY` | WhoisXML | storico WHOIS | moduli ereditati |
| `SCAMLYTICS_USERNAME`, `SCAMLYTICS_API_KEY` | Scamalytics | punteggio di rischio IP | moduli ereditati |
| `C99_API_KEY` | c99.nl | sottodomini | moduli ereditati |
| `ETHERSCAN_API_KEY` | Etherscan | portafogli | moduli ereditati |

GLEIF, TED, RDAP, crt.sh, Wayback, Wikidata e GDELT non chiedono chiave.

Le chiavi non vengono mai scritte nelle fonti archiviate né negli indirizzi
registrati.

## Appalti italiani: caricare gli archivi ANAC

ANAC non offre un'interrogazione per impresa: pubblica archivi della Banca
dati nazionale dei contratti pubblici (CC BY-SA 4.0). Osiris li carica nel
database locale.

1. Dal [portale dei dati aperti di ANAC](https://dati.anticorruzione.it/opendata)
   scaricare con il browser `aggiudicatari_csv.zip` e `aggiudicazioni_csv.zip`
   (alcune centinaia di megabyte l'uno).
2. Metterli nella cartella `anac-data/` del repository.
3. Caricarli:

       docker compose -f docker-compose.dev.yml exec api python -m flowsint_core.core.anac import /data/anac/aggiudicatari_csv.zip
       docker compose -f docker-compose.dev.yml exec api python -m flowsint_core.core.anac import /data/anac/aggiudicazioni_csv.zip
       docker compose -f docker-compose.dev.yml exec api python -m flowsint_core.core.anac status

Un file completo sostituisce i dati del suo tipo. I file di aggiornamento
mensile (nome che inizia con la data) sostituiscono solo i CIG che contengono.

`org_to_italian_awards` cerca per codice fiscale se il nodo ha la proprietà
`tax_code`, altrimenti per nome. Oggetto della gara e stazione appaltante non
sono inclusi.

## Dati, copie di sicurezza, cancellazione

I dati stanno in volumi di Docker sulla macchina:

| Volume | Contenuto |
| --- | --- |
| `pg_data_dev` | utenti, indagini, casi, asserzioni, registro, archivi ANAC |
| `neo4j_data_dev` | grafi degli sketch |
| `osiris_archive_dev` | copie archiviate delle fonti |
| `ollama_dev` | modelli dell'assistente |

Per una copia di sicurezza servono i primi tre e il file `.env`. Senza `.env`
le chiavi del Vault non si decifrano.

`./osiris.sh stop` ferma i servizi e conserva i dati. Il comando
`docker compose -f docker-compose.dev.yml down -v` elimina anche i volumi:
cancella tutto, senza rimedio.

## Risoluzione dei problemi

| Sintomo | Causa probabile | Rimedio |
| --- | --- | --- |
| Il lancio è rifiutato | manca il caso, o è chiuso o scaduto | aprire un caso; se è scaduto, nuova indagine |
| Un modulo non restituisce nulla | manca la chiave, o il nodo non ha l'identificativo richiesto | leggere il log dello sketch; lanciare prima il modulo di ricerca e ripetere sul candidato |
| `org_to_parents` non trova nulla | il nodo non ha un LEI | lanciarlo sul candidato prodotto da `org_to_lei` |
| `org_to_officers` non trova nulla | il nodo non ha una scheda Wikidata | lanciarlo sul candidato prodotto da `org_to_wikidata` |
| `org_to_registry_officers` non trova nulla | il nodo non ha un numero di registro | lanciarlo sul candidato prodotto da `org_to_registry` |
| `domain_to_registration` non trova nulla | il registro nazionale non offre RDAP | usare `domain_to_whois` |
| L'assistente dice che il modello manca | modello non scaricato | `ollama pull`, vedi sopra |
| L'assistente non risponde | memoria insufficiente o servizio fermo | controllare `docker compose … ps` e i log di `ollama` |
| L'importazione ANAC si ferma | ANAC ha cambiato il tracciato | il messaggio elenca le colonne trovate: segnalarlo |
| Le chiavi del Vault non si leggono più | `.env` rigenerato | ripristinare il vecchio `.env`, o reinserire le chiavi |
| Codespaces in «recovery mode» | costruzione del contenitore fallita | Rebuild Container |

## Limiti noti

- Molte funzioni non sono ancora state provate contro i servizi veri: vedere
  lo [stato delle verifiche](../OSIRIS.md#stato-delle-verifiche).
- Le cariche degli eletti vengono da Wikidata; Camera, Senato e Parlamento
  europeo non sono interrogati direttamente.
- Paese, sede e controllante di Wikidata arrivano come identificativi (Q…).
- Enti senza forma giuridica nel nome non sono riconosciuti nei documenti.
- I PDF di sole immagini non hanno testo leggibile: manca l'OCR.
- Le osservazioni non mandano notifiche.
- Di Companies House si leggono i primi 100 titolari di una società.
- OpenCorporates non distingue persone ed enti tra i titolari: decide la
  ragione sociale, e può sbagliare.
- Restano nello schema tipi ereditati che nessun modulo di Osiris produce
  (Individual, Phone, Username, SocialAccount e altri).

## Glossario

| Termine | Significato |
| --- | --- |
| ASN | numero di sistema autonomo: identifica una rete su Internet |
| CIG | codice identificativo di gara, in Italia |
| Certificate Transparency | registri pubblici dei certificati TLS emessi |
| LEI | Legal Entity Identifier: codice mondiale delle entità giuridiche |
| RDAP | protocollo che ha sostituito WHOIS per i dati di registrazione |
| SHA-256 | impronta che identifica in modo univoco un contenuto |
| TED | Tenders Electronic Daily: gli appalti pubblicati dall'Unione europea |
