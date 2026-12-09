Implementazione backend PostgreSQL per prenotazioni pubbliche – MVP Private Barber Manager

Contesto

Repository: "LukeBolide92/local-barber-app"

Branch di lavoro: "master" come riferimento. Non modificare direttamente "master": lavora su un branch dedicato.

Il progetto dispone già di:

- Gestionale desktop realizzato con Python e Streamlit.
- Database SQLite locale oppure Supabase PostgreSQL remoto.
- Quattro tabelle PostgreSQL nello schema "barber_app":
  - "clients"
  - "services"
  - "collaborators"
  - "appointments"
- Migrazioni Alembic esistenti, già verificate.

L'obiettivo è preparare il backend PostgreSQL per una futura web app pubblica di prenotazione clienti.

Il primo rilascio riguarda un solo barbiere/progetto Supabase. L'architettura dovrà però evitare scelte che rendano impossibile una futura evoluzione multi-barbiere.

OBIETTIVO DI QUESTO INTERVENTO

Realizzare una nuova migrazione Alembic che aggiunga le funzioni PostgreSQL necessarie alla prenotazione pubblica.

In questo intervento NON realizzare:

- frontend web;
- Edge Function;
- autenticazione clienti;
- sistema multi-tenant;
- modifiche all'interfaccia Streamlit;
- migrazione dell'attuale RemoteSession alla Data API.

L'intervento deve essere limitato al database e ai relativi test/documenti.

1. Analisi preliminare obbligatoria

Prima di modificare il codice:

1. Rileggi i modelli, le quattro migrazioni esistenti e "migrations/env.py".
2. Rileggi:
   - "services/appointment_service.py"
   - "services/client_service.py"
   - "services/collaborator_service.py"
   - "services/service.py"
   - "db/database.py"
   - "services/supabase_bootstrap_service.py"
   - "doc/functional/analisi-architetturale-revisione.md"
3. Verifica esattamente i nomi delle colonne, i tipi PostgreSQL, i valori degli stati e il comportamento attuale.
4. Verifica come viene generato SQL offline da Alembic e come viene applicato attraverso il bootstrap Supabase.

Non basarti su documentazione architetturale quando il codice effettivo è diverso.

Non modificare le migrazioni già esistenti.

La nuova revisione deve dipendere esattamente da:

"202611280004_create_appointments"

Verifica il valore effettivo di "revision" e "down_revision", non il solo commento iniziale dei file.

2. Architettura di sicurezza richiesta

Adottare due schemi separati:

- "barber_app": contiene le tabelle interne già esistenti.
- "api": contiene esclusivamente le funzioni RPC necessarie alla futura Edge Function.

Non esporre lo schema "barber_app" alla Data API.

Le funzioni nello schema "api" devono essere utilizzabili esclusivamente dal ruolo PostgreSQL "service_role".

Requisiti:

- Funzioni "SECURITY INVOKER".
- Nessun accesso diretto di "anon" o "authenticated" alle funzioni di prenotazione.
- Revocare esplicitamente i privilegi non necessari.
- Concedere a "service_role" soltanto i privilegi sulle tabelle e sequenze strettamente necessari.
- Non concedere accesso pubblico alle tabelle "clients" e "appointments".
- Non restituire record completi delle tabelle interne.
- Nessuna chiave "service_role" nel codice frontend.
- Nessuna credenziale amministrativa o PAT nelle funzioni SQL.

Se necessario, utilizzare "search_path = ''" e qualificare esplicitamente tutti gli oggetti con il relativo schema.

Non usare SQL dinamico costruito a partire da input del cliente.

Non usare "SECURITY DEFINER" come scorciatoia per superare i permessi.

Documentare la necessità di aggiungere manualmente "api" agli Exposed Schemas nelle impostazioni API Supabase. Non concedere automaticamente privilegi ad "anon" o "authenticated" per compensare questa configurazione.

