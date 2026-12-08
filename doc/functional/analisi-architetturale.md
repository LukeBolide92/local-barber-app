# Analisi Architetturale — Evoluzione Supabase Multi-Client

> Prodotto: `doc/functional/analisi-architetturale.md`
> Fonti: prompt `doc/ai-prompt/analisi-architetturale.md` e codice del repository `local-barber-app`.
> Scopo: dare all'altra intelligenza artificiale il quadro completo dell'attuale codice e le proposte per le fasi 2–7.
>
> Nota metodologica: l'analisi è statica (lettura del codice, grep, nessuna esecuzione di migrazioni, nessun commit, nessuna modifica di file esistenti). L'ambiente non ha accesso di rete, quindi lo stato dell'endpoint Management API per l'esecuzione di query SQL non è stata verificata online; il codice indica che tale endpoint è già utilizzato (`services/supabase_query_service.py`, `services/supabase_bootstrap_service.py`).

---

## 0. Metodo e limiti

- Tutti i file `.py`, `.ini`, migrazioni SQL/Alembic e i test sono stati esaminati.
- Ogni affermazione tecnica è accompagnata da riferimento `file:linea` quando disponibile.
- Non sono stati modificati file, creati file (tranne questo), eseguite migrazioni o fatto commit.
- Vincoli del prompt rispettati: nessuna infrastruttura cloud gestita dal sviluppatore; nessuna credenziale amministrative usata per le operazioni applicative quotidiane.

---

## 1. Architettura attuale ricostruita

### 1.1 Componenti e responsabilità

```text
app.py                      # Entry Streamlit; navigazione in base alla modalita' DB; init_db se modalita' locale
main.py                     # Wrapper per `streamlit run app.py`
db/database.py             # Base (SQLAlchemy DeclarativeBase), engine SQLite, SessionLocal,
                           # init_db() (Alembic upgrade head), _add_payment_columns_if_missing(),
                           # get_session() (dispatcher locale/remote), get_db_session()
db/remote_session.py       # RemoteSession (session compatibile), RemoteResult, _RemoteQuery,
                           # conversioni valori, mappatura tabelle con schema remoto
services/supabase_query_service.py  # SupabaseQueryService: esegue SQL via Management API
                           # (endpoint POST /v1/projects/{ref}/database/query) con PAT
services/supabase_bootstrap_service.py  # verify/analyze/apply migrations, bootstrap, run_remote_migration_via_management_api
services/supabase_credential_service.py  # store/read/delete PAT nel Credential Manager (keyring)
services/database_mode_service.py      # get_mode()/set_mode() (file data/database_mode.json)
services/service.py         # CRUD servizi
services/client_service.py  # CRUD client + search
services/collaborator_service.py  # CRUD collaboratori + serialize work_days
services/appointment_service.py  # CRUD appuntamenti, stati, conflitti/disponibilita', revenue
services/payment_service.py     # register_payment, register_refund, complete+pagamento rapido
services/revenue_service.py     # revenue per giorno/mese/periodo, top servizi, da registrare, rimborsi
services/backup_service.py      # backup/restore file SQLite (sqlite3 backup API)
models/client.py, service.py, collaborator.py, appointment.py  # ORM SQLAlchemy
app_pages/1_Dashboard.py, 2_Appuntamenti.py, 3_Clienti.py, 4_Servizi.py,
     5_Collaboratori.py, 6_Incassi.py, 7_Impostazioni.py  # UI Streamlit
migrations/env.py, migrations/versions/202611280001..4  # Alembic (4 revisioni: clients, services, collaborator, appointments)
alembic.ini
tests/                    # test unitari (locale, remoto, transazioni, bootstrap, credenziali)
```

Modalita' database: `local` (default), `remote`, o `None` (scelta da confermare nella pagina Impostazioni). La scelta è salvata in `data/database_mode.json` (`services/database_mode_service.py:25,38`).

### 1.2 Percorso completo di una richiesta dati

Tutte le pagine usano `with get_session() as session:` (es. `app_pages/3_Clienti.py:20`) e poi chiamano i servizi passando `session`. Il dispatcher `get_session()` (`db/database.py:132`) sceglie:

- se viene passato `session_factory`, usa quella factory (per i test);
- altrimenti, se `get_mode() == "remote"` costruisce un `RemoteSession` (`db/database.py:123`);
- altrimenti usa `SessionLocal()` (SQLite).

#### Esempio A — crea un cliente

UI: `app_pages/3_Clienti.py:55` → `create_client(session, name, phone, email)`.

`services/client_service.py:5` (`create_client`):
1. controlla duplicato nome (`select(Client).where(Client.name.ilike(...))` → `ValueError` se esiste);
2. crea l'istanza `Client`;
3. `session.add(client)`, `session.commit()`, `session.refresh(client)`.

In locale: il commit produce un `INSERT INTO clients` su SQLite (`engine` in `db/database.py:39`).
In remoto: il `session` è un `RemoteSession`; `add()` registra l'oggetto in `_pending` (`db/remote_session.py:194`); `commit()` genera l'`INSERT` (`db/remote_session.py:202`), assegna l'id via `nextval(pg_get_serial_sequence('barber_app.<tab>', 'id'))` e invia `INSERT ...` (con tutti i valori, incluso l'id) al server tramite `SupabaseQueryService.execute_sql`; l'oggetto mantiene i propri attributi (l'id viene assegnato dal valore del sequence).

#### Esempio B — elenca appuntamenti con join

UI: `app_pages/1_Dashboard.py:15` / `app_pages/2_Appuntamenti.py` → `get_appointments_by_date` / `get_appointments(...)` (`services/appointment_service.py:160,351`).

La query è:

```python
stmt = (
    select(Appointment)
    .options(joinedload(Appointment.client),
             joinedload(Appointment.service),
             joinedload(Appointment.collaborator))
    .order_by(Appointment.date, Appointment.time)
)
list(session.execute(stmt).scalars().all())
```

- In locale SQLAlchemy compila `LEFT OUTER JOIN` per i `joinedload` e carica le relazioni.
- In remoto, `RemoteSession.execute()` (`db/remote_session.py:159`) compila la stessa select col dialetto postgresql (`_compile`, `db/remote_session.py:48`), esegue il SQL via `SupabaseQueryService.execute_sql` e, per entità `Appointment`, carica le relazioni aggiuntive con query separate (`_load_relationships`, `db/remote_session.py:315`). I valori vengono convertiti in Python (`_convert`, `db/remote_session.py:53`).

