# Piano — Backend PostgreSQL per prenotazioni pubbliche (MVP Private Barber Manager)

Intervento descritto in `doc/ai-prompt/06-mvp-webapp/01-analisi.md`.

Obiettivo: nuova revisione Alembic (dipendente da `202611280004_create_appointments`)
che crea lo schema `api` con le funzioni RPC per le prenotazioni pubbliche,
configura i privilegi (solo `service_role`) e non tocca le migrazioni esistenti,
i servizi CRUD, la UI Streamlit né `RemoteSession`.

## Verifiche preliminari (riepilogo)

- Revisioni Alembic esistenti: `202611280001_create_clients` → `202611280002_create_services` → `202611280003_create_collaborator` → `202611280004_create_appointments`. La nuova revisione avrà `down_revision = "202611280004_create_appointments"`.
- `migrations/env.py`: per PostgreSQL usa `version_table_schema = "barber_app"` e `version_table = "alembic_version"` → version table `barber_app.alembic_version`. Invariato.
- Tabelle (schema `barber_app`): `clients(id, name varchar(100), phone varchar(20), email varchar(120) NULL)`, `services(id, name varchar(100), duration_minutes int NOT NULL, price float NOT NULL)`, `collaborators(id, name varchar(100), role varchar(50), availability int NOT NULL, start_time time, end_time time, work_days varchar NULL (JSON))`, `appointments(id, client_id, service_id, collaborator_id, date, time, notes varchar(255) NULL, status varchar(20), payment_status varchar(10), amount_paid float NULL, payment_datetime timestamp NULL, payment_method varchar(50) NULL, price float NULL, duration_minutes int NULL)` con FK verso le tabelle padre.
- Stati appuntamento: `BOOKED`, `COMPLETED`, `CANCELLED`, `NO_SHOW`. Stati pagamento: `UNPAID`, `PAID`, `REFUNDED`.
- Conflitto gestionale (`services/appointment_service.py`): solo gli appunti `BOOKED` bloccano; durata esistente = `duration_minutes` dell'appuntamento se non NULL, altrimenti durata del servizio associato, fallback 60 min; intervalli semiaperti `[start, end)`.
- `work_days`: JSON con nomi italiani (case-insensitive) o indici 0-6 (Python weekday). Valori non validi: comportamento definito (vedi decisioni).
- Nessuna normalizzazione telefono/nome nei servizi esistenti (nessuna modifica consentita ai servizi).

## Decisioni (da confermare)

1. `work_days` NULL → nessuna restrizione di giorni; JSON non valido/non lista → il collaboratore non ha giorni lavorativi (fail closed). Da confermare con il barbiere.
2. Ricerca cliente per prenotazione pubblica: riuso solo se un unico cliente corrisponde sia al nome normalizzato (lowercase + collapse spazi) sia al telefono normalizzato (rimossi spazi e separatori, lasciati cifre e `+`). Corrispondenze solo nome o solo telefono NON riusano il cliente. Da confermare.
3. `api.get_public_availability` restituisce righe `(service_id, date, collaborator_id, slot_start, slot_end)` dove `slot_start` è l'inizio di un candidato sul griglia di `slot_interval_minutes` (default 15) e `slot_end = slot_start + slot_interval_minutes`; il servizio è prenotabile se `[slot_start, slot_start + duration_minutes)` non incide su appuntamenti BOOKED e finisce entro `end_time`.
4. Le prenotazioni che superano l'orario di chiusura o la mezzanotte vengono rifiutate (eccezione).
5. Le id (colonna `id`) delle quattro tabelle interne: la migrazione verifica l'esistenza delle sequenze; se manchino, le crea e imposta il default `nextval`. Da confermare se il DB remoto ha già le sequenze.

## Task

1. Creare branch dedicato (`feature/mvp-webapp-api-backend`) — fatto.
2. Nuova revisione Alembic `202611280005_create_apifunctions` (file `migrations/versions/202611280005_create_apifunctions.py`):
   - no-op su SQLite (dialect guard);
   - `CREATE SCHEMA IF NOT EXISTS api`;
   - verifica/creazione sequenze per le id delle tabelle interne;
   - funzioni `api.get_public_services()`, `api.get_public_availability(...)`, `api.create_public_booking(...)` con `SECURITY INVOKER`, `SET search_path = ''`, oggetti sempre qualificati;
   - revoca privilegi anon/authenticated/PUBLIC su schema e funzioni; grant EXECUTE a `service_role` solo;
   - grant su tabelle/sequenze a `service_role` (SELECT su tutte e INSERT su clients/appointments; USAGE+SELECT sulle sequenze);
   - downgrade sicuro (funzioni rimosse, revoche, schema `api` rimosso solo se vuoto).
3. Test strutturali (SQLite eseguibile): catena revisioni, dialect guard, definizione delle 3 funzioni, presenza di `SECURITY INVOKER` e `search_path`, nessuna modifica alle 4 revisioni esistenti.
4. Test PostgreSQL di integrazione (skip se nessun DSN/Postgres): recupero servizi, servizio inesistente, collaboratore inattivo, giorno non lavorativo, orario fuori turno, slot disponibile, conflitto BOOKED, nessun conflitto CANCELLED, durate, creazione/riuso cliente, creazione appuntamento con stati e snapshot, concorrenza (stesso slot → una sola), collaboratori diversi (nessun blocco), privilegi (anon/authenticated non possono invocare né leggere tabelle; service_role può).
5. Documentazione tecnica: funzioni, parametri, formato risposte, modello permessi, ruolo della futura Edge Function, configurazione manuale Exposed Schemas, test effettuati, limiti.
6. Verifica: suite esistente (SQLite) + test strutturali + SQL eseguito su PostgreSQL (se disponibile).

## File

- `migrations/versions/202611280005_create_apifunctions.py` (nuovo)
- `tests/test_api_functions_migration.py` (nuovo)
- `tests/test_api_public_functions_postgres.py` (nuovo, skip se Postgres assente)
- `doc/functional/api-public-booking-backend.md` (nuovo, documento tecnico)
- `docs/superpowers/plans/2026-12-09-mvp-webapp-api-backend.md` (questo piano)

## Stato

- [x] Branch dedicato (`feature/mvp-webapp-api-backend`)
- [x] Nuova revisione Alembic `202611280005_create_apifunctions`
  (`migrations/versions/202611280005_create_apifunctions.py`)
- [x] Test strutturali (`tests/test_api_functions_migration.py`)
- [x] Test PostgreSQL di integrazione (`tests/test_api_public_functions_postgres.py`, saltati senza DSN)
- [x] Documentazione tecnica (`doc/functional/api-public-booking-backend.md`)
- [x] Suite esistente aggiornata (head revision asserito = `202611280005_create_apifunctions`)
- [x] Validazione SQL con PGlite (fuori dal repo)