La futura Edge Function utilizzerà il client Supabase configurato con la chiave "service_role" conservata esclusivamente nei segreti server-side.

3. Funzioni da implementare

A. api.get_public_services

Deve restituire esclusivamente:

- id;
- nome;
- durata in minuti;
- prezzo.

Il modello Service attuale non dispone di un campo che distingua i servizi prenotabili online.

Per questo MVP considera pubblici tutti i servizi presenti.

Non aggiungere nuove colonne o modificare il modello Service senza una motivazione documentata e una proposta separata.

B. api.get_public_availability

Deve restituire gli orari disponibili per un servizio e una data.

Parametri da valutare:

- service_id;
- date;
- collaborator_id opzionale;
- intervallo di generazione degli slot.

La funzione deve:

- verificare che il servizio esista;
- considerare soltanto collaboratori attivi;
- rispettare start_time ed end_time;
- rispettare work_days;
- considerare la durata effettiva del servizio;
- escludere gli orari che si sovrappongono ad appuntamenti BOOKED;
- considerare soltanto gli appuntamenti BOOKED come occupanti uno slot;
- non restituire dati personali dei clienti né dettagli degli appuntamenti esistenti.

Il formato di risposta deve essere semplice da consumare dalla futura web app.

Proposta iniziale: granularità degli slot di 15 minuti, configurabile tramite parametro.

Verifica la compatibilità con il comportamento del gestionale, che interpreta work_days sia come nomi italiani dei giorni sia come indici numerici 0-6.

Non ignorare silenziosamente valori JSON non validi: definisci un comportamento sicuro e documentalo.

Non introdurre pause, ferie o eccezioni non presenti nel modello attuale.

C. api.create_public_booking

Deve ricevere:

- nome cliente;
- telefono;
- email facoltativa;
- service_id;
- collaborator_id;
- data;
- ora.

Deve eseguire in un'unica transazione:

1. Validazione degli input.
2. Verifica dell'esistenza del servizio.
3. Verifica che il collaboratore sia attivo.
4. Verifica del giorno lavorativo.
5. Verifica degli orari di lavoro.
6. Recupero di durata e prezzo direttamente dal servizio.
7. Acquisizione di un lock PostgreSQL per collaboratore e data.
8. Nuovo controllo delle sovrapposizioni.
9. Creazione o associazione del cliente.
10. Inserimento dell'appuntamento.
11. Restituzione della conferma.

Il lock deve essere specifico per collaboratore e giornata, ad esempio tramite "pg_advisory_xact_lock" con chiave deterministica.

Non usare un lock globale.

Il controllo delle sovrapposizioni deve essere equivalente a quello del gestionale:

- soltanto appuntamenti BOOKED bloccano uno slot;
- usare la durata memorizzata sull'appuntamento esistente;
- se la durata memorizzata è NULL, usare la durata del servizio;
- se anche il servizio non è disponibile, applicare il fallback a 60 minuti previsto dal codice attuale;
- usare intervalli semiaperti [inizio, fine), così due appuntamenti consecutivi possono iniziare esattamente quando termina il precedente.

La nuova prenotazione deve avere:

- status = BOOKED;
- payment_status = UNPAID;
- price = prezzo attuale del servizio;
- duration_minutes = durata attuale del servizio;
- amount_paid nullo.

Non accettare prezzo o durata inviati dal browser.

Rifiutare servizi o collaboratori inesistenti e prenotazioni non valide.

Gestire correttamente gli appuntamenti che superano l'orario di chiusura o la mezzanotte.

4. Gestione dei clienti

La tabella clients non ha un vincolo univoco sul telefono.

Non introdurre un vincolo univoco globale sul telefono.

Non associare automaticamente un cliente usando soltanto il numero di telefono.

Progettare una strategia che:

- normalizzi il numero telefonico per il confronto;
- confronti anche il nome normalizzato;
- riutilizzi un cliente esistente soltanto quando la corrispondenza è sufficientemente certa;
- crei un nuovo cliente quando non esiste una corrispondenza certa;
- non restituisca mai informazioni sui clienti trovati.