#### Esempio C — completa un appuntamento e registra il pagamento

UI: `app_pages/2_Appuntamenti.py:152` → `complete_appointment_and_register_quick_payment` (`services/payment_service.py:48`).

Flusso:
1. `_validate_payment_for_registration`: richiede `appointment.status == COMPLETED` e `amount > 0`, e rifiuta se il pagamento è già PAID/REFUNDED;
2. imposta `status = COMPLETED`, eventuale `price` dal servizio se nullo;
3. imposta `payment_status = PAID`, `amount_paid`, `payment_datetime`, `payment_method`;
4. unico `session.commit()` → atomicità del completamento + pagamento.

In locale è una transazione su un'unica tabella (UPDATE di un'appuntamento). In remoto le modifiche dell'oggetto vengono rilevate dal confronto con lo snapshot (`_snapshot`) e diventano un unico `UPDATE ... SET` (le colonne cambiate), incluso in un blocco `BEGIN; ...; COMMIT;` (`db/remote_session.py:265`).

#### Esempio D — stato appuntamento + reset pagamento (annulla / no-show)

`cancel_appointment` (`services/appointment_service.py:267`) e `register_no_show` (`services/appointment_service.py:321`) e `update_appointment` con cambio stato (`services/appointment_service.py:221`) modificano `status` e, per transizioni lontane da `COMPLETED`, azzerano `payment_status = UNPAID`, `amount_paid = 0.0`, `payment_datetime = None`, `payment_method = None`. Tutte le colonne cambiate vengono inviate come un unico `UPDATE` in remoto.

#### Trasazioni

- Locale: `get_session()` (`db/database.py:131`) fa commit dopo il `yield` e rollback in caso di eccezione; il commit/rollback è duplicato in alcuni service (essi chiamano `session.commit()` internamente) ma è idempotente.
- Remoto: `RemoteSession` bufferizza inserimenti (`add`), aggiornamenti (differenza snapshot), cancellazioni (`delete`); `commit()` (`db/remote_session.py:240`) accumula statement `INSERT`/`UPDATE`/`DELETE` e li invia in un unico blocco `BEGIN; ...; COMMIT;` (`db/remote_session.py:265`). In caso di errore tenta `ROLLBACK` (altrimenti logga un warning) e propaga l'errore. `rollback()` ripristina gli snapshot; `refresh(obj)` ricalcola l'oggetto dal DB.

### 1.3 Modelli SQLAlchemy e schema

Modelli (`models/client.py`, `models/service.py`, `models/collaborator.py`, `models/appointment.py`), basati su `Base` (`db/database.py:13`).

| Tabella | Colonne |
|---|---|
| `clients` | `id` PK, `name` VARCHAR(100) NOT NULL, `phone` VARCHAR(20) NOT NULL, `email` VARCHAR(120) NULL |
| `services` | `id` PK, `name` VARCHAR(100) NOT NULL, `duration_minutes` INTEGER NOT NULL, `price` FLOAT NOT NULL |
| `collaborators` | `id` PK, `name` VARCHAR(100) (vedi anomalia), `role` VARCHAR(50) NOT NULL, `availability` INTEGER NOT NULL, `start_time` TIME NOT NULL, `end_time` TIME NOT NULL, `work_days` VARCHAR NULL (JSON serializzato) |
| `appointments` | `id` PK, `client_id` FK `clients.id` NOT NULL, `service_id` FK `services.id` NOT NULL, `collaborator_id` FK `collaborators.id` NOT NULL, `date` DATE NOT NULL, `time` TIME NOT NULL, `notes` VARCHAR(255) NULL, `status` VARCHAR(20) NOT NULL, `payment_status` VARCHAR(10) NOT NULL, `amount_paid` FLOAT NULL, `payment_datetime` DATETIME NULL, `payment_method` VARCHAR(50) NULL, `price` FLOAT NULL, `duration_minutes` INTEGER NULL |

Relazioni: `Appointment.client/service/collaborator` (many-to-one, `back_populates`), e i modelli correlati hanno `appointments` (one-to-many).

Stati (`models/appointment.py`): `STATUS_BOOKED/COMPLETED/CANCELLED/NO_SHOW`; `PAYMENT_UNPAID/PAID/REFUNDED`.

Anomalie schema:
- Nelle migrazioni Alembic (`migrations/versions/202611280003_create_collaborator.py`) `collaborators.name` è `VARCHAR(50)`, mentre il modello dichiara `String(100)`.
- Le colonne di pagamento (`payment_status`, `amount_paid`, `payment_datetime`, `payment_method`) non sono create dalle migrazioni; vengono aggiunte a runtime da `_add_payment_columns_if_missing()` (`db/database.py:56`) con backfill.

### 1.4 Opere sulle tabelle (inventario)

| Servizio | SELECT | INSERT | UPDATE | DELETE | JOIN | ORDER BY | GROUP BY | COUNT/SUM | Paginazione | Relazioni |
|---|---|---|---|---|---|---|---|---|---|---|
| client_service | sì (get_clients, get_client_by_id, search_clients con `ilike`) | sì (create_client) | sì (update_client) | sì (delete_client) | no | sì (order_by name) | no | no | no | no |
| service (services/service.py) | sì (get_services, get_service_by_id) | sì (create_service) | sì (update_service) | sì (delete_service) | no | sì | no | no | no | no |
| collaborator_service | sì (get_collaborators, get_collaborator_by_id) | sì (create_collaborator) | sì (update_collaborator) | sì (delete_collaborator) | no | sì | no | no | no | no |
| appointment_service | sì (get_appointments, get_appointments_in_range, get_appointment_by_id, is_collaborator_available, check_appointment_conflict) | sì (create_appointment) | sì (update_appointment, cancel, complete, no_show) | sì (delete_appointment) | sì (joinedload → JOIN) | sì (date, time / time) | no (solo in revenue_service) | parziale (count in get_revenue_summary) | no (solo limit in get_top_services) | sì (joinedload) |
| payment_service | sì (get_payment_details) | no | sì (register_payment, register_refund, quick payment) | no | no | no | no | no | no | no |
| revenue_service | sì (get_daily_revenue, get_monthly_revenue, get_top_services, get_pending_payments, get_refunds) | no | no | no | sì (get_top_services join Service) | sì (top services order by count desc) | sì (get_top_services group_by) | sì (count, sum in get_top_services; totali in Python altrove) | sì (limit in get_top_services) | sì (get_top_services join) |

