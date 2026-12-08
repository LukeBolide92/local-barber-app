# Remote Query Engine — Design

> Data: 2026-12-02 · Progetto: Private Barber Manager (`local-barber-app`)

**Goal:** introdurre un engine di query che, in modalità locale, continui a usare SQLAlchemy/SQLite esattamente come oggi e, in modalità remota, esegua le stesse operazioni tramite Supabase Management API usando il PAT già salvato nel vault, senza modificare i servizi applicativi.

**Approccio scelto:** facciata `RemoteSession` con interfaccia compatibile con il sottoinsieme di `sqlalchemy.orm.Session` usato dal progetto (approccio B tra quelli valutati).

---

## 1. Stato attuale verificato

- `db/database.py` crea l'engine SQLite (`BARBER_DB_PATH` o `data/barber.db`), `SessionLocal`, `get_session()` (context manager con commit/rollback) e `get_db_session()`.
- Tutto l'accesso dati passa dai servizi in `services/`: `select()`, `func`, `joinedload`, `session.get/add/delete/commit/refresh/query(count)`. Le pagine Streamlit aprono solo `get_session()` e chiamano i servizi.
- `services/database_mode_service.py` legge/scrive `data/database_mode.json` con `local`/`remote`. `app.py` usa la modalità solo per la navigazione: tutte le pagine continuano a usare SQLite.
- `services/supabase_credential_service.py` salva il PAT nel Windows Credential Manager tramite `keyring`; `data/supabase_credential_registry.json` contiene solo i project ref. Non esiste una publishable/anon key salvata.
- `services/supabase_bootstrap_service.py` usa già `POST https://api.supabase.com/v1/projects/{ref}/database/query` con il PAT per le migrazioni, creando lo schema `barber_app`.
- Le migrazioni Alembic usano tabelle senza schema esplicito; lo schema remoto è `barber_app`.

## 2. Requisiti e decisioni confermate

1. Canale remoto: **Management API + PAT salvato** (`read_pat`/`list_saved_project_refs`). Non viene introdotta alcuna nuova credenziale.
2. Copertura: **equivalenza completa** con la modalità locale (CRUD, pagamenti/rimborsi, conflitti, dashboard/incassi). I servizi devono girare invariati.
3. Transazioni: **atomicità equivalente** al locale; le scritture vengono bufferizzate e inviate come un unico blocco `BEGIN; …; COMMIT;`.
4. Cambio modalità: **nessuna copia/sync** dei dati; il DB locale resta intatto e inutilizzato in remoto.
5. Credenziali mancanti/scadute: **fail fast**, errore chiaro e invito ad aggiornare le impostazioni; **nessun fallback a SQLite**.

Il precedente `doc/prompt-supabase.md` indicava di non usare il PAT per le operazioni ordinarie e di prevedere REST API con publishable key. Questa scelta è stata rivista esplicitamente dall'utente: per questa fase il PAT è usato anche per le query operative; l'astrazione introduce un solo client HTTP, sostituibile in futuro senza toccare i servizi.

## 3. Architettura e componenti

### 3.1 `services/supabase_query_service.py` (nuovo)

Client HTTP delle query operative, indipendente dalla UI.

- Risolve il progetto remoto: ultimo ref da `list_saved_project_refs()` oppure ref passato esplicitamente; PAT letto con `read_pat(project_ref)`.
- Invia `POST https://api.supabase.com/v1/projects/{ref}/database/query` con header `Authorization: Bearer <PAT>` e body `{"query": sql}`.
- Parsea la risposta (`rows` oppure lista, come già fatto nel bootstrap).
- Solleva `SupabaseQueryError` (e `SupabaseCredentialsError` per PAT assente) con messaggi redacti tramite `redact_secrets`/`mask_token`; il PAT non finisce mai in URL, query string, log o eccezioni.
- Mantiene `verify=False` come il bootstrap esistente (proxy/firewall aziendali).
- Espone un metodo single `execute_sql(sql: str) -> list[dict]`, facile da sostituire con un altro backend.

### 3.2 `db/remote_session.py` (nuovo)

Facciata con la sotto-interfaccia di `Session` effettivamente usata:

- `execute(stmt)`, `get(model, pk)`, `add(obj)`, `delete(obj)`, `commit()`, `rollback()`, `refresh(obj)`, `close()`, protocollo context manager.
- Compat `query(func.count(...)).filter(...).scalar()` per i conteggi in `appointment_service` e `revenue_service`.
- Compila gli statement SQLAlchemy Core con dialetto PostgreSQL e tabelle qualificate sullo schema `barber_app`, senza modificare i modelli ORM. I bind vengono letteralizzati in modo sicuro tramite SQLAlchemy.
- Converte le righe JSON in istanze dei modelli esistenti e nei tipi Python attesi (`date`, `time`, `datetime`, `float`, `int`).
- Popola le relazioni `client`/`service`/`collaborator` degli appuntamenti con prefetch batch (`WHERE id IN (...)`) anziché compilare gli alias di `joinedload`: il codice esistente continua a leggere `appt.service.price`, `appt.client.name`, ecc.
- Tiene uno snapshot degli oggetti caricati per calcolare solo le colonne modificate al momento del commit.
- Bufferizza `INSERT`/`UPDATE`/`DELETE`. Per gli insert richiede prima un `nextval(...)` in modo che l'oggetto abbia l'id subito dopo il commit senza dipendere dal formato dei `RETURNING` dell'API; eventuali buchi nella numerazione sono accettabili.
- Al `commit()` invia un unico SQL `BEGIN; …; COMMIT;`. Al `rollback()` scarta il buffer e, se era iniziata una transazione, invia `ROLLBACK`.

### 3.3 `db/database.py` (modificato)

- `get_session(session_factory=None)` diventa un dispatcher:
  - `local` o modalità non ancora decisa → `SessionLocal()` attuale, con commit/rollback/logging invariati;
  - `remote` → `RemoteSession(query_service=...)`.
- `engine`, `DB_PATH`, `init_db()` e `_add_payment_columns_if_missing()` restano invariati per il locale e per i test che iniettano `session_factory`.

### 3.4 `app.py` (modificato)

- In modalità remota non chiama più `init_db()`: la migrazione remota resta quella già eseguita in `app_pages/7_Impostazioni.py` tramite `run_remote_migration_via_management_api`.
- In locale il comportamento resta identico.

### 3.5 `app_pages/7_Impostazioni.py` (modificato)

- Quando la modalità è `remote`, la tab “Database locale” mostra un messaggio informativo e disabilita statistiche/backup/restore, perché sono operazioni specifiche del file SQLite.

## 4. Flusso dati

**Lettura**: il servizio chiama `session.execute(select(...))` come oggi → `RemoteSession` compila in SQL Postgres su `barber_app` → client HTTP invia la query → righe JSON convertite in modelli → oggetto risultato con `.scalars().all()`, `.scalar_one_or_none()`, `.all()`, `.scalar()`. `get()` e `query(count)` seguono lo stesso percorso. Le relazioni degli appuntamenti vengono popolate con prefetch batch.

**Scrittura**: `add`/`delete`/modifiche vengono registrati → al `commit()` si calcolano le differenze, si invia un unico blocco transazionale → gli id degli insert sono già noti grazie a `nextval`. Dopo il commit, `refresh()` rilegge la riga. Non ci sono lock di riga tra chiamate HTTP distinte: l'applicazione è mono-utente e le operazioni atomiche dei servizi restano atomiche dentro il singolo batch.

## 5. Gestione errori

- PAT assente: `SupabaseCredentialsError` prima di qualsiasi chiamata, messaggio “Credenziali Supabase mancanti/scadute, aggiornale in Impostazioni”. Nessun fallback.
- 401/403: token scaduto o non autorizzato; 404: progetto non trovato; 5xx/timeout/network: errore esplicito, senza retry automatico.
- Tutti i messaggi e i log sono redacti; il PAT viaggia solo nell'header HTTPS.

## 6. Test

- Regressione locale: suite esistente invariata (~70 test), inclusi i test con `session_factory` in `get_session`.
- Nuovi test con client HTTP fake:
  - URL/header/body corretti e assenza del PAT in URL, log ed eccezioni; redaction su 401/500.
  - SQL generato sullo schema `barber_app` con bind letterali escape-ati.
  - Idratazione dei tipi e prefetch delle relazioni degli appuntamenti.
  - Buffer scritture: `commit()` invia un solo blocco `BEGIN; …; COMMIT;`, `rollback()` non invia scritture.
  - Smoke test dei servizi reali (`client_service`, `service`, `collaborator_service`, `appointment_service`, `payment_service`, `revenue_service`) con `RemoteSession`, senza modificarli.
  - `app.py` non chiama `init_db()` in remoto; tab locale disabilitata in remoto.

## 7. Escluso dallo scope

- Copia/sincronizzazione dei dati tra locale e remoto.
- PostgREST, publishable key, RLS, service role.
- Backup/restore del database remoto.
- Modifiche a modelli, migrazioni o regole di business.
- Connessione Postgres diretta.

## 8. Rischi e mitigazioni

- La Management API potrebbe non restituire righe per ogni statement di un batch: gli id sono assegnati con `nextval()` prima del commit e il parsing è isolato nel client HTTP.
- Lo schema remoto è `barber_app` come nel bootstrap: centralizzato in una costante, non disseminato nel codice.
- Nessun lock tra chiamate HTTP distinte: documentato e accettato per l'uso mono-utente.

## 9. Prossimo passo

Passare alla skill `writing-plans` per trasformare questo design in un piano di implementazione task-by-task.
