# Osiris: guida rapida

Dall'installazione al primo rapporto in sei passi. Per il dettaglio di ogni
funzione c'è il [manuale](MANUALE.md).

## 1. Installare e avviare

Servono Docker e Git. Su Windows: Docker Desktop con WSL 2, avviato prima di
cominciare. Conviene avere almeno 8 GB di memoria liberi, 16 se si usa
l'assistente.

**Windows** (PowerShell):

    git clone https://github.com/PBenanti/Osiris.git
    cd Osiris
    .\osiris.ps1

Se PowerShell rifiuta lo script:
`powershell -ExecutionPolicy Bypass -File .\osiris.ps1`.

**Linux e macOS**:

    git clone https://github.com/PBenanti/Osiris.git
    cd Osiris
    ./osiris.sh

**GitHub Codespaces**: dalla pagina del repository, Code → Codespaces → Create
codespace on main. L'ambiente lancia da solo `./osiris.sh`. Quando i servizi
sono pronti, aprire la porta 5173 dalla scheda Ports. Aprire solo quella, e
non renderla mai pubblica.

Il primo avvio costruisce le immagini e richiede alcuni minuti. Lo script crea
il file `.env` con segreti generati sulla macchina: non va condiviso né
caricato su GitHub.

L'interfaccia è su http://localhost:5173. Al primo accesso si registra un
utente: resta nel database locale.

## 2. Creare un'indagine e aprire il caso

1. Dal pannello principale creare una nuova indagine e darle un nome.
2. Nella pagina dell'indagine, il riquadro «Caso non dichiarato» chiede:
   - **finalità**: perché si raccoglie, in almeno venti caratteri
     (per esempio «Verificare la catena di controllo di Alfa S.p.A.»);
   - **perimetro** (facoltativo): entità e fonti ammesse;
   - **data di conservazione**: il giorno in cui i dati saranno cancellati.
3. Aprire il caso.

Finché il caso non è aperto, ogni modulo viene rifiutato con il messaggio
«l'indagine non ha un caso».

## 3. Mettere il primo nodo nel grafo

1. Nell'indagine creare uno sketch: è la tavola su cui si disegna il grafo.
2. Aggiungere un nodo, per esempio un'organizzazione con il suo nome, oppure
   un dominio.

## 4. Lanciare i moduli

Clic destro sul nodo, poi scegliere il modulo. Un percorso tipico su
un'organizzazione:

| Passo | Modulo | Che cosa si ottiene |
| --- | --- | --- |
| 1 | `org_to_lei` | le entità giuridiche registrate con quel nome |
| 2 | vaglio | si conferma quale candidato è l'organizzazione cercata |
| 3 | `org_to_parents`, `org_to_children` | controllanti e controllate dichiarate |
| 4 | `org_to_wikidata` | identificativi incrociati, sito ufficiale |
| 5 | `org_to_officers` | chi vi ricopre o ha ricoperto un ruolo |
| 6 | `org_to_tenders`, `org_to_news` | appalti europei, articoli di stampa |

Su un dominio: `domain_to_registration`, `domain_to_certificates`,
`domain_to_archive`, `domain_to_dns`.

I passi 3 e 5 vanno lanciati sul nodo candidato giusto, non su quello di
partenza: è il candidato a portare il codice LEI o la scheda Wikidata.

I moduli che richiedono una chiave la leggono dal Vault: vedere il
[manuale](MANUALE.md#chiavi-e-vault).

## 5. Vagliare e controllare

- **Ipotesi da vagliare**, nel riquadro del caso: ogni corrispondenza per nome
  è proposta come ipotesi. Confermare o scartare, con un motivo se serve.
- **Fonti**, nel pannello di un nodo: ogni dato con la raccolta che lo
  sostiene.
- **Cronologia**, nel riquadro del caso: i fatti datati, in ordine.

## 6. Scaricare il rapporto

«Rapporto DOCX» nel riquadro del caso produce un documento Word con finalità,
metodo, cronologia, entità, fonti in nota a piè di pagina e registro delle
interrogazioni.

## Fermare e riprendere

    .\osiris.ps1 stop      # Windows
    ./osiris.sh stop       # Linux, macOS, Codespaces

I dati restano nei volumi di Docker. Per riprendere basta rilanciare lo script
di avvio.

## Se qualcosa non va

| Sintomo | Che cosa fare |
| --- | --- |
| L'interfaccia non si apre | attendere la fine della costruzione; controllare con `docker compose -f docker-compose.dev.yml ps` che i servizi siano attivi |
| «l'indagine non ha un caso» | aprire il caso nella pagina dell'indagine |
| Il modulo parte ma non restituisce nulla | leggere il log dello sketch: dice se manca una chiave, se il nodo non ha l'identificativo richiesto o se il servizio non ha risposto |
| L'assistente segnala che il modello manca | scaricarlo: vedere il [manuale](MANUALE.md#assistente-dindagine) |
| Codespaces in «recovery mode» | Rebuild Container dalla tavolozza dei comandi |

Altri casi nel [manuale](MANUALE.md#risoluzione-dei-problemi).