Dettagli operativi:
- `search_clients` usa `ilike('%q%')` su nome, telefono, email (`services/client_service.py:65`).
- `get_top_services` fa `join(Service)`, `group_by(Appointment.service_id, Service.name)`, `count`, `coalesce(sum(amount_paid))`, `order_by(count desc, total desc)`, `limit(limit)` (`services/revenue_service.py:144-184`).
- Le somme/aggregazioni di revenue (`get_revenue_between`, `get_daily_revenue`, `get_monthly_revenue`, `get_pending_payments`, `get_refunds`) vengono calate in Python dopo il fetch delle righe (`sum()` / `defaultdict`).
- Il conteggio di appuntamenti completati/pagati di oggi/mese usa `session.query(func.count(Appointment.id)).filter(...)` (`services/appointment_service.py:390+`).

---

## 2. Fase 2 — Compatibilità con Supabase Data API

### 2.1 Stato attuale (verificato nel codice)

Non è presente alcun uso del Supabase Python SDK né della Data API. Tutte le operazioni "remote" sono eseguite come SQL:

- le select/update/insert/delete generati dal compilatore SQLAlchemy (dialetto postgresql, `literal_binds=True`) vengono inviati a:
  `POST {SUPABASE_MANAGEMENT_API_URL}/v1/projects/{ref}/database/query` con header `Authorization: Bearer <PAT>`;
