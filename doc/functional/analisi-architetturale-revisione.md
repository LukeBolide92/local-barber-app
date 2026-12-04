# Revisione Critica — Analisi Architetturale (Supabase Multi-Client)

> Fonti: `doc/functional/analisi-architetturale.md` (audit originale), `doc/functional/analisi-architetturale-revisione.md` (prima revisione), prompt `doc/ai-prompt/analisi-architetturale-2.md` e `doc/ai-prompt/analisi-architetturale-3.md`.
> Scopo: risolvere le criticità finali e produrre una specifica architetturale pronta per l'approvazione.
> Nota: l'altro file (`doc/functional/analisi-architetturale.md`) resta valido dove non contraddetto; questa revisione aggiorna esclusivamente il file di revisione.

---

## 1. Separazione dell'accesso ai dati

*(contenuto invariato dalla prima revisione)*

`RemoteSession` **non** è componente definitivo dell'architettura. Può essere mantenuto temporaneamente durante la migrazione, ma non deve essere considerato parte dell'architettura definitiva.

Motivazione: la Data API Supabase non è un protocollo SQL e non può essere trattata come un normale backend PostgreSQL. `RemoteSession` traduce le istruzioni ORM in SQL grezzo e li invia all'endpoint SQL della Management API (`POST /v1/projects/{ref}/database/query`) con un PAT. Ciò:

- dipende da un endpoint non ufficialmente stabile (stato non verificabile in questo ambiente);
- richiede la persistenza di una credenziale amministrativa (PAT) per **tutte** le operazioni quotidiane, violando il vincolo "le applicazioni non devono avere credenziali PostgreSQL";
- non usa la Data API né il Supabase Python SDK, quindi non soddisfa l'obiettivo "accesso tramite le API Supabase".

### 1.2 Architettura proposta: repository pattern

- **`SQLiteRepository`** — wrappa il motore SQLAlchemy di `db/database.py` (engine/`SessionLocal`) e espone il protocollo comune (lettura, inserimento, aggiornamento, cancellazione, esecuzione di query, transazioni).
- **`SupabaseRepository`** — wrappa il client Supabase Python SDK / Data API / RPC e espone lo stesso protocollo.

Indipendenza della logica applicativa: i servizi (`client_service`, `service`, `collaborator_service`, `appointment_service`, `payment_service`, `revenue_service`) continuano a operare su un'interfaccia comune, senza conoscere né SQLite né Supabase.

### 1.3 Quali servizi possono essere mantenuti e quali devono essere adattati

| Servizio | Mantenere? | Adattamento richiesto |
|---|---|---|
| `client_service`, `service`, `collaborator_service` (CRUD + validazioni) | Sì | Adattare alla firma del repository (il repository sostituisce la "sessione" passata); la logica di business resta invariata. |
| `appointment_service` (stati, conflitti, disponibilità, transizioni) | Sì | Adattare alla firma del repository; le operazioni con JOIN espliciti e le transazioni batch vanno tradotte (vedi punto 4). |
| `payment_service` (register_payment, register_refund, quick payment) | Sì | Adattare alla firma del repository; atomicità su un singolo oggetto è già compatibile con una singola richiesta Data API. |
| `revenue_service` (aggregazioni in Python, top services con GROUP BY) | No | Adattare: le aggregate (COUNT/SUM/GROUP BY) vanno eseguite via RPC (vedi punto 5). |
| `backup_service` | Sì (solo locale) | Nessun adattamento per la prima fase; resta esclusivo della modalità locale. |

### 1.4 Ruolo di `RemoteSession`

`RemoteSession` può essere mantenuto **temporaneamente** durante la migrazione, come adapter. Non è considerato parte dell'architettura definitiva.

---

## 2. Capacità effettive della Data API (classificazione corretta)

*(contenuto invariato dalla prima revisione, con la nota di verifica su COUNT/SUM/GROUP BY nel punto 5)*

La classificazione corretta:

| Operazione | Classe | Motivazione |
|---|---|---|
| SELECT base / filtri / order di colonne | A | supportata direttamente dalla Data API |
| INSERT / UPDATE / DELETE | A | supportata direttamente dalla Data API |
| Relazioni via `joinedload` | A (con riduzione a embedding) | il Data API lo supporta tramite embedding |
| Paginazione (limit/offset) | A | parametri `limit`/`offset` |
| COUNT (con filtro semplice) | C **solo se** serve un totale rapido non ottenibile con una SELECT | la Data API non espone un'operazione COUNT; per un totale semplice la SELECT + conteggio lato client è possibile |
| SUM (senza GROUP BY) | C **solo se** il totale non può essere ottenuto con una SELECT | la Data API non espone SUM come operazione; conviene una RPC se il volume è grande |
| GROUP BY, HAVING, report complessi (con join incrociati, calcoli su più aggregate) | C (RPC obbligatoria) | richiedono funzioni RPC |
| Transazioni batch del `RemoteSession` | D | la Data API non espone transazioni multi-request |
| Transazioni atomiche di dominio (es. creazione prenotazione con controllo di sovrapposizione, completamento+pagamento) | C | richiedono una funzione RPC con transazione interna |

Evita RPC inutili: non si propongono RPC per CRUD base, filtri semplici, order di colonne singole, paginazione.

---

## 3. Sicurezza RLS — matrice completa delle autorizzazioni

### 3.1 Critica e correzione della policy collaboratore

La policy precedente non verificava che l'appuntamento appartenisse al collaboratore associato all'UID. La matrice corretta è la seguente.

### 3.2 Tabelle, ruoli e posizione

- Tabelle interne (dati privati): `barber_app.clients`, `barber_app.services`, `barber_app.collaborators`, `barber_app.appointments`.
- Tabelle di autorizzazione: `public.app_owners(user_id uuid PRIMARY KEY)`, `public.collaborator_access(user_id uuid, collaborator_id int, PRIMARY KEY(user_id, collaborator_id))`.
- Dati pubblici: viste nel schema `barber_public` (servizi pubblici). Le tabelle interne hanno RLS attivo; le viste esposte hanno grants espliciti e la policy RLS sulla tabella sorgente.

### 3.3 Matrice di autorizzazioni

Permessi: S = SELECT, I = INSERT, U = UPDATE, D = DELETE. "S (propria riga)" per il collaboratore limita l'accesso ai record assegnati.

| Tabella | Owner | Collaboratore | Anonimo | Autenticato non autorizzato |
|---|---|---|---|---|
| `clients` | S I U D | – | – | – |
| `services` | S I U D | S | S | S (solo SELECT, come dati pubblici) |
| `collaborators` | S I U D | S (solo la propria riga; nessuna I/U/D) | – | – |
| `appointments` | S I U D | S (solo le righe assegnate al suo collaboratore_id), I, U, D solo su quelle righe | – | – |

### 3.4 Policy di esempio (appuntamenti)

```sql
-- Titolare: pieni diritti
CREATE POLICY "appointments owner full access" ON barber_app.appointments
  USING (EXISTS (SELECT 1 FROM public.app_owners o WHERE o.user_id = auth.uid()))
  WITH CHECK (EXISTS (SELECT 1 FROM public.app_owners o WHERE o.user_id = auth.uid()));

-- Collaboratore: solo le righe assegnate a lui (app.collaborator_id = ca.collaborator_id)
CREATE POLICY "appointments collaborator limited access"
ON barber_app.appointments
USING (
  EXISTS (
    SELECT 1
    FROM public.collaborator_access ca
    JOIN barber_app.appointments a ON a.collaborator_id = ca.collaborator_id
    WHERE ca.user_id = auth.uid()
  )
)
WITH CHECK (
  EXISTS (
    SELECT 1
    FROM public.collaborator_access ca
    JOIN barber_app.appointments a ON a.collaborator_id = ca.collaborator_id
    WHERE ca.user_id = auth.uid()
  )
);
```

Le stesse logiche per `clients`, `services` e `collaborators` (per `services` la policy di lettura pubblica è `FOR SELECT TO anon, authenticated USING (true)`; le scritture sono solo per owner).

### 3.5 Attivazione RLS e test automatici per ogni ruolo

Ogni tabella interna richiede `ENABLE ROW LEVEL SECURITY` e policy esplicite per SELECT/INSERT/UPDATE/DELETE. Test automatici RLS richiesti:

- Owner: può SELECT/INSERT/UPDATE/DELETE su tutte le tabelle interne.
- Collaboratore autorizzato: SELECT solo su `services`; su `collaborators` e `appointments` solo le righe assegnate a lui; nessuna INSERT/UPDATE/DELETE su righe altrui.
- Anonimo: SELECT solo su `services` (dati pubblici).
- Utente autenticato non autorizzato: nessun accesso a dati privati (solo SELECT su `services`).

---

