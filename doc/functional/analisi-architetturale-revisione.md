# Revisione Critica — Analisi Architetturale (Supabase Multi-Client)

> Fonti: `doc/functional/analisi-architetturale.md` (audit originale), prompt `doc/ai-prompt/analisi-architetturale-2.md`.
> Scopo: revisione critica dei punti 1–7 richiesti; il file originale resta valido dove non contraddetto; le correzioni sono riportate anche nelle "Decisioni architetturali definitive" (sezione 8 dell'originale).

---

## 1. Separazione dell'accesso ai dati

### 1.1 Verdetto

`RemoteSession` **non** è componente definitivo dell'architettura. Può essere mantenuto temporaneamente durante la migrazione, ma non deve essere considerato parte dell'architettura definitiva.

Motivazione: la Data API Supabase non è un protocollo SQL e non può essere trattata come un normale backend PostgreSQL. `RemoteSession` traduce le istruzioni ORM in SQL grezzo e li invia all'endpoint SQL della Management API (`POST /v1/projects/{ref}/database/query`) con un PAT. Ciò:

- dipende da un endpoint non ufficialmente stabile (stato non verificabile in questo ambiente);
- richiede la persistenza di una credenziale amministrativa (PAT) per **tutte** le operazioni quotidiane, violando il vincolo "le applicazioni non devono avere credenziali PostgreSQL";
- non usa la Data API né il Supabase Python SDK, quindi non soddisfa l'obiettivo "accesso tramite le API Supabase".

### 1.2 Architettura proposta: repository pattern

La logica applicativa deve essere indipendente dall'implementazione del repository. Si introduce un protocollo di repository che entrambe le implementazioni rispettino:

- **`SQLiteRepository`** — wrappa il motore SQLAlchemy di `db/database.py` (engine/`SessionLocal`) e espone le operazioni del protocollo (lettura, inserimento, aggiornamento, cancellazione, esecuzione di query, transazioni).
- **`SupabaseRepository`** — wrappa il client Supabase Python SDK / Data API / RPC e espone lo stesso protocollo. Le operazioni che la Data API supporta direttamente (SELECT semplici, INSERT, UPDATE, DELETE, filtri, pagination, embedding di relazioni) vengono eseguite via Data API; quelle che richiedono aggregate/GROUP BY/transazioni atomiche vengono eseguite tramite funzioni RPC.

Indipendenza della logica applicativa: i servizi (`client_service`, `service`, `collaborator_service`, `appointment_service`, `payment_service`, `revenue_service`) continuano a operare su un'interfaccia comune (a livello di "sessione repository"), senza conoscere né SQLite né Supabase.

### 1.3 Quali servizi possono essere mantenuti e quali devono essere adattati

| Servizio | Mantenere? | Adattamento richiesto |
|---|---|---|
| `client_service`, `service`, `collaborator_service` (CRUD + validazioni) | Sì | Adattare alla firma del repository (il repository sostituisce la "sessione" passata); la logica di business resta invariata. |
| `appointment_service` (stati, conflitti, disponibilità, transizioni) | Sì | Adattare alla firma del repository; le operazioni con JOIN espliciti e le transazioni batch vanno tradotte (vedi punto 2). |
| `payment_service` (register_payment, register_refund, quick payment) | Sì | Adattare alla firma del repository; atomicità su un singolo oggetto è già compatibile con una singola richiesta Data API. |
| `revenue_service` (aggregazioni in Python, top services con GROUP BY) | No | Adattare: le aggregate (COUNT/SUM/GROUP BY, totali per giorno/mese) vanno eseguite via RPC (vedi punto 2). |
| `backup_service` | Sì (solo locale) | Nessun adattamento per la prima fase; resta esclusivo della modalità locale. |

### 1.4 Ruolo di `RemoteSession`

`RemoteSession` può essere mantenuto **temporaneamente** durante la migrazione, come adapter che permette di continuare a usare lo stesso codice servili su Supabase finché l'architettura repository non è completata. Non è considerato parte dell'architettura definitiva.

---

## 2. Capacità effettive della Data API (classificazione corretta)

La classificazione precedente conteneva alcune sovraclassificazioni ("tutte le aggregazioni come incompatibili"). La verifica delle capacità della Data API (Supabase Python SDK / Data API / PostgREST) dà il seguente quadro.

### 2.1 Capacità verificate

| Funzionalità | Supporto nella Data API | Note |
|---|---|---|
| SELECT semplice, filtri, order by su colonne | Sì (classe A) | filtri e order via query parameters; `ilike('%q%')` è supportato ma non indicezzato |
| INSERT / UPDATE / DELETE | Sì (classe A) | POST / PATCH / DELETE via la Data API |
| Relazioni e embedding | Sì (classe A) | il Data API supporta l'embedding (`select=*,client(*)`) invece dei JOIN espliciti generati da `joinedload` |
| Paginazione (limit/offset) | Sì (classe A) | parametri `limit`/`offset` |
| COUNT e aggregate (COUNT/SUM/GROUP BY, ORDER BY di aggregate) | No (richiedono RPC, classe C) | la Data API non espone aggregate come operazioni query; vanno eseguite in una funzione RPC |
| Transazioni multi-statement | No (la Data API non espone transazioni multi-request) | per transazioni atomiche di dominio (es. creazione prenotazione con controllo di sovrapposizione) servono funzioni RPC transazionali (classe C) |
| JOIN espliciti | Non necessario | equivalente con embedding; il codice attuale genera JOIN tramite `joinedload` |

### 2.2 Classificazione corretta per operazione

| Operazione | Classe | Motivazione |
|---|---|---|
| SELECT base / filtri / order di colonne (client, service, collaborator CRUD; query appuntamenti con filtri) | A | supportata direttamente dalla Data API |
| INSERT / UPDATE / DELETE (CRUD client/service/collaborator; aggiornamenti stati/pagamenti) | A | supportata direttamente dalla Data API |
| Relazioni (appointment→client/service/collaborator) via `joinedload` | A (con riduzione a embedding) | il Data API lo supporta tramite embedding; il JOIN esplicito non è necessario |
| Paginazione (limit in `get_top_services`) | A | parametri `limit`/`offset` |
| COUNT (es. `get_revenue_summary`) | C | richiede RPC |
| GROUP BY + COUNT + SUM (es. `get_top_services`) | C | richiede RPC |
| Totali/aggregazioni calate in Python (`get_revenue_between`, `get_daily_revenue`, `get_monthly_revenue`, `get_pending_payments`, `get_refunds`) | D per la strategia attuale; C se tradotte in RPC | la logica attuale è in Python (fetch + `sum()`); per la remote path deve essere riimplementata come RPC oppure lasciata in app |
| Transazioni batch del `RemoteSession` (`BEGIN; ...; COMMIT;`) | D | la Data API non espone transazioni multi-request; dipende dall'endpoint SQL della Management API |
| Transazioni atomiche di dominio (es. creazione prenotazione con controllo di sovrapposizione, completamento+pagamento) | C | richiedono una funzione RPC con transazione interna |

### 2.3 "Evita RPC inutili"

Non si propongono RPC per:

- CRUD base (classe A);
- filtri semplici (classe A);
- order by su colonne singole (classe A);
- paginazione (classe A).

I RPC sono riservati a:

- aggregate (COUNT/SUM/GROUP BY);
- transazioni atomiche che coinvolgono più verità (es. check + insert);
- logica di business complessa (conflitti, stati, disponibilità).

---

## 3. Sicurezza RLS (revisione integrale della sezione 3.5)

### 3.1 Critica all'esempio precedente

L'esempio della sezione 3.5 usava un "claim JWT `role=owner`" come unica garanzia di autorizzazione. Questa non è accettabile: un client può forgiare/vendere un JWT con claim arbitrari; il controllo deve basarsi su un dato di autorizzazione verificato lato database (o su ruoli assegnati in modo sicuro).

### 3.2 Proposta: associazione UID ↔ titolare e collaboratori

Si introduce il concetto di "autorizzazione" come appartenenza a record, verificabile con `auth.uid()`:

- Tabella `app_owners(user_id uuid primary key)` — contiene il titolare (owner).
- Tabella `collaborator_access(user_id uuid, collaborator_id int, primary key(user_id, collaborator_id))` — associa un utente Auth a un collaboratore.

Esempio di policy (tabelle interne in schema `barber_app`):

```sql
-- Attivazione RLS su ogni tabella interna
ALTER TABLE barber_app.clients ENABLE ROW LEVEL SECURITY;
ALTER TABLE barber_app.services ENABLE ROW LEVEL SECURITY;
ALTER TABLE barber_app.collaborators ENABLE ROW LEVEL SECURITY;
ALTER TABLE barber_app.appointments ENABLE ROW LEVEL SECURITY;

-- Titolare: pieni diritti su tutte le tabelle interne
CREATE POLICY "owner full access" ON barber_app.clients
  USING (EXISTS (SELECT 1 FROM public.app_owners o WHERE o.user_id = auth.uid()))
  WITH CHECK (EXISTS (SELECT 1 FROM public.app_owners o WHERE o.user_id = auth.uid()));

-- Collaboratori: accesso solo alle proprie righe (collaboratori e appuntamenti assegnati)
CREATE POLICY "collaborator limited access" ON barber_app.appointments
  USING (
    EXISTS (SELECT 1 FROM public.app_owners o WHERE o.user_id = auth.uid())
    OR EXISTS (
      SELECT 1 FROM public.collaborator_access ca
      JOIN barber_app.collaborators c ON c.id = ca.collaborator_id
      WHERE ca.user_id = auth.uid()
    )
  );
-- (stessa logica per UPDATE/DELETE, limitata ai record di competenza)
```

Le tabelle private (clients, payment, etc.) **non** hanno policy per `anon`.

### 3.3 Accesso anonimo limitato e separazione dati pubblici/privati

- Solo le tabelle/di viste di dati pubblici (servizi e slot disponibili per la futura app prenotazioni) sono leggibili da `anon`.
- Le tabelle private (clients, collaborators, appointments con dati privati, pagamenti) sono leggibili solo da titolare e collaboratori autorizzati.
- Proposta di schema separato: schema interno `barber_app` (dati privati) e schema esposto `barber_public` (viste su dati pubblici). Ogni tabella esposta deve avere grants e RLS esplicitamente definiti.

Esempio di viste pubbliche:

```sql
CREATE SCHEMA IF NOT EXISTS barber_public;
GRANT USAGE ON SCHEMA barber_public TO anon, authenticated;

-- viste esposte (dati pubblici): servizi e disponibilità
CREATE VIEW barber_public.services_public AS
SELECT id, name, duration_minutes, price FROM barber_app.services;
-- grants espliciti sulle viste e policy RLS sulla tabella sorgente
```

### 3.4 Protezione delle funzioni SECURITY DEFINER

Per ogni funzione `SECURITY DEFINER` occorre:

- `SET search_path` a un schema fisso e sicuro (es. `barber_app, pg_temp`), evitando injection via schema search_path;
- proprietario la funzione a un ruolo di servizio (es. `supabase_admin` o un ruolo dedicato), non al chiamante;
- `GRANT EXECUTE` esplicito a `anon`/`authenticated` (o a nessuno, se la funzione è solo usata dal gestionale);
- validazione degli input: nessun `EXECUTE` di SQL concatenato con input utente; parametri tipizzati e controlli di business dentro la funzione.

Esempio:

```sql
CREATE OR REPLACE FUNCTION barber_app.fn_create_public_appointment(...)
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = barber_app, pg_temp
AS $$
BEGIN
  ... -- controlli e INSERT, tutti parametri tipizzati
END;
$$;

GRANT EXECUTE ON FUNCTION barber_app.fn_create_public_appointment(...) TO anon, authenticated;
```

---

## 4. Prenotazioni pubbliche

### 4.1 Soluzione senza Edge Functions

Nessun Edge Function nel primo rilascio. La soluzione è l'uso di funzioni RPC PostgreSQL, che sono transazionali e possono eseguire controlli e inserimento in un'unica operazione.

### 4.2 Funzioni RPC proposte

- **`fn_public_services()`** (o vista): lettura pubblica dei servizi e delle disponibilità (solo dati pubblici).
- **`fn_create_public_appointment(...)`**: crea una prenotazione pubblica con:
  - validazione data/orario;
  - collaboratore attivo e triamo valido (intervallo dentro `start_time`/`end_time`, giorno di lavoro);
  - nessuna sovrapposizione con appuntamenti `BOOKED` dello stesso collaboratore (controllo di sovrapposizione in SQL);
  - `INSERT` atomico dentro la transazione della funzione.
- Controllo collaboratore e orario e verifica sovrapposizioni sono inclusi nella stessa funzione `fn_create_public_appointment`, così l'inserimento è atomico.

### 4.3 Prevenzione delle prenotazioni concorrenti

La funzione RPC esegue il controllo di sovrapposizione e l'inserimento nella stessa transazione. Per evitare race condition tra due transazioni che valutano lo stesso intervallo, si usa un lock transazionale, ad esempio:

```sql
PERFORM pg_advisory_xact_lock(hashtext('appointment_conflict'));
```

oppure un controllo di sovrapposizione con `EXISTS` (range overlap) eseguito con le stesse condizioni della transazione.

### 4.4 Protezione da spam e abuso

- Rate limiting lato API (limiti di richieste dell'API gateway/Supabase) e validazione degli input lato funzione (data non nel passato, orari validi, limiti di lunghezza).
- Le funzioni RPC non devono essere chiamate con accesso ai dati privati: le tabelle coinvolte (appuntamenti pubblici, servizi) non contengono dati privati; le policy RLS limitano le tabelle private.

---

## 5. Migrazioni e configurazione

### 5.1 Distinzione delle tre macro-attività

1. **Configurazione iniziale**: collegamento progetto, creazione schema/tabelle, configurazione Auth, publishable key, policy RLS, funzioni RPC. Attuale: flusso in `pages/7_Impostazioni.py` + `services/supabase_bootstrap_service.py`.
2. **Aggiornamenti dello schema**: migrazioni Alembic versionate, inviate come SQL all'endpoint Management API SQL (o via CLI).
3. **Deployment di eventuali Edge Functions**: nessun Edge Function nel primo rilascio (deciso).

### 5.2 Operazioni eseguibili realmente attraverso le API di gestione

- Verificare progetto (`GET /v1/projects/{ref}`) — `services/supabase_bootstrap_service.py:37`.
- Eseguire query SQL (endpoint `/v1/projects/{ref}/database/query`) — `services/supabase_query_service.py:94`.
- Creare schema/tabelle/alembic_version e inviare SQL migrazioni — `services/supabase_bootstrap_service.py:342,356,205`.
- Leggere stato schema (query SQL).

Operazioni **non** eseguibili via API di gestione (richiedono dashboard/CLI):

- configurazione Auth (creazione utenti, provider);
- creazione della publishable key;
- deployment di Edge Functions (se mai introdotta).

### 5.3 OAuth Management API e PAT temporanei scoped

- Usare OAuth Management API e PAT temporanei scoped per la fase di configurazione iniziale.
- Il PAT (o la service role key) **non** deve essere conservato nelle applicazioni operative (violerebbe il vincolo).

### 5.4 Procedura automatizzabile da Windows

La procedura esistente (pagina Impostazioni, servizio di credenziali con keyring, bootstrap, migrazioni remote) è già automatisabile su Windows; va estesa con:

- scope limitato del PAT durante il setup;
- verifica automatica finale (stato schema, versione alembic, policy RLS, publishable key);
- nessuna richiesta di SQL manuale da parte del cliente.

---

## 6. Principi commerciali non negoziabili

| Principio | Stato nel documento |
|---|---|
| Un progetto Supabase per ogni barbiere | Rispettato (ogni progetto = database remoto) |
| Il cliente possiede il progetto e i suoi dati | Rispettato (credenziali lato Supabase, progetto creato dal cliente) |
| Nessun database centralizzato gestito dallo sviluppatore | Rispettato (il dev non ospita database) |
| Nessun backend centrale obbligatorio | Rispettato (Supabase come unico backend) |
| Nessuna credenziale PostgreSQL nei client | Violato oggi (PAT usato per le query quotidiane); va corretto con il repository pattern + Data API |
| Nessuna credenziale amministrativa permanente nelle app | Violato oggi (PAT permanente in Credential Manager); va corretto (PAT temporaneo/scaduto) |
| Gestionale desktop e futura web app utilizzano lo stesso progetto Supabase | Da confermare nella decisione D3/D4 |
| Configurazione iniziale il più possibile automatica | Da migliorare (procedura target descritta) |
| Manutenzione minima per lo sviluppatore | Da migliorare (RemoteSession da eliminare come componente definitivo) |
| Massima sicurezza ragionevolmente ottenibile senza infrastrutture proprie | Da raggiungere con RLS, funzioni SECURITY DEFINER sicure, rate limiting |

---

## 7. Decisioni architetturali definitive (sintesi)

Ogni decisione riporta: Motivazione, Vantaggi, Svantagli, Impatto sul codice esistente, Impatto sulla futura app di prenotazione.

### D1. RemoteSession non è componente definitivo

- **Motivazione**: dipende dall'endpoint SQL della Management API con PAT; la Data API non è un protocollo SQL.
- **Vantaggi**: elimina la dipendenza da un endpoint non ufficialmente stabile e da una credenziale amministrativa permanente.
- **Svantaggi**: richiede un periodo di migrazione con RemoteSession come adapter.
- **Impatto sul codice esistente**: nessuna modifica di codice (vincolo); RemoteSession resta come adapter temporaneo.
- **Impatto sulla futura app di prenotazione**: minore complessità (nessuna dipendenza da SQL passthrough).

### D2. Architettura repository (SQLiteRepository / SupabaseRepository)

- **Motivazione**: separazione tra logica applicativa e accesso ai dati.
- **Vantaggi**: la logica applicativa è riutilizzabile su SQLite e su Supabase; il codice esistente dei servizi può essere mantenuto.
- **Svantagli**: due implementazioni del repository da mantenere; il protocollo deve essere stabile.
- **Impatto sul codice esistente**: i servizi ricevono il repository al posto della "sessione"; nessuna modifica di logica di business.
- **Impatto sulla futura app di prenotazione**: la stessa logica di business può essere condivisa.

### D3. Classificazione corretta delle operazioni

- **Motivazione**: la Data API supporta SELECT/filtri/INSERT/UPDATE/DELETE, relazioni via embedding, paginazione; aggregate e transazioni atomiche richiedono RPC.
- **Vantaggi**: si evita l'over-classificazione (RPC inutili) e il sottostima delle capacità.
- **Svantagli**: le operazioni aggregate richiedono funzioni RPC.
- **Impatto sul codice esistente**: le funzioni con GROUP BY/COUNT/SUM (revenue_service, get_top_services, get_revenue_summary) vanno adattate.
- **Impatto sulla futura app di prenotazione**: le aggregazioni per disponibilità/incassi vanno esposte via RPC.

### D4. RLS con mapping UID e schema separato

- **Motivazione**: non si può fidarsi di claim JWT; servono autorizzazioni verificabili e dati pubblici separati.
- **Vantaggi**: sicurezza verificabile, accesso anonimo limitato.
- **Svantagli**: mapping UID↔owner/collaboratori da gestire; policy più complesse.
- **Impatto sul codice esistente**: nessuna modifica di codice (vincolo).
- **Impatto sulla futura app di prenotazione**: accesso pubblico limitato a servizi/disponibilità.

### D5. Prenotazioni pubbliche via RPC (nessun Edge Function nel primo rilascio)

- **Motivazione**: le funzioni RPC sono transazionali e possono eseguire check e inserimento atomicamente.
- **Vantagli**: atomicità, controllo di sovrapposizioni, niente infrastruttura extra.
- **Svantagli**: la logica di prenotazione deve essere duplicata/concern con quella del gestionale (o condivisa).
- **Impatto sul codice esistente**: nessuna modifica di codice.
- **Impatto sulla futura app di prenotazione**: la creazione prenotazioni passa da UI a RPC.

### D6. Procedura di setup ibrida (Alembic + endpoint SQL Management API + OAuth/PAT temporanei)

- **Motivazione**: il versionamento Alembic esistente è mantenuto; il PAT temporaneo è usato solo per il setup.
- **Vantaggi**: niente credenziale amministrativa permanente; procedura automatizzabile.
- **Svantagli**: l'endpoint SQL della Management API è da verificare.
- **Impatto sul codice esistente**: `run_remote_migration_via_management_api` resta per la migrazione; per le operazioni quotidiane passa al repository Supabase.
- **Impatto sulla futura app di prenotazione**: minima.

---

## 8. Questioni ancora aperte

1. Stato ufficiale dell'endpoint `POST /v1/projects/{ref}/database/query` (Management API SQL) — da verificare con documentazione Supabase; le alternative ufficialmente supportate vanno confermate.
2. Definizione esatta del mapping UID↔titolare/collaboratori (quale tabella, chi la popola).
3. Struttura esatta dello schema API esposto (`barber_public`: viste vs tabella esterna).
4. Strategia di rate limiting per la creazione prenotazioni pubbliche.
5. Scelta dei ruoli per le funzioni `SECURITY DEFINER` (proprietario, search_path, grant EXECUTE).
6. Modalità di gestione di Edge Functions, se mai introdotte in futuro.
7. Dettagli della transazione per prenotazioni concorrenti (lock mechanism scelta).
