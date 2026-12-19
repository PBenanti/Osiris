# Principi d'uso

Osiris è uno strumento d'indagine su fonti aperte. Questi principi dicono a
che cosa serve, che cosa esclude e come le due cose sono garantite dal
software, oltre che dichiarate.

## A che cosa serve

A verificare e documentare fatti su organizzazioni, infrastruttura digitale,
documenti e reti informative: chi controlla una società, chi la amministra,
quali appalti ha ottenuto, che cosa c'è dietro un dominio, che cosa dice un
documento e da dove viene.

## Che cosa esclude

Osiris non costruisce profili di persone private. Sono fuori dal perimetro:

- indirizzi di residenza, recapiti e account personali;
- familiari e relazioni private di chi non ricopre a sua volta una carica;
- salute, orientamento, convinzioni, vita privata;
- credenziali, dati provenienti da violazioni, tracce social incrociate;
- la localizzazione di una persona. La geolocalizzazione serve solo a
  verificare il luogo di un evento o di un materiale pubblicato.

Una persona fisica entra in un caso solo per la carica che ricopre presso un
ente indagato: amministratore, titolare effettivo dichiarato, eletto,
firmatario, autore. Di lei si registrano nome, ruolo e periodo.

L'uso personale dello strumento non cambia questo perimetro.

## Come il software lo garantisce

| Principio | Meccanismo |
| --- | --- |
| Finalità dichiarata | nessun modulo parte senza un caso aperto, con finalità e scadenza |
| Limitazione della conservazione | a scadenza dati, fonti e copie vengono cancellati |
| Tracciabilità | ogni interrogazione va in un registro concatenato per hash |
| Esattezza | ogni fatto ha una fonte archiviata; fatti, inferenze e ipotesi restano distinti |
| Nessuna identificazione automatica | una somiglianza di nome è un'ipotesi da vagliare, mai un fatto |
| Minimizzazione | i tipi per le persone non hanno campi anagrafici; i dati personali esposti dalle fonti non vengono letti |
| Riservatezza | l'assistente gira su un modello locale; le chiavi non entrano nelle copie archiviate |

I moduli di Flowsint che cercavano username, account social, numeri di
telefono, credenziali e dati da violazioni sono stati rimossi.

## Eccezione dichiarata

Tre moduli ereditati restano attivi pur essendo fuori da questo perimetro:
`domain_to_history`, `domain_to_whois_history` ed `email_to_domains`. Lavorano
sullo storico delle registrazioni dei domini e possono restituire nomi e
recapiti di intestatari, che possono essere persone fisiche. Sono marcati
`[FUORI PERIMETRO]` nella descrizione e nel log di ogni esecuzione. Le
garanzie di minimizzazione descritte sopra non valgono per ciò che
restituiscono: chi li lancia ne valuta la necessità rispetto alla finalità
del caso.

## Come si interrogano le fonti

Solo attraverso interfacce ufficiali e programmi per ricercatori, nel rispetto
delle condizioni e delle licenze dei dati. Se un servizio rifiuta l'accesso
automatico, il blocco non viene aggirato. I moduli che agiscono su sistemi
altrui in modo attivo (scansione delle porte) vanno usati solo dove si ha
titolo.

## Usi vietati

Osiris non deve essere usato per sorvegliare, molestare, esporre o ricattare
persone, per accedere senza autorizzazione a sistemi o dati, per
disinformazione, o per qualunque attività contraria ai diritti fondamentali.
L'elenco non è esaustivo.

## Responsabilità

Chi usa Osiris risponde dell'uso che ne fa e del rispetto delle leggi
applicabili, a partire dalla normativa sulla protezione dei dati personali.
Un'indagine che tocca dati personali richiede una base giuridica che lo
strumento non fornisce.

## Origine

Osiris deriva da Flowsint, i cui principi d'uso richiamano la
[Hippocratic License](https://firstdonoharm.dev/): il software non deve essere
usato in modi che violano i diritti umani fondamentali. Osiris li mantiene e
li restringe come descritto sopra. Il codice è distribuito con licenza
Apache 2.0, «così com'è» e senza garanzie.
