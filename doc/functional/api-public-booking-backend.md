# Backend PostgreSQL per prenotazioni pubbliche (MVP Private Barber Manager)

Intervento descritto in `doc/ai-prompt/06-mvp-webapp/01-analisi.md`.
Questa pagina documenta il risultato del primo intervento di backend per la futura web app di prenotazione clienti.

## 1. Oggetto

Nuova revisione Alembic: `202611280005_create_apifunctions` (dipende da `202611280004_create_appointments`).
La revisione è **PostgreSQL-only**: su SQLite è un no-op (nessuna statement eseguita).

Lo schema interno `barber_app` (tabelle esistenti) non viene modificato, se non per la
creazione delle sequenze di id (vedi §5).

Lo schema `api` contiene esclusivamente le funzioni RPC per la prenotazione pubblica.

## 2. Funzioni disponibili (schema `api`)

### 2.1 `api.get_public_services()`

Nessun parametro. Restituisce solo i dati pubblici dei servizi.

Risultato (columns): `id`, `name`, `duration_minutes`, `price`.

Tutti i servizi presenti in `barber_app.services` sono considerati pubblici (il modello
non distingue servizi prenotabili online; nessuna modifica al modello è stata fatta).

### 2.2 `api.get_public_availability(p_service_id, p_date, p_collaborator_id DEFAULT NULL, p_slot_interval_minutes DEFAULT 15)`

Parametri:
- `p_service_id integer` (obbligatorio): deve esistere in `barber_app.services`;
- `p_date date` (obbligatorio): data di riferimento;
- `p_collaborator_id integer` (opzionale): se specificato deve esistere e essere attivo (`availability = 1`);
- `p_slot_interval_minutes integer` (default 15, deve essere > 0).

Risultato (columns): `service_id`, `date`, `collaborator_id`, `slot_start`, `slot_end`.

Ogni riga rappresenta un "slot" di granularità `p_slot_interval_minutes`: `slot_start`
è un punto candidato (parte da `start_time` del collaboratore, passo `p_slot_interval_minutes`)
e `slot_end = slot_start + p_slot_interval_minutes`.

Un candidato è restituito solo se:
- il servizio esiste e la sua durata è valida (> 0);
- il giorno `p_date` è un giorno di lavoro per il collaboratore;
- l'intervallo `[slot_start, slot_start + durata_servizio)` rientra nel turno
  (`slot_start >= start_time` e `slot_start + durata_servizio <= end_time`);
- nessun appuntamento con stato `BOOKED` del collaboratore nella data sovrappone
  l'intervallo `[slot_start, slot_start + durata_servizio)`.

Solo gli appuntamenti `BOOKED` occupano uno slot; `CANCELLED`, `COMPLETED`, `NO_SHOW`
non occupano. Le sovrapposizioni usano la durata memorizzata sull'appuntamento
esistente (`duration_minutes`), con fallback alla durata del servizio associato e,
se ancora nulla, a 60 minuti. Gli intervalli sono semiaperti `[inizio, fine)`.

`work_days` del collaboratore può contenere nomi italiani dei giorni (confronto
case-insensitive) oppure indici numerici 0-6 (Python weekday). Valori non validi
(JSON non valido o non lista) comportano che il collaboratore non abbia giorni di lavoro.

### 2.3 `api.create_public_booking(p_client_name, p_client_phone, p_client_email, p_service_id, p_collaborator_id, p_date, p_time)`

Parametri (in ordine; `p_client_email` è obbligatorio come parametro ma può essere `NULL`):
- `p_client_name text`: non può essere vuoto;
- `p_client_phone text`: non può essere vuoto;
- `p_client_email text`: opzionale (NULL o stringa vuota → NULL);
- `p_service_id integer`, `p_collaborator_id integer`, `p_date date`, `p_time time`.

Il flusso è una transazione atomica che: valida gli input; verifica servizio,
collaboratore attivo, giorno lavorativo, orario di lavoro (il servizio deve rientrare
nel turno; niente crossing della mezzanotte); acquisce
`pg_advisory_xact_lock(collaborator_id, giorni_da_epoch)` (lock specifico per
collaboratore e data, nessun lock globale); verifica le sovrapposizioni con gli
appuntamenti BOOKED; risolve/crea il cliente; inserisce l'appuntamento e restituisce
la conferma.

Il nuovo appuntamento ha: `status = 'BOOKED'`, `payment_status = 'UNPAID'`,
`amount_paid = NULL`, `price = prezzo attuale del servizio`,
`duration_minutes = durata attuale del servizio`. Prezzo e durata non vengono accettati
dal client (non sono parametri della funzione).

Risoluzione cliente: il cliente viene riusato **solo** se un unico cliente corrisponde
sia al nome normalizzato (lowercase, spazi collassati) sia al telefono normalizzato
(rimossi spazi e separatori, lasciati cifre e `+`). Corrispondenze solo per il
telefono o solo per il nome NON riusano il cliente: viene creato un nuovo cliente.
Non esiste un vincolo univoco su `phone`.