## 4. Correzione delle funzioni RPC

### 4.1 Architettura delle RPC

- Le funzioni **amministrative** (del gestionale) restano nello schema interno `barber_app`; i privilegi EXECUTE non sono concessi a `anon`/`authenticated`.
- Le funzioni per la **app prenotazioni** (es. `fn_create_public_appointment`, `fn_public_services`) sono collocate nello schema esposto (`barbar_public` o schema dedicato), così sono realmente invocabili dall'app pubblica.
- Preferisco **SECURITY INVOKER**: la funzione esegue con i privilegi del chiamante; la sicurezza si garantisce tramite RLS e controlli espliciti. Se SECURITY DEFINER è necessario, deve essere documentato: `SET search_path` a schema vuoto/nome qualificati, proprietario a un ruolo di servizio con privilegi minimi, `GRANT EXECUTE` esplicito, nessun dynamic SQL con input utente.

### 4.2 Correzione di `fn_create_public_appointment`

Niente `RETURNS trigger`. Tipo di ritorno appropriato: `SETOF` (una o più righe) o singolo record (`appointments`). Esempio:

```sql
CREATE OR REPLACE FUNCTION barber_public.fn_create_public_appointment(
  p_service_id int,
  p_collaborator_id int,
  p_date date,
  p_start time,
  p_duration_minutes int,
  p_notes text
)
RETURNS SETOF barber_app.appointments
LANGUAGE plpgsql
SECURITY INVOKER
AS $$
DECLARE
  v_appt_id int;
BEGIN
  -- 1. validazioni input: date presente, durata > 0, service_id/collaborator_id esistenti
  -- 2. controlli: collaboratore attivo, intervallo nel turno, giorno di lavoro,
  --    nessuna sovrapposizione con appuntamenti BOOKED (range overlap)
  -- 3. INSERT atomico (tutto nella transazione della funzione)
  INSERT INTO barber_app.appointments (...)
  VALUES (...)
  RETURNING id INTO v_appt_id;

  RETURN QUERY
  SELECT a.* FROM barber_app.appointments a
  WHERE a.id = v_appt_id;
END;
$$;

GRANT EXECUTE ON FUNCTION barber_public.fn_create_public_appointment(int, int, date, time, int, text)
  TO anon, authenticated;
```

### 4.3 Concordità delle prenotazioni (sostituisce il lock globale)

Il lock globale `pg_advisory_xact_lock(hashtext('appointment_conflict'))` è troppo generico. Soluzione:

- Lock per collaboratore e giorno: `pg_advisory_xact_lock(hashtext(collaborator_id || ':' || date))` (o equivalente) per evitare che due transazioni valutino lo stesso (collaboratore, data).
- Controllo atomico delle sovrapposizioni: all'interno della stessa transazione, `EXISTS (SELECT 1 FROM appointments e WHERE e.collaborator_id = ... AND e.date = ... AND e.status = 'BOOKED' AND range overlap)` — le righe che bloccano uno slot sono solo quelle con stato `BOOKED` (come nel codice attuale).
- Durata del servizio: ogni appuntamento ha durata (`duration_minutes`, dal servizio o stored); l'overlap usa gli intervalli `[start, start + duration)`.
- Orari lavorativi e pause: il RPC verifica che l'intervallo `[start, start + duration)` rientri nel turno (`start_time <= start` e `start + duration <= end_time`) e che la data sia tra i giorni di `work_days`.
- Fuso orario: le date/times sono valori "locali" (senza fuso); nessuna conversione.

---

## 5. Aggregazioni Data API (verifica finale)

*(contenuto invariato dalla prima revisione, con la precisazione che COUNT e SUM non sono automaticamente RPC obbligatorie)*

- COUNT: PostgREST non espone un'operazione COUNT; per un totale semplice la SELECT + conteggio lato client è possibile.
- SUM: non supportato nativamente; serve RPC solo se il totale non può essere ottenuto con una SELECT.
- GROUP BY, HAVING, report complessi (join incrociati, calcoli su più aggregate) → RPC obbligatoria.

---

## 6. Prenotazioni pubbliche e protezione dagli abusi

### 6.1 Confronto A vs B

- **A. RPC pubblica diretta** (senza CAPTCHA): semplice, basso costo/complessità; ma vulnerabile a spam/abuso e a richieste automatizzate.
- **B. Edge Function con verifica CAPTCHA e invocazione RPC**: più sicuro contro spam/abuso; richiede infrastruttura di verifica esterna (CAPTCHA/Turnstile) e una funzione Edge.

