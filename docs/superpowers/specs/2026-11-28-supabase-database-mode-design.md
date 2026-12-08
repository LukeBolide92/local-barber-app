# [Supabase Database Mode] Design

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Permettere all'utente di scegliere (e modificare) la modalità database del gestionale (locale SQLite oppure remoto Supabase), con onboarding automatico verso le impostazioni quando la scelta non è ancora stata fatta.

**Architecture:** Aggiunta di un servizio dedicato per la modalità DB + navigazione condizionale in `app.py` + flusso di scelta in `app_pages/7_Impostazioni.py`. Il salvataggio avviene in un file JSON dedicato; la migrazione viene eseguita subito dopo la scelta (locale via `init_db`, remota via bootstrap).

**Tech Stack:** Python 3.14, Streamlit, SQLAlchemy, Alembic, pytest.

---

## 1. Obiettivo

- Prima apertura dell'applicazione con modalità non ancora decisa → l'app si apre **direttamente su Impostazioni**.
- Le pagine diverse da Impostazioni **non devono essere selezionabili** finché la scelta non è stata fatta.
- Nelle Impostazioni: introduzione + scelta **locale / remota**.
- Dopo la scelta, **parte subito la migrazione** (locale → `init_db`; remota → bootstrap/migrazioni).
- Scelta **modificabile in qualsiasi momento** in Impostazioni.
- Scelta **salvabile in file** → se il file viene cancellato, si richiede nuovamente la scelta.

## 2. Requisiti (fonte: richiesta utente)

1. Prima apertura + nessuna scelta → aprire direttamente su Impostazioni.
2. In quella schermata: introduzione su come funziona l'applicativo.
3. Chiedere: database locale o remoto.
4. Scelta modificabile in qualsiasi momento (nelle Impostazioni).
5. Scelta salvabile in file (se cancellato → richiedere).
6. Scopo: impostare il gestionale in modalità locale **o** remota.
7. Se non c'è scelta → le pagine diverse da Impostazioni non devono essere selezionabili.

## 3. Requisito aggiuntivo (chiarito durante il brainstorming)

Dopo aver impostato la scelta, **deve partire la migrazione**:
- scelta **locale** → migrazione locale (`init_db` / Alembic upgrade);
- scelta **remota** → migrazione remota (bootstrap: PAT → verify → `bootstrap_database` → apply migrations).

## 4. Design

### 4.1 Stato e storage
- File di stato: `data/database_mode.json` con `{"mode": "local" | "remote"}`.
- Servizio: `services/database_mode_service.py`
  - `get_mode() -> Optional[str]`
  - `set_mode(mode: str) -> bool`
- Valori validi: `"local"`, `"remote"`. Valore assente/invalido → `None` (modalità non decisa).

### 4.2 Navigazione (`app.py`)
- Lista pagine costruita dinamicamente:
  - `None` → `[st.Page("app_pages/7_Impostazioni.py", title="Impostazioni", default=True)]`
  - `"local"` → tutte le pagine, default `1_Dashboard`
  - `"remote"` → tutte le pagine, default `1_Dashboard`

### 4.3 UI (`app_pages/7_Impostazioni.py`)
- Modalità `None`: introduzione + radio scelta + conferma.
- Modalità impostata: radio modificabile + (se remota) flusso PAT/bootstrap esistente.

### 4.4 Migrazione post-scelta
- Locale → `init_db()`.
- Remota → `bootstrap_database(project_url, pat, db_url, verify=...)`.

## 5. Decisioni

- Il file di modalità è **JSON dedicato** (non il DB SQLite) per mantenere chiari i ruoli.
- La navigazione usa `st.navigation` con lista dinamica (minimo impatto, coerente con l'esistente).

## 6. Piano successivo

Passare alla skill `writing-plans` per trasformare questo design in piano di implementazione task-by-task.

---
