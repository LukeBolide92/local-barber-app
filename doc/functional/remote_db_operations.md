# Database Operations Remoto

Questo documento descrive come sono state implementate le operazioni di database in remoto, concentrandosi sulla classe `RemoteSession` contenuta in **`db/remote_session.py`**.

## Panoramica

L'obiettivo è fornire un'interfaccia **session‑compatible** che dialoghi con un database PostgreSQL remoto (via **Supabase**) invece che con un SQLite locale. Tutto il codice ORM usato localmente può essere riutilizzato perché le entità (modelli e colonne) vengono mappate dinamicamente.

## Componenti principali

### 1. `RemoteSession` (`db/remote_session.py`)

- **Costruttore** accetta un `SupabaseQueryService` (oppure ne crea uno di default). Mantiene tre state interne:
  - `_pending` – liste di inserimenti, aggiornamenti e cancellazioni da inviare a commit.
  - `_deleted` – insieme di oggetti marcati per la cancellazione.
  - `_snapshots` – snapshot delle proprietà di ogni oggetto tracciato, usato per rilevare le variazioni.

- **`execute(stmt: Select)`**  
  - Compila l'istruzione SQL con `postgresql.dialect()` e `literal_binds=True`.  
  - La funzione `_qualify` antepone lo schema `REMOTE_SCHEMA` (es. `barber_app.`) ai nomi di tabella, lasciando intatte le stringhe letterali.  
  - Esegue la query tramite `self._query.execute_sql(sql)` e restituisce un `RemoteResult`.  
  - Se la select riguarda un modello ORM noto, gli oggetti vengono **idratati** tramite `_hydrate` e le relazioni (client, service, collaborator) vengono caricate per gli appuntamenti.

- **`_qualify(sql: str) -> str`**  
  - Suddivide la SQL sulle quote `'` e applica una regex sui primi e terzi ecc. parti per sostituire i nomi delle tabelle con `REMOTE_SCHEMA.nome_tabella`.  
  - Questo assicura che tutte le tabelle siano riferite nello schema corretto sul server remoto.

- **`_compile(stmt, qualify=True) -> str`**  
  - Usa `stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})` per generare la stringa SQL con i valori letterali incorporati.  
  - Se `qualify=True`, passa il risultato attraverso `_qualify`.

### 2. Risultati e query (`RemoteResult`, `_RemoteQuery`)

- **`RemoteResult`** implementa i metodi `all()`, `scalars()`, `scalar()`, `scalar_one_or_none()`.  
  - I dati grezzi arrivano da Supabase sotto forma di dizionari o tuple; il metodo `_scalar_value` converte i valori nei tipi Python attesi (`int`, `float`, `bool`, `datetime`, `date`, `time`).

- **`_RemoteQuery`** supporta la sintassi `session.query(Model).filter(...).scalar()`, costruendo `select(entity).where(...)` internamente.

### 3. Operazioni di inserimento, aggiornamento e cancellazione

- **`add(obj)`** – salva uno snapshot dell’oggetto e appende `("insert", obj)` a `_pending`.
- **`delete(obj)`** – aggiunge l’oggetto a `_deleted` e lo rimuove da `_pending`.
- **`commit()`**  
  - Genera le query SQL necessarie:
    - `_insert_sql(obj)` – per ogni oggetto in `_pending` di tipo `"insert"` costruisce un’istruzione `INSERT` usando `REMOTE_TABLES` (tabelle mappate con lo schema remoto) e recupera il prossimo ID con `nextval(pg_get_serial_sequence(...))`.
    - `_update_sql(obj, changes)` – per gli oggetti i cui snapshot mostrano differenze, costruisce un `UPDATE ... SET … WHERE id = …`.
    - `_delete_sql(obj)` – per ogni oggetto in `_deleted`, un `DELETE FROM … WHERE id = …`.
  - Tutte le istruzioni vengono concatenate in un unico blocco transazionale `BEGIN; … COMMIT;` e inviate a Supabase in un colpo solo.
  - In caso di errore, si tenta un `ROLLBACK` esplicito (altrimenti si registra un warning) e l’eccezione viene rilanciata.
  - Dopo il commit, gli snapshot vengono refreshati (`_refresh_snapshots`) e vengono presi nuovi snapshot per gli oggetti inseriti.

- **`rollback()`** – ripristina gli oggetti agli stati catturati negli snapshot, pulisce `_pending`, `_deleted` e `_snapshots`.

- **`refresh(obj)`** – ricarica lo stato corrente di un oggetto dal database, applicando le conversioni di tipo tramite `_convert`, e aggiorna il relativo snapshot.

### 4. Caricamento relazioni (`_load_relationships`)

- Per gli appuntamenti (`Appointment`) si caricano opzionalmente le entità Client, Service e Collaborator, eseguendo query separate per gli ID necessari e costruendo mapping `id → oggetto`.  
- Questo viene chiamato automaticamente dopo un `execute` quando l’entità è `Appointment`.

### 5. Mappatura delle tabelle remote (`REMOTE_TABLES`)

- All’inizializzazione del modulo si itera su `Base.metadata.tables` e si crea una tabella `Table` remota sovrapponendo le colonne con schema `REMOTE_SCHEMA`.  
- Questo permette di generare `INSERT`, `UPDATE`, `DELETE` usando i nomi di colonna esatti del modello ORM locale, ma indirizzati al server remoto.

### 6. Conversione valori (`_convert`, `_scalar_value`)

- Gestiscono la trasformazione dei valori restituiti dal database nei tipi Python attesi (datetime con offset UTC, date/time semplici, interi, float, booleano).  
- Essenziali perché Supabase restituisce i dati in formati che possono differire da SQLite (es. timestamp con fuso orario).

## Flusso tipico di utilizzo

```python
from db.remote_session import RemoteSession
from services.supabase_query_service import SupabaseQueryService

qs = SupabaseQueryService()
session = RemoteSession(query_service=qs)

# Lettura
with session as s:
    appointments = s.execute(select(Appointment)).scalars().all()

# Scrittura
appt = Appointment(...)
session.add(appt)          # bufferizza l’inserimento
session.commit()           # invia INSERT a Supabase in transazione
```

## Perché questa progettazione?

- **Compatibilità ORM**: la classe eredita il protocollo di `sqlalchemy.orm.Session` (metodi `execute`, `get`, `query`, `add`, `delete`, `commit`, `rollback`), quindi il resto del codice (repo, services) può continuare a usare gli stessi chiamate, cambiando solo l’istanza della sessione.
- **Batch & atomicità**: le modifiche sono accumulate localmente e inviate in un unico blocco transazionale, riducendo il numero di round‑trip verso il server remoto.
- **Tracciamento changes**: gli snapshot permettono di rilevare quali colonne sono cambiate e generare solo le necessarie `UPDATE`, risparmio di banda e chiarezza su ciò che è stato modificato.
- **Relazioni lazy**: `_load_relationships` assicura che le associazioni `client`, `service`, `collaborator` siano disponibili subito dopo il caricamento di un appuntamento, senza ulteriori query da parte dell’app.

## File chiave

- **`db/remote_session.py`** – implementazione completa di `RemoteSession` e helper correlati.
- **`services/supabase_query_service.py`** – servizio che incapsula la chiamata HTTP a Supabase ed esegue la SQL restituita sotto forma di righe di dizionario.
- **`db/database.py`** – definizione del `Base` locale e del motore SQLite; `REMOTE_SCHEMA` è importato da `services/supabase_query_service.py`.
