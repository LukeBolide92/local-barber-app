# Piano: Flusso migrazione remota — check stato + run next

Data: 2026-11-29
Fase: 9 (Supabase Auto Bootstrap — completamento)
Tipo: pianificazione esecutiva

## Obiettivo

Unico metodo (`run_remote_migration_via_management_api`) per la configurazione remota
che, dato un progetto Supabase:

1. Verifica se lo **schema** `barber_app` esiste (se no → lo crea).
2. Verifica se la tabella **`alembic_version`** esiste (se no → da creare).
3. Legge l'ultima versione applicata da `alembic_version`.
4. Determina il **prossimo script di migrazione** da eseguire:
   - versione presente → migra da quella versione a `head`;
   - versione assente → migra da `base` a `head`.

## Requisiti / vincoli

- SQL generato deve essere **pulito** (no `BEGIN`, no `COMMIT`, no `RETURNING`).
- Unico punto di ingresso per la migrazione remota via Management API.
- Errori gestiti con `SupabaseBootstrapError` (mai token esposto).

## Passi previsti

1. Query Management API:
   `SELECT version_num FROM barber_app.alembic_version;`
2. Se risposta OK → estrae versione → target = `<version>:head`.
3. Se nessuna versione / errore → target = `base:head`.
4. `command.upgrade(cfg, target, sql=True)` → SQL.
5. Pulizia SQL (remove `RETURNING ...`).
6. POST schema (`CREATE SCHEMA IF NOT EXISTS barber_app;`) + POST migrazione.

## Criteri di completamento

- Metodo unificato implementato con logica check-version + run-next.
- SQL pulito.
- Suite verde.

## Esito (esecuzione corrente)

- Metodo implementato e verificato.
- SQL pulito.
- Suite: **95 passed**.
- Commit: `4e08f8d`.