Non modificare il comportamento del servizio client_service esistente.

Documentare eventuali limiti nella gestione di clienti duplicati.

5. Risposta della prenotazione

La funzione non deve restituire "SETOF barber_app.appointments" né un record completo.

Restituire soltanto una conferma minimale, contenente le informazioni strettamente necessarie alla schermata finale, ad esempio:

- esito;
- data;
- ora;
- nome del servizio;
- nome del collaboratore.

Non restituire:

- client_id;
- telefono;
- email;
- identificativi interni degli appuntamenti;
- dati di altri clienti.

Non introdurre un sistema di cancellazione o token di gestione prenotazione in questo intervento.

6. Migrazione Alembic

Creare una nuova revisione successiva alla migrazione degli appuntamenti.

La migrazione deve:

- creare lo schema "api" se necessario;
- creare le funzioni;
- configurare i privilegi;
- essere compatibile con PostgreSQL;
- non interferire con SQLite;
- avere un downgrade sicuro e coerente.

Non modificare le quattro migrazioni precedenti.

Attenzione: "migrations/env.py" utilizza "barber_app.alembic_version" per PostgreSQL. Mantieni questa impostazione.

Non eliminare uno schema preesistente durante il downgrade se contiene oggetti non creati da questa migrazione.

7. Test obbligatori

Aggiungere test per verificare almeno:

- recupero dei servizi;
- servizio inesistente;
- collaboratore inattivo;
- giorno non lavorativo;
- orario fuori turno;
- slot disponibile;
- conflitto con appuntamento BOOKED;
- nessun conflitto con appuntamento CANCELLED;
- corretta gestione delle durate;
- creazione del cliente;
- riutilizzo sicuro di un cliente esistente;
- creazione dell'appuntamento con stati e snapshot corretti;
- due richieste concorrenti sullo stesso slot: una sola deve riuscire;
- due prenotazioni contemporanee su collaboratori diversi: non devono bloccarsi inutilmente;
- privilegi: anon e authenticated non devono poter invocare le funzioni;
- service_role deve poterle invocare;
- anon e authenticated non devono poter leggere direttamente le tabelle interne.

Se l'ambiente di test non dispone di un PostgreSQL/Supabase reale, separa chiaramente i test eseguibili da quelli d'integrazione e documenta come eseguirli.

Non dichiarare superato un test che non è stato effettivamente eseguito.

8. Documentazione

Aggiornare o creare un documento tecnico breve che descriva:

- funzioni disponibili;
- parametri e formato delle risposte;
- modello dei permessi;
- ruolo della futura Edge Function;
- configurazione manuale degli Exposed Schemas;
- test effettuati;
- limiti ancora presenti.

Non riscrivere l'intera analisi architetturale.

9. Vincoli assoluti

- Non modificare il codice Streamlit.
- Non modificare "RemoteSession".
- Non modificare i servizi CRUD esistenti.
- Non cambiare le quattro migrazioni già presenti.
- Non introdurre dipendenze Python non necessarie.
- Non implementare frontend o Edge Function.
- Non eseguire migrazioni sul progetto Supabase reale.
- Non effettuare commit o push senza autorizzazione.

10. Consegna

Prima di iniziare, restituisci un breve riepilogo delle verifiche preliminari.

Poi implementa soltanto quanto richiesto.

Alla fine consegna:

1. elenco dei file creati/modificati;
2. descrizione delle funzioni SQL;
3. spiegazione dei privilegi;
4. risultati dei test realmente eseguiti;
5. eventuali test non eseguibili;
6. eventuali decisioni ancora da confermare;
7. istruzioni per applicare la migrazione in sicurezza in un ambiente di test.

Se durante l'analisi trovi un problema che rende insicura o incompatibile questa soluzione, fermati e spiegalo prima di introdurre workaround non autorizzati. 