### 6.2 Valutazione concreta

- **CAPTCHA o Cloudflare Turnstile**: consigliato per la creazione di prenotazioni (primo rilascio: valutare Turnstile, che è gratuita e non richiede account).
- **Rate limiting**: distinguere i limiti di Supabase Auth, Management API e Data API. Per la creazione di prenotazioni: limitare le richieste alla Data API/RPC (es. max N richieste/minuto per IP/utente anonimo).
- **Validazione lato server**: obbligatoria (la RPC valida date, orari, durata, collaboratore, sovrapposizioni).
- **Protezione da richieste automatizzate**: rate limiting + validazione.
- **Limitazione dei dati restituiti**: la RPC pubblica restituisce solo dati pubblici (servizi, disponibilità).
- **Protezione contro enumerazione**: le funzioni RPC non devono rivelare dati privati; i permessi RLS limitano l'accesso.

---

## 7. Onboarding e gestione utenti

### 7.1 Primo titolare

Flusso:

1. Registrazione tramite Supabase Auth (signup).
2. Bootstrap atomico del primo owner: in una transazione, inserire l'UID nel record `public.app_owners` e chiudere definitivamente il bootstrap (flag `bootstrap_completed = true`). Da questo momento il bootstrap non è più eseguibile: tentativi di aggiungere un secondo owner sono rifiutati (PK su `app_owners.user_id`).
Protezione da registrazioni concorrenti e tentativi di acquisizione del ruolo owner: `app_owners` ha vincolo di unica riga; il bootstrap atomico impedisce due titolari.

### 7.2 Collaboratori

Flusso:

1. Il titolare crea un invito: token casuale (es. `secrets.token_urlsafe`), monouso, con scadenza (es. 24h).
2. Il token è conservato nel database **solo come hash** (es. SHA-256) nella tabella `public.invites` (col: token_hash, esito, scadenza, usato).
3. Il collaboratore completa la registrazione tramite Supabase Auth (signup/login) e, in un riscatto atomico: l'utente Auth viene associato a un record `collaborators` (o a un record `collaborator_access` con l'UID), e l'invito viene marcato usato/rimosso.
4. Revoca degli accessi: il titolare può disattivare/rimuovere la collaborazione (aggiornare lo stato o rimuovere la riga in `collaborator_access`).

---

## 8. Hosting dell'app di prenotazione

Supabase non ospita automaticamente il frontend web personalizzato. Opzioni:

- Widget incorporabile nel sito del barbiere (iframe).
- Hosting statico esterno (es. Cloudflare Pages/Netlify per una SPA/pagina).
- Pagina di prenotazione dedicata (dominio dedicato).

Preferenza: soluzione che non richieda al barbiere infrastrutture o configurazioni tecniche complesse → widget incorporabile o hosting statico esterno semplice. Non introdurre un backend centrale obbligatorio: il backend resta Supabase (Data API/RPC).

---

## 9. Migrazioni (verifica concreta)

- OAuth Management API: non è la via per creare/riprendere progetti (è per OAuth); le operazioni di gestione progetti si fanno via Management API REST con credenziali di servizio.
- PAT scoped temporanei: già usato per il setup; va essere scaduto/rimosso (vincolo: nessuna credenziale amministrativa permanente).
- Supabase CLI: possibile per migrazioni locali/remote (`supabase db push`).
- Endpoint SQL sperimentale: `POST /v1/projects/{ref}/database/query` è usato oggi from codice, ma il suo stato è da verificare con documentazione Supabase.
- Procedure di deployment automatico da Windows: esistente (pagina Impostazioni + servizi); va estesa con verifica automatica finale.
Non considerare risolto il problema delle migrazioni finché non è identificato un percorso concretamente utilizzabile.

---

## 10. Decisioni aggiornate

Ogni decisione riporta: Motivazione, Vantaggi, Svantagli, Impatto sul codice e sulla manutenzione.

### D1. RemoteSession non è componente definitivo
- Motivazione: dipende dall'endpoint SQL della Management API con PAT; la Data API non è un protocollo SQL.
- Vantaggi: elimina la dipendenza da endpoint non stabile e credenziale amministrativa permanente.
- Svantagli: richiede un periodo di migrazione con RemoteSession come adapter.
- Impatto sul codice: nessuna modifica di codice (vincolo); RemoteSession resta come adapter temporaneo.
- Impatto sulla manutenzione: riduzione delle complessità legate a SQL passthrough.