Conferma (columns): `esito` (sempre `'ok'`), `data`, `ora`, `nome_servizio`, `nome_collaboratore`.
Non viene mai restituito alcun dato del cliente né id interni.

## 3. Modello dei permessi

- `service_role` (creata se mancante): unico ruolo che può eseguire le funzioni
  `api.*` (`GRANT EXECUTE`).
- `anon` e `authenticated`: revocati su schema `api`, sulle funzioni e sulle tabelle
  interne (`REVOKE ... FROM PUBLIC, anon, authenticated`).
- `service_role` riceve:
  - `USAGE` sullo schema `barber_app` (necessario per raggiungere le tabelle);
  - `SELECT` su `clients`, `services`, `collaborators`, `appointments`;
  - `INSERT` su `clients` e `appointments`;
  - `USAGE, SELECT` sulle sequenze degli id (`clients_id_seq`, `services_id_seq`,
    `collaborators_id_seq`, `appointments_id_seq`).
- Le tabelle interne non concedono accesso a `anon`/`authenticated`/PUBLIC.
- Le funzioni sono `SECURITY INVOKER` con `SET search_path = ''`; tutti gli oggetti
  sono sempre qualificati con lo schema (`barber_app.x`, `api.f`).
- Nessuna funzione usa `SECURITY DEFINER` e nessun SQL dinamico è costruito da input
  del cliente.

Note: il ruolo `service_role` è quello Supabase; la migrazione lo crea se non esiste.

## 4. Configurazione manuale degli Exposed Schemas (Supabase)

Lo schema `api` va aggiunto **manualmente** alla lista "Exposed Schemas" nelle impostazioni
API di Supabase (Project → Settings → API). Senza questa configurazione la Data API
non espone lo schema `api` e quindi le funzioni RPC non sarebbero invocabili dalla
futura Edge Function.

Lo schema `barber_app` **non** va esposto: le tabelle interne restano private.

Anche in questo caso non va concedere alcun privilegio a `anon` o `authenticated`:
le funzioni sono invocabili solo con la chiave `service_role` (conservata esclusivamente
nei segreti server-side).

## 5. Sequenze

Nella base (Supabase) le tabelle interne hanno già le sequenze degli id (create via
SQLAlchemy). La migrazione verifica l'esistenza di `pg_get_serial_sequence(..., 'id')`
per ciascuna tabella; se mancano, ne crea una (`barber_app.<tab>_id_seq`) e imposta
il default `nextval`. Il downgrade lascia le sequenze (non le elimina).

## 6. Test effettuati

In questo ambiente non è disponibile un PostgreSQL server. Sono stati quindi
eseguiti:

- la suite esistente (pytest) su SQLite: tutti i test passano (aggiornati i test che
  si assertono l'ultima revisione: ora `202611280005_create_apifunctions`);
- nuovi test strutturali (`tests/test_api_functions_migration.py`): catena revisioni,
  dialect guard, presenza delle 3 funzioni, `SECURITY INVOKER`, `search_path`, modello
  di privilegi, nessun `DROP TABLE` nel downgrade, nessun oggetto `api` nell'output
  offline di Alembic su SQLite;
- validazione SQL con PGlite (PostgreSQL WASM, eseguita fuori dal repo): applicazione
  della migrazione, funzioni create, controlli di disponibilità/conflitto, creazione
  prenotazione, riuso/creazione cliente, `work_days` (nomi, indici, JSON non valido),
  privilegi a `anon`/`authenticated`/`service_role`.

Non eseguiti (per mancanza di PostgreSQL nel ambiente): i test di integrazione in
`tests/test_api_public_functions_postgres.py` (richiedono `BARBER_TEST_POSTGRES_DSN`
e psycopg2). Da eseguire su un ambiente con PostgreSQL.

I test di concorrenza (due richieste concorrenti sullo stesso slot: una sola deve
riuscire; due prenotazioni contemporanee su collaboratori diversi non si bloccano) sono
previsti nella suite PostgreSQL.

## 7. Limiti e decisioni da confermare

1. `work_days` NULL → nessuna restrizione di giorni; JSON non valido/non lista → il
   collaboratore non ha giorni di lavoro (fail closed). Da confermare con il barbiere
   (il gestionale usa Mon-Fri come default).
2. Il riuso del cliente richiede corrispondenza sia del nome che del telefono normalizzati.
3. Le prenotazioni che superano l'orario di chiusura o la mezzanotte vengono rifiutate.
4. Il formato di risposta di `api.get_public_availability` espone il "slot" di
   granularità `p_slot_interval_minutes`; il servizio è prenotabile se
   `[slot_start, slot_start + durata_servizio)` è libero.
5. Il downgrade lascia le sequenze degli id (non le elimina).