- la PAT viene letta dal vault (`services/supabase_query_service.py:44` → `read_pat` da `services/supabase_credential_service.py:124`);
- il SQL è inoltrato nel body come `{"query": sql}` (`services/supabase_query_service.py:96-102).

Quindi, nel codice attuale, ogni operazione SQL è "supportata" solo attraverso il Management API SQL endpoint, non attraverso la Data API. Le classificazioni qui sotto valutano la capacità della **Data API (Supabase Python SDK / JS SDK + Data API / PostgREST)**.

### 2.2 Classificazione per operazione

Legenda: **A** = supportata direttamente dalla Data API; **B** = realizzabile tramite query REST equivalenti; **C** = da implementare tramite funzione RPC PostgreSQL; **D** = da riprogettare perché non compatibile.

| Servizio | Operazione | Evidenza nel codice | Classe | Note |
|---|---|---|---|---|
| client_service | SELECT (get_clients, get_client_by_id, search_clients) | select + filtri/order_by | A | filtri semplici; `ilike('%q%')` non indicezzato ma supportato |
| client_service | INSERT (create_client) | session.add + commit | A | POST via Data API |
| client_service | UPDATE (update_client) | attributi mutati + commit | A | PATCH via Data API |
| client_service | DELETE (delete_client) | session.delete + commit | A | DELETE via Data API |
| service (services/service.py) | SELECT/INSERT/UPDATE/DELETE | CRUD semplici | A | come sopra |
| collaborator_service | SELECT/INSERT/UPDATE/DELETE | CRUD semplici | A | come sopra |
| appointment_service | SELECT con `joinedload` (get_appointments, get_appointments_in_range, get_appointment_by_id, is_collaborator_available, check_appointment_conflict) | joinedload → JOIN | A (con riduzione a embedding relazioni) | la Data API supporta il "embedding" (`select=*,client(*)`) invece dei JOIN espliciti; il codice attuale genera JOIN |
| appointment_service | INSERT (create_appointment) | session.add | A | POST via Data API; le pre-check (conflitto, disponibilità) sono logica applicativa separata |
| appointment_service | UPDATE (update_appointment, cancel_appointment, complete_appointment, register_no_show) | attributi mutati + commit | A | PATCH via Data API; le regole di transizione di stato sono logica applicativa (servizio) |
| appointment_service | DELETE (delete_appointment) | session.delete | A | DELETE via Data API |
| appointment_service | COUNT (get_revenue_summary usa `func.count`) | query count con filtri | C | gli aggregate (COUNT/SUM/GROUP BY) non sono esposti dalla Data API come operazioni query; servono RPC |
| revenue_service | GROUP BY + COUNT + SUM + ORDER BY aggregate (get_top_services) | join + group_by + count + sum + order_by(count desc) + limit | C | serve funzione RPC |
| revenue_service | totali/aggregazioni calate in Python (get_revenue_between, get_daily_revenue, get_monthly_revenue, get_pending_payments, get_refunds) | fetch righe + `sum()`/`defaultdict` in Python | D | non compatibile con la Data API; vanno riprogettate come RPC o lasciate in app (ma il prompt chiede la riutilizzo il più possibile dei servizi) |
| Tutti | Transazioni multi-statement (RemoteSession batch `BEGIN;...;COMMIT;`) | db/remote_session.py:265 | D | la Data API non espone transazioni multi-request; serve RPC con funzione eseguita come transazione, oppure gestione lato client con conferma |
| Tutti | Paginazione (limit in get_top_services) | `limit(limit)` | A | parametri `limit`/`offset` della Data API |
| Tutti | Relazioni appointment→client/service/collaborator | joinedload / FK | A | embedding; per il futuro RPC le funzioni potranno accedere alle relazioni |

Riepilogo per servizio:

| Servizio | A | B | C | D |
|---|---|---|---|---|
| client_service | SELECT, INSERT, UPDATE, DELETE | – | – | – |
| service | SELECT, INSERT, UPDATE, DELETE | – | – | – |
| collaborator_service | SELECT, INSERT, UPDATE, DELETE | – | – | – |
| appointment_service | SELECT (con embedding), INSERT, UPDATE, DELETE | – | COUNT (get_revenue_summary) | transazioni multi-statement, aggregazioni in Python |
| payment_service | UPDATE | – | – | – (atomicità su un solo oggetto OK) |
| revenue_service | limit/paginazione (get_top_services), SELECT semplici | – | GROUP BY/COUNT/SUM (get_top_services) | aggregazioni in Python (totali per giorno/mese) |

### 2.3 Conclusioni fase 2

- Il nucleo applicativo (service, CRUD base, filtri, order by semplici, insert/update/delete) può essere mantenuto e semplicemente "incapsulato" dietro un adapter verso la Data API.
- Le operazioni con JOIN espliciti, GROUP BY/COUNT/SUM e le aggregazioni calate in Python non possono essere mantenute senza riprogettazione: vanno tradotte in funzioni RPC PostgreSQL oppure lasciate in app (ma allora la remote path non è più "SQL generato da SQLAlchemy").
- Le transazioni batch del RemoteSession non sono compatibili con la Data API; per la fase futura servono funzioni RPC con transazione interna (es. `create_appointment` atomica con controllo di conflitto) oppure l'app client gestisce la atomicità.

---

## 3. Fase 3 — Sicurezza e autenticazione (design)

Obiettivo del design: un unico progetto Supabase condiviso da gestionale e futura app prenotazioni; nessuna credenziale PostgreSQL nei client; accesso tramite API (Data API/RPC) e Supabase Auth.

### 3.1 Architettura target

- Ogni barbiere possiede il proprio progetto Supabase (come da obiettivo). Il gestionale e la futura app prenotazioni si collegano al progetto Supabase del barbiere.
- Il gestionale desktop non ospita database, non conserva credenziali amministrative e non ha accesso ordinario ai dati: i dati vivono nel progetto Supabase del barbiere.
- Le app client usano la **publishable key** (anon) + JWT dell'utente per autenticarsi con Supabase Auth. Le chiavi segrete (service role key, PAT admin) restano lato Supabase, gestite dal cliente al momento del setup.
- Non esiste alcuna chiave segreta nel bundle del gestionale (verificato: nessuna occorrenza di `service_role`, `publishable`, chiavi `supabase.co` nel codice).

### 3.2 Gestionale — Autenticazione del titolare e collaboratori

- Supabase Auth per l'accesso del titolare e dei collaboratori.
- Il titolare (owner) ha pieni diritti sui propri dati.
- Ogni collaboratore è un utente Auth mappato al record `collaborators` (o a un profilo utente). Un collaboratore vede/modifica solo i propri dati (es. i propri appuntamenti collaboratore, i propri dati di collaboratore).
- Token: access token JWT (scadenza breve) + refresh token (rotazione). Nessun refresh token è gestito nel codice attuale (verificato: nessuna occorrenza di "refresh token" fuori da `session.refresh`).

### 3.3 App prenotazioni — Accesso pubblico controllato

- Accesso pubblico: la pagina pubblica può leggere solo servizi e disponibilità (SELECT limitato).
- Nessun accesso alle informazioni private (client, collaboratori privati, pagamenti, dati economici).
- La creazione delle prenotazioni avviene **solo tramite funzioni RPC dedicate** (vedi 3.4).
- Protezione da spam: limiti di richieste (throttle) e validazione lato funzione.
- Protezione da prenotazioni concorrenti: la funzione RPC controlla conflitto orario in modalità transazionale (es. `pg_advisory_xact_lock` o controllo di sovrapposizione con `FOR UPDATE`/range check dentro la funzione) e rifiuta la prenotazione se c'è sovrapposizione.

### 3.4 Funzioni RPC proposte (nel dominio barber_app)

Funzioni RPC candidate (da implementare come `SECURITY DEFINER` o con ruolo appropriato), che incapsulano le regole attualmente in `services/appointment_service.py`:

- `fn_create_appointment(...)`: valida collaboratore attivo, intervallo nel turno, giorni di lavoro, e nessuna sovrapposizione con appuntamenti `BOOKED`; crea l'appuntamento con prezzo/durata dello servizio; tutta dentro la transazione della funzione.
- `fn_cancel_appointment(id)`, `fn_complete_appointment(id)`, `fn_register_no_show(id)`, `fn_register_payment(id, amount, method)`, `fn_register_refund(id)`.
- `fn_top_services(period, limit)`, `fn_revenue_daily/range`, `fn_pending_payments`, `fn_refunds` per le aggregazioni (class C della fase 2).

### 3.5 Policy RLS necessarie (proposta, schema `barber_app`)

Esempi (le policy vanno adattate al model di utenti; qui si assume un mapping `auth.uid()` ↔ record proprietario):

```sql
-- Attivazione RLS
ALTER TABLE barber_app.clients ENABLE ROW LEVEL SECURITY;
ALTER TABLE barber_app.services ENABLE ROW LEVEL SECURITY;
ALTER TABLE barber_app.collaborators ENABLE ROW LEVEL SECURITY;
ALTER TABLE barber_app.appointments ENABLE ROW LEVEL SECURITY;

-- Lettura pubblica limitata: solo i servizi sono leggibili dall'app prenotazioni (chiunque, incl. anon)
CREATE POLICY "public read services" ON barber_app.services
  FOR SELECT TO anon, authenticated USING (true);

-- Le tabelle private (clients, appointments, collaborators) non hanno policy pubblica:
-- solo l'owner e i collaboratori autorizzati (via policy su auth.uid()).

-- Owner: piena gestione (policy per ruolo owner, es. USING true con check del ruolo)
CREATE POLICY "owner full access" ON barber_app.clients
  USING (auth.jwt() ->> 'role' = 'owner') WITH CHECK (auth.jwt() ->> 'role' = 'owner');
-- ...stessi pattern per services, collaborators, appointments

-- Collaboratore: accesso limitato ai propri record
CREATE POLICY "collaborator own rows" ON barber_app.collaborators
  USING (auth.uid() = (SELECT id FROM public.collaborator_owner WHERE user_id = auth.uid()));
```

Nota: le policy sopra sono indicative; il mapping tra utente Auth e record locale è una decisione di design.

Verifica conclusa: nel codice **non** è presente alcuna publishable key né alcuna secret/service role key (grep su `publishable|service_role|supabase.co|anon key` nei file `.py` → nessun risultato). Le uniche credenziali nel codice sono il PAT usato per il setup/migrazioni (vedi fase 6).

---

## 4. Fase 4 — Setup automatico del progetto

Flusso attuale (da `app_pages/7_Impostazioni.py:129` `configure_new_supabase`, `set_local_remote_mode`, `services/supabase_bootstrap_service.py`):

1. Il cliente crea un account Supabase e un progetto (passo 1-2 della UI).
2. Recupera il Project URL (`https://<ref>.supabase.co`) e genera un PAT (passo 3-4 della UI; il PAT è salvato nel Credential Manager tramite `store_pat`).
3. "Verifica e configura": `verify_project_connection()` verifica progetto e PAT (`services/supabase_bootstrap_service.py:37`); poi `run_remote_migration_via_management_api()` crea lo schema `barber_app`, la tabella `alembic_version` se mancante e invia il SQL delle migrazioni non ancora applicate.
4. Si salva la modalita' remota (`set_mode("remote")`), che abilita il RemoteSession per le pagine.

Procedura target (5 step) — il cliente non deve conoscere SQL/PostgreSQL:

1. **Collegare il proprio progetto**: inserire Project URL (o scegliere dal registro).
2. **Autorizzare temporaneamente le operazioni amministrative**: generare un PAT scoped e temporaneo (alternativa: OAuth Management API) usato solo per il setup.
3. **Avviare la configurazione**: il gestionale verifica il progetto, crea schema/tabelle/policy/funzioni RPC/indice/estensioni e verifica l'autenticazione (config Auth, publishable key) — tutto via API di gestione.
4. **Attendere la verifica automatica**: dopo il setup il gestionale verifica lo stato del progetto (tabelle presenti, versione alembic, policy RLS, chiavi pubblicate) e mostra il risultato.
5. **Concludere**: senza dover eseguire SQL manualmente; il PAT amministrativo viene rimosso/ scaduto; le app usano solo la publishable key e gli utenti Auth.

Valutazioni:
- **OAuth Management API**: disponibile per creare/letttere progetti e riprendere credenziali; utile per step 1-2 ma il flusso attuale usa PAT.
- **PAT scoped e temporanei**: alternativa già implementata (store/read/delete PAT in Credential Manager); va essere usato solo per il setup, mai per le query quotidiane (vedi fase 6: attualmente il PAT è usato anche per le query quotidiane via SupabaseQueryService).
- **Creazione tabelle**: attuale tramite migrazioni Alembic inviate come SQL all'endpoint Management API (`run_remote_migration_via_management_api`).
- **Indici/estensioni/policy/funzioni RPC**: non presenti nel codice (grep: nessuna policy, nessuna funzione RPC); vanno aggiunti nella configurazione automatica.
- **Configurazione Auth e publishable key**: non presente nel codice; da gestire nella fase 3.

---

## 5. Fase 5 — Aggiornamenti futuri (sistema di migrazioni versionate)

Stato attuale:
- Le migrazioni sono versionate con Alembic (`migrations/versions/202611280001..4`, revision chain lineare). Per PostgreSQL le tabelle vengono create nello schema `barber_app` (`migrations/env.py:_version_schema`, `op.get_context().dialect.name == "postgresql"`).
- Il versionamento remoto avviene tramite la tabella `barber_app.alembic_version` (creata da `create_alembic_version_if_not_exist`, `services/supabase_bootstrap_service.py:356`).
- `run_remote_migration_via_management_api()` genera il SQL offline (`command.upgrade ... sql=True`), rimuove il `CREATE TABLE alembic_version` e il `RETURNING`, e lo invia all'endpoint SQL della Management API (`services/supabase_bootstrap_service.py:205+`).
- Il punto SQL della Management API usato oggi: `POST {SUPABASE_MANAGEMENT_API_URL}/v1/projects/{ref}/database/query` (`services/supabase_query_service.py:94`).

Nota: lo stato ufficiale di questo endpoint (stabilità, supporto) non è stata verificata per via di rete; va verificata con la documentazione Supabase. Le alternative ufficialmente supportate da Supabase per migrazioni sono il Supabase CLI (`supabase db push` / `supabase migration`) e l'uso di SQL/RPC via Data API/SDK; l'uso di Alembic con URL PostgreSQL richiede una connessione con credenziali (non più desiderato).

Proposta: mantenere il versionamento Alembic come fonte della verità; il gestionale può (a) verificare la versione corrente leggendo `alembic_version`, (b) applicare gli upgrade mancanti inviando il SQL generato, senza chiedere al cliente SQL manuale.

---

## 6. Fase 6 — Sicurezza del codice esistente

1. **`verify=False` di default** (disattiva la verifica SSL):
   - `services/supabase_query_service.py:75` — `verify: bool = False` nel costruttore di `SupabaseQueryService`;
   - `services/supabase_bootstrap_service.py:205` — `def run_remote_migration_via_management_api(..., verify: bool = False)`;
   - chiamate con `verify=False`: `app_pages/7_Impostazioni.py:90`, `app_pages/7_Impostazioni.py:360`;
   - anche `verify_project_connection` ha default `True` (`services/supabase_bootstrap_service.py:37`) ma viene chiamata con `verify=False` in `app_pages/7_Impostazioni.py:360`.
2. **PAT usato per le query quotidiane**: sì. `SupabaseQueryService.execute_sql` legge il PAT dal vault per ogni esecuzione (`services/supabase_query_service.py:44-49,83+`), quindi le operazioni remote quotidiane dipendono dal PAT salvato; questo contraddice il vincolo "le applicazioni non devono avere credenziali PostgreSQL" (il PAT è una credenziale amministrativa).
3. **Permanenza delle credenziali nel Credential Manager**: il PAT è memorizzato con `keyring` (servizio `PrivateBarberManager`, username `supabase-pat:<ref>`) in `services/supabase_credential_service.py:109-136`; il registro dei project ref è in `data/supabase_credential_registry.json`.
4. **Esposizione in log**: `redact_secrets()` (`utils/supabase.py:34`) e `mask_token()` (`utils/supabase.py:51`) sono usati per mascherare il PAT nelle eccezioni (`services/supabase_query_service.py:105,111-113`; messaggi con `mask_token(self.project_ref)`).
5. **Gestione errori HTTP**: `execute_sql` gestisce 200/201/204 (ok), 401/403 (`SupabaseCredentialsError`), 404 (`SupabaseQueryError`), altri (con `SupabaseQueryError`); il testo della risposta viene redatto (`redact_secrets`).
6. **Permessi e policy**: nessuna policy RLS nel codice (grep per `policy|row level` nei file `.py`: nessun risultato); le migrazioni non creano policy.
7. **Sicurezza delle funzioni pubbliche**: nessuna funzione RPC o Edge Function nel codice.
8. **Accessi non autorizzati**: nessuna autenticazione in nessuna pagina; la modalita' DB è scelta dall'utente in Impostazioni senza controllo.
9. **Gestione refresh token**: nessuna (grep "refresh" → solo `session.refresh`, `_refresh_snapshots`).
10. **SQLite**: `PRAGMA foreign_keys=ON` attivo (`db/database.py:47-52`).
11. **Unicità dei nomi**: verificata solo in servizio (SELECT + `ValueError`), non via vincolo DB → race condition possibile.
12. **Schema hardcoded**: `REMOTE_SCHEMA = "barber_app"` (`services/supabase_query_service.py:22`, importato in `db/remote_session.py`); `create_schema_if_not_exists` crea `barber_app` (`services/supabase_bootstrap_service.py:342`); il regex `_TABLE_NAMES` in `db/remote_session.py:22` e il cleanup `barber_app.alembic_version` in `services/supabase_bootstrap_service.py:305` sono hardcoded.
13. **`collaborators.name`**: mismatch modello/migrazione (vedi 1.3).
14. **Versione SQL dell'endpoint Management API**: non verificabile in questo ambiente (no rete).

---

## 7. Fase 7 — Piano di evoluzione

### 7.1 Problemi concreti individuati

Elenco con file:linea:

1. `verify=False` di default in `services/supabase_query_service.py:75`, `services/supabase_bootstrap_service.py:205`, chiamate in `app_pages/7_Impostazioni.py:90,360`.
2. Il PAT è necessario per le query quotidiane (`services/supabase_query_service.py:44-49`) → le app client dipendono da una credenziale amministrativa.
3. Nessuna policy RLS, nessuna funzione RPC, nessuna autenticazione (`grep` nessun risultato).
4. Le migrazioni non creano le colonne di pagamento; vengono aggiunte runtime da `_add_payment_columns_if_missing` (`db/database.py:56`) con backfill.
5. `collaborators.name` VARCHAR(50) nelle migrazioni vs VARCHAR(100) nel modello.
6. Nessuna paginazione nei listami (tutte le funzioni restituiscono tutte le righe); solo `limit` in `get_top_services` (`services/revenue_service.py:144`).
7. JOIN espliciti (joinedload) e aggregazioni calate in Python (`services/revenue_service.py:31-64`) non compatibili con la Data API (vedi fase 2).
8. Transazioni batch via Management API SQL endpoint (`db/remote_session.py:265`) dipendenti dallo stato dell'endpoint (da verificare).
9. Unicità nomi solo in servizio → race condition.
10. Conflitti/disponibilità valutati in Python (pre-check + INSERT separati) → rischio di race condition nella creazione di prenotazioni in remoto (le check non sono atomiche).
11. Nessuna gestione refresh token; nessuna rotazione JWT.
12. Nessuna estensione/index strategico (nessuna creazione di indici nel codice).
13. Il setup manuale richiede conoscenza del PAT e del flusso (UI con istruzioni in `app_pages/7_Impostazioni.py:129+`).

### 7.2 Componenti da mantenere

- Struttura dei moduli (app_pages, services, models, db) e la sessione compatibile `RemoteSession` (come base per il remote).
- `SupabaseQueryService` come adapter SQL→Management API (se l'endpoint resta lo strumento).
- `database_mode_service` (switch locale/remote) e `get_session` dispatcher.
- Tutte le funzioni di servizio con le loro regole di business (stati appuntamento, pagamenti, disponibilità, conflicti).
- Migrazione Alembic come versionamento.
- `redact_secrets`/`mask_token` e la gestione chiavi in Credential Manager.

### 7.3 Componenti da modificare

- Rimuovere i default `verify=False` (rendere `verify=True` di default e gestire proxy aziendali esplicitamente).
- Non usare il PAT per le query quotidiane: introdurre l'uso di Supabase Python SDK / Data API con publishable key per le app, e riservarre il PAT (o service role key) solo per il setup/migrazioni.
- Uniformare lo schema (soprattutto `collaborators.name`) tra modelli e migrazioni; includere le colonne di pagamento nelle migrazioni.
- Sostituire i JOIN espliciti/aggregazioni in Python con funzioni RPC (class C) dove serve.
- Introdurre autenticazione (Supabase Auth) e RLS per la fase 3.
- Aggiungere indici e policy RLS alla configurazione automatica (fase 4).

### 7.4 Componenti da eliminare

- Niente eliminazione di componenti esistenti (vincolo). In fase evolutiva: il path SQL via Management API per le query quotidiane (se si passa alla Data API), il `_add_payment_columns_if_missing` (se le migrazioni lo includono), il cleanup manuale del `alembic_version` via regex in `run_remote_migration_via_management_api` (sostituibile con SQL generato alembic già corretto).

### 7.5 Nuovi componenti necessari

- Client Supabase Python SDK (per la futura app e per il gestionale remoto) — dipende da fase 2.
- Funzioni RPC (PostgreSQL) per aggregazioni, transazioni atomiche (creazione prenotazione con controllo conflitto), aggiornamenti di stato+pagamento.
- Servizi di setup remoto: gestione OAuth Management API/PAT temporanei, applicazione migrazioni, verifica stato progetto, configurazione Auth, creazione publishable key, definizione RLS.
- Struttura dati per il futuro: tabella `users`/mapping utente↔barbiere/collaboratore, eventuale tabella `availability`/servizi pubblici per la app prenotazioni.
- Componente di migrazione versionata lato Supabase (verificare alternative allo endpoint SQL della Management API).
- Logica di rate limiting/spam per la creazione prenotazioni.

### 7.6 Architettura finale proposta

```text
[App prenotazioni web] --(publishable key + anon JWT)--> Supabase (progetto del barbiere)
[App clienti futuri]  --(publishable key + anon JWT)--> Supabase
[Gestionale desktop] --(publishable key + user JWT)--> Supabase

Supabase contiene:
- schema barber_app con tabelle clients, services, collaborators, appointments
- policy RLS (owner/collabatore/publico limitato)
- funzioni RPC (creazione prenotazione con conflitto, transazioni stato+pagamento, aggregazioni)
- Auth con utenti (titolare, collaboratori, visitatori pubblici)
- dati: ogni barbiere ha il proprio progetto
Il gestionale mantiene la stessa logica applicativa (service) ma accede ai dati tramite le stesse funzioni RPC / Data API; nessuna credenziale segreta nel client.
```

### 7.7 Diagrammi dei flussi

Flusso dati (richiesta dati, percorso attuale locale):

```text
Streamlit page
  -> service (es. create_client)
  -> get_session()  (SessionLocal in locale; RemoteSession in remoto)
  -> commit (INSERT/UPDATE/DELETE)
  -> DB (SQLite locale | Supabase via SQL Management API)
```

Flusso dati (remoto): `RemoteSession.commit()` accumula statement → `BEGIN; ...; COMMIT;` via `SupabaseQueryService.execute_sql` → `POST /v1/projects/{ref}/database/query` con Bearer PAT.

Flusso setup (target): pagina Impostazioni -> input Project URL + PAT (temporaneo) -> verify_project_connection -> run_remote_migration_via_management_api (crea schema/tabelle/alembic_version, invia SQL migrazioni) -> set_mode("remote") -> verifica automatica (analyze_schema / check version alembic / check policy RLS / check publishable key.

Flusso prenotazione (target): app pubblica -> RPC function fn_create_appointment (valida disponibilità/conflitto in transazione) -> insert appointments (+ join servizi per dati di visualizzazione) -> risposta.

### 7.8 Piano di migrazione incrementale

1. Fase corrente: mantenere il RemoteSession come adapter; introdurre il controllo di `verify` (default True).
2. Introduzione della Data API: sostituire il path SQL Management API per le query semplici con il client Supabase Python SDK + Data API (class A operations).
3. Tradurre le operazioni con JOIN/GROUP BY/aggregazioni in funzioni RPC (class C) e migrare le logiche Python (revenue, top services) in RPC.
4. Introdurre auth + RLS (fase 3) mantenendo il modello attuale di servizi come "logica applicativa di front-end" per il gestionale, mentre la futura app prenotazioni usa RPC.
5. Uniformare schema (colonne pagamento nelle migrazioni, lunghezza name) e gestire le migrazioni versionate in modo unico (Alembic + invio SQL remoto).
6. Verifiche: test per ogni fase (vedi 7.9).

### 7.9 Test necessari per ogni fase

Fase 1 (attuale): esistono test per sessione remota (`tests/test_remote_session.py`, `tests/test_remote_query_engine.py`, `tests/test_remote_services_smoke.py`), transazioni (`tests/test_transactions.py`), credenziali (`tests/test_supabase_credentials.py`, `tests/test_supabase.py`), bootstrap (`tests/test_supabase_bootstrap.py`), migrazioni (`tests/test_database_migration.py`), demo/servizi. Da mantenere e ampliare.

Fase 2 (compatibilità Data API): test per ogni servizio con fake client Supabase SDK (select/insert/update/delete, filtri, order, limit/offset, embed relazioni, RPC per aggregate).

Fase 3 (auth/RLS): test policy RLS (owner, collaboratore, anon), funzioni RPC (conflitto, stato, pagamento), protezione spam/concorrenza.

Fase 4 (setup): test procedura automatica (creazione progetto, PAT temporaneo, migrazione, verifica, publishable key, rimozione PAT).

Fase 5 (migrazioni): test verifica versione alembic, upgrade head, stamp, rollback.

Fase 6 (sicurezza): test di redazione segreti in log, default verify=True, gestione errori HTTP (401/403/404), nessuna secret nei client.

### 7.10 Rischi e difficoltà tecniche

- Lo stato dell'endpoint Management API SQL non verificato (manca rete) — rischio di dipendenza da un'API non ufficialmente stabile.
- Sostituzione del path SQL generato da SQLAlchemy con Data API richiede ridisegno delle query (JOIN, aggregate).
- La logica di business (conflitti, stati, pagamenti) è duplicata concettualmente in Python e nei RPC proposti → rischio di divergenze; serve una singola fonte di verità.
- Race condition nelle check attuali (unicità nomi, conflitto orario) senza vincoli transazionali.
- Gestione dei dati esistenti (payment columns aggiunte via backfill, alembic_version) → migrazione incrementale delicata.
- Supabase Auth richiede progetto con Auth abilitato; ogni barbiere deve avere il progetto (obiettivo) ma configurazione iniziale più onerosa.
- Nessun accesso di rete in ambiente di analisi → alcune verifiche non eseguite.

### 7.11 Stima qualitativa della complessità

- **Architettura attuale**: semplice (SQLite locale + path remoto via SQL Management API con adapter). Complessità: bassa.
- **Target (fasi 2-5)**: media-alta. Serve: adapter verso Data API, RPC per aggregate/transazioni, setup automatico (OAuth/PAT, migrazioni, policy RLS), auth. Complessità: alta (molte policy, funzioni, test).
- **Piano di migrazione incrementale**: 6 step con interdipendenze (auth/RLS prima o insieme alle RPC).

---

## Allegato A — Dettaglio operazioni per servizio

| Servizio | Funzione | Tipo | Dettagli |
|---|---|---|---|
| services/client_service.py:5 | create_client | INSERT | duplicato nome via select; commit+refresh |
| services/client_service.py:24 | get_clients | SELECT | order_by name |
| services/client_service.py:29 | get_client_by_id | SELECT | filtro id |
| services/client_service.py:34 | update_client | UPDATE | unicità nome (escluso id); commit+refresh |
| services/client_service.py:56 | delete_client | DELETE | commit |
| services/client_service.py:65 | search_clients | SELECT | ilike su nome/telefono/email, order_by name |
| services/service.py:5 | create_service | INSERT | unicità nome |
| services/service.py:24 | get_services | SELECT | order_by name |
| services/service.py:29 | get_service_by_id | SELECT | id |
| services/service.py:34 | update_service | UPDATE | unicità nome |
| services/service.py:56 | delete_service | DELETE | – |
| services/collaborator_service.py:29 | create_collaborator | INSERT | work_days serializzato JSON |
| services/collaborator_service.py:59 | get_collaborators | SELECT | order_by name, filtro availability |
| services/collaborator_service.py:66 | get_collaborator_by_id | SELECT | id |
| services/collaborator_service.py:71 | update_collaborator | UPDATE | unicità nome |
| services/collaborator_service.py:106 | delete_collaborator | DELETE | – |
| services/appointment_service.py:7 | is_collaborator_available | SELECT | disponibilità: availability, turno, work_days, conflitto |
| services/appointment_service.py:71 | check_appointment_conflict | SELECT | appuntamenti BOOKED stesso giorno, ordina per time, sovrapposizione in Python |
| services/appointment_service.py:120 | create_appointment | INSERT | controlli conflitto/disponibilità; prende prezzo/durata dal servizio; status BOOKED |
| services/appointment_service.py:160 | get_appointments | SELECT | joinedload client/service/collaborator; filtri date/collab/status; order date,time |
| services/appointment_service.py:184 | get_appointments_in_range | SELECT | date range + filtri |
| services/appointment_service.py:208 | get_appointment_by_id | SELECT | joinedload; id |
| services/appointment_service.py:221 | update_appointment | UPDATE | modifica campi opzionali; regole stato/pagamento |
| services/appointment_service.py:267 | cancel_appointment | UPDATE | status CANCELLED; reset pagamento |
| services/appointment_service.py:287 | complete_appointment | UPDATE | status COMPLETED; conserva price/duration |
| services/appointment_service.py:321 | register_no_show | UPDATE | status NO_SHOW; reset pagamento |
| services/appointment_service.py:341 | delete_appointment | DELETE | – |
| services/appointment_service.py:355 | get_appointment_net_revenue | Python | solo COMPLETED+PAID = amount_paid; REFUNDED=0 |
| services/appointment_service.py:375 | get_revenue_between | SELECT | appuntamenti nel range; somma in Python |
| services/appointment_service.py:390 | get_revenue_summary | SELECT+count | oggi/mese, count completati/pagati |
| services/payment_service.py:23 | register_payment | UPDATE | solo COMPLETED, amount>0, non già PAID/REFUNDED; imposta PAID |
| services/payment_service.py:48 | complete_appointment_and_register_quick_payment | UPDATE (stessa riga) | atomico completamento+pagamento |
| services/payment_service.py:85 | register_refund | UPDATE | solo COMPLETED+PAID; rimborso totale |
| services/payment_service.py:127 | get_payment_details | SELECT | dettagli pagamento |
| services/revenue_service.py:31 | get_daily_revenue | SELECT | raggruppa per giorno in Python |
| services/revenue_service.py:64 | get_monthly_revenue | SELECT | raggruppa per mese in Python |
| services/revenue_service.py:110 | get_period_revenue_total | SELECT+count | (totale, count pagati) |
| services/revenue_service.py:144 | get_top_services | SELECT+join+group_by+count+sum+order+limit | servizi per conteggio/revenue |
| services/revenue_service.py:186 | get_pending_payments | SELECT+sum | COMPLETED+UNPAID |
| services/revenue_service.py:208 | get_refunds | SELECT+sum | COMPLETED+REFUNDED |
| services/backup_service.py | create_backup/list_backups/validate_backup_file/restore_backup/delete_backup | file | sqlite3 backup API; nessuna query SQL |

---

## Allegato B — Note di ambiente

- Nessuna connessione di rete disponibile: l'endpoint `POST https://api.supabase.com/v1/projects/{ref}/database/query` (usato in `services/supabase_query_service.py:94`) e le API di gestione (OAuth Management API, Management API per SQL) non sono state verificate online.
- Il codice indica che tale endpoint è già il mezzo corrente per eseguire SQL remoti (con PAT).
- I file di documentazione aggiuntivi (`doc/ai-prompt/prompt-supabase.md`, `doc/ai-prompt/prompt.md`, `doc/functional/remote_db_operations.md`) sono stati consultati per il flusso remote.

## 8. Decisioni architetturali definitive

D1. RemoteSession non è componente definitivo

- Motivazione: la Data API Supabase non è un protocollo SQL; `RemoteSession` invia SQL grezzo all'endpoint SQL della Management API con PAT, quindi richiede una credenziale amministrativa per le query quotidiane e dipende da un endpoint non ufficialmente stabile.
- Vantaggi: eliminazione della dipendenza da endpoint non stabile e da credenziale amministrativa permanente.
- Svantaggi: richiede un periodo di migrazione con RemoteSession come adapter.
- Impatto sul codice esistente: nessuna modifica di codice (vincolo); RemoteSession resta come adapter temporaneo.
- Impatto sulla futura app di prenotazione: minore complessità (nessuna dipendenza da SQL passthrough).

D2. Architettura repository (SQLiteRepository / SupabaseRepository)

- Motivazione: la logica applicativa deve essere indipendente dall'implementazione del repository.
- Vantaggi: riuso della logica applicativa su SQLite e Supabase; i servizi possono mantenere la loro logica di business.
- Svantagli: due implementazioni del repository da mantenere; il protocollo deve essere stabile.
- Impatto sul codice esistente: i servizi ricevono il repository al posto della "sessione"; nessuna modifica di logica di business.
- Impatto sulla futura app di prenotazione: la stessa logica di business può essere condivisa.

D3. Classificazione corretta delle operazioni

- Motivazione: la Data API supporta SELECT/filtri/INSERT/UPDATE/DELETE, relazioni via embedding, paginazione; aggregate e transazioni atomiche richiedono RPC.
- Vantaggi: si evita l'over-classificazione (RPC inutili) e il sottostima delle capacità.
- Svantagli: aggregate e transazioni atomiche richiedono funzioni RPC.
- Impatto sul codice esistente: le funzioni con GROUP BY/COUNT/SUM (revenue_service, get_top_services, get_revenue_summary) vanno adattate.
- Impatto sulla futura app di prenotazione: le aggregazioni per disponibilità/incassi vanno esposte via RPC.

D4. RLS con mapping UID e schema separato

- Motivazione: non si può fidarsi di claim JWT; servono autorizzazioni verificabili e dati pubblici separati.
- Vantaggi: sicurezza verificabile, accesso anonimo limitato.
- Svantagli: mapping UID↔titolare/collaboratori da gestire; policy più complesse.
- Impatto sul codice esistente: nessuna modifica di codice (vincolo).
- Impatto sulla futura app di prenotazione: accesso pubblico limitato a servizi/disponibilità.

D5. Prenotazioni pubbliche via RPC (nessun Edge Function nel primo rilascio)

- Motivazione: le funzioni RPC sono transazionali e possono eseguire check e inserimento atomicamente.
- Vantaggi: atomicità, controllo di sovrapposizioni, niente infrastruttura extra.
- Svantagli: la logica di prenotazione deve essere condivisa/concern con il gestionale.
- Impatto sul codice esistente: nessuna modifica di codice.
- Impatto sulla futura app di prenotazione: la creazione prenotazioni passa da UI a RPC.

D6. Procedura di setup ibrida (Alembic + endpoint SQL Management API + OAuth/PAT temporanei)

- Motivazione: il versionamento Alembic esistente è mantenuto; il PAT temporaneo è usato solo per il setup.
- Vantaggi: niente credenziale amministratica permanente; procedura automatizzabile.
- Svantagli: l'endpoint SQL della Management API è da verificare.
- Impatto sul codice esistente: `run_remote_migration_via_management_api` resta per la migrazione; per le operazioni quotidiane passa al repository Supabase.
- Impatto sulla futura app di prenotazione: minima.

## 9. Questioni ancora aperte

- Stato ufficiale dell'endpoint `POST /v1/projects/{ref}/database/query`.
- Definizione esatta del mapping UID↔titolare/collaboratori.
- Struttura esatta dello schema API esposto (`barber_public`: viste vs tabella esterna).
- Strategia di rate limiting per la creazione prenotazioni pubbliche.
- Scelta dei ruoli per le funzioni `SECURITY DEFINER`.
- Modalità di gestione di Edge Functions, se mai introdotte in futuro.
- Dettagli della transazione per prenotazioni concorrenti (lock mechanism scelta).