### D2. Architettura repository (SQLiteRepository / SupabaseRepository)
- Motivazione: separazione tra logica applicativa e accesso ai dati.
- Vantaggi: riuso della logica applicativa su SQLite e Supabase.
- Svantagli: due implementazioni del repository da mantenere; protocollo stabile.
- Impatto sul codice: i servizi ricevono il repository al posto della "sessione"; nessuna modifica di logica di business.
- Impatto sulla manutenzione: da mantenere il protocollo repository.

### D3. Matrice RLS completa (Owner, Collaboratore, Anonimo, Autenticato non autorizzato)
- Motivazione: non si può fidarsi di claim JWT; autorizzazioni verificabili e dati pubblici separati.
- Vantaggi: sicurezza verificabile, accesso anonimo limitato, policy che verificano l'appartenenza reale.
- Svantagli: policy più complesse; test RLS necessari.
- Impatto sul codice: nessuna modifica di codice (vincolo).
- Impatto sulla manutenzione: policy da definire e testare.

### D4. Architettura delle RPC (funzioni pubbliche in schema esposto, SECURITY INVOKER)
- Motivazione: atomicità delle prenotazioni e aggregazioni; invocabilità dall'app pubblica; privilegi espliciti.
- Vantaggi: atomicità, niente infrastruttura extra.
- Svantagli: la logica di prenotazione deve essere condivisa/concern con il gestionale.
- Impatto sul codice: nessuna modifica di codice.
- Impatto sulla manutenzione: funzioni RPC da mantenere.

### D5. Concorrenza delle prenotazioni (lock per collaboratore/giorno + controllo atomico di sovrapposizioni)
- Motivazione: impedire prenotazioni concorrenti sullo stesso intervallo senza bloccare tutto.
- Vantaggi: granularità; niente blocchi inutili.
- Svantagli: controllo di sovrapposizioni più complesso da implementare.
- Impatto sul codice: le funzioni RPC di prenotazione devono implementare il controllo.
- Impatto sulla manutenzione: da testare per concorrenza.

### D6. Onboarding con inviti monouso (hash) e bootstrap atomico del primo owner
- Motivazione: niente credenziale amministrativa permanente; protezione da registrazioni concorrenti.
- Vantaggi: sicurezza; nessun service_role key nei client.
- Svantagli: complessità di gestione degli inviti.
- Impatto sul codice: nessuna modifica di codice.
- Impatto sulla manutenzione: flusso di onboarding da documentare/testare.

### D7. Strategia anti-abuso (Turnstile + rate limiting lato API)
- Motivazione: protezione da spam e richieste automatiche.
- Vantaggi: riduzione di abusi; costi contenuti (Turnstile gratuita).
- Svantagli: aggiunge una dipendenza esterna (Turnstile) per la creazione prenotazioni.
- Impatto sul codice: nessuna modifica di codice.
- Impatto sulla manutenzione: da valutare (opzionale nel primo rilascio).

### D8. Hosting frontend separato (widget o hosting statico)
- Motivazione: Supabase non ospita frontend custom.
- Vantaggi: nessuna infrastruttura per il barbiere.
- Svantagli: il barbiere deve integrare il widget o usare un hosting statico.
- Impatto sul codice: nessuna modifica di codice.
- Impatto sulla manutenzione: hosting esterno da gestire.

---

## 11. Questioni ancora aperte

1. Stato ufficiale dell'endpoint `POST /v1/projects/{ref}/database/query` (Management API SQL) — da verificare con documentazione Supabase.
2. Definizione esatta del mapping UID↔titolare/collaboratori.
3. Struttura esatta dello schema API esposto (`barber_public`: viste vs tabella esterna).
4. Strategia di rate limiting per la creazione prenotazioni pubbliche (limiti concreti per Auth, Management API, Data API).
5. Scelta dei ruoli per le funzioni `SECURITY DEFINER` (se mai necessarie).
6. Modalità di gestione di Edge Functions, se mai introdotte in futuro.
7. Dettagli della transazione per prenotazioni concorrenti (lock mechanism scelta: per collaboratore/giorno).
8. Formato esatto degli inviti (token, scadenza, hash, tabella `inviti`).
9. Gestione delle pause negli orari lavorativi (non modellato nel DB).
10. Trattamento delle prenotazioni pubbliche nel modello dati (collegamento con `appointments`, `client_id` nullable, etc.).
