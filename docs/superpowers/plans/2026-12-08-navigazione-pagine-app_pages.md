# Navigazione: rinomina cartella `pages/` in `app_pages/`

> **For agentic workers:** piano d'esecuzione per il task di navigazione.

**Goal:** al rilancio dell'applicazione, quando la modalità database non è ancora configurata, il menu laterale deve mostrare esclusivamente le pagine Impostazioni e Info, senza la comparsa temporanea di tutte le altre sezioni.

**Architecture:** la cartella delle pagine viene rinominata da `pages/` a `app_pages/`; `app.py` costruisce la navigazione dinamica con `st.navigation()`/`st.Page()` puntando a `app_pages/`. Senza cartella `pages/` accanto allo script principale, Streamlit non attiva il comportamento v1 (PagesManager/legacy pages folder), quindi il menu mostra solo le pagine dichiarate in `app.py`.

**Tech Stack:** Python 3.14, Streamlit, SQLAlchemy, Alembic, pytest.

---

## Analisi (causa individuata)

- Streamlit rileva la presenza della cartella `pages/` accanto allo script principale e attiva il comportamento "v1" dei multipage apps (`PagesManager.uses_pages_directory` → `True`).
- In quel caso lo script runner esegue `_mpa_v1()`: costruisce una navigazione iniziale con la main script + una pagina per ogni `.py` in `pages/` (vedi `streamlit/runtime/scriptrunner/script_runner.py:_mpa_v1`).
- Di conseguenza, al primo rendering il menu laterale mostra tutte le sezioni della cartella `pages/`; solo al rerun, quando `st.navigation()` in `app.py` imposta `PagesManager.uses_pages_directory = False`, le sezioni "storiche" scompaiono → comparsa temporanea di ~1 secondo.
- Con la cartella rinominata (`app_pages/`), nessuna interferenza: il menu è determinato solo da `st.navigation()` in `app.py`.

Requisiti funzionali coperti: modalità non configurata → solo Impostazioni/Info; modalità locale/remota → tutte le sezioni; nessuna sezione extra visibile.

## Tasks

### Task 1: Rinomina la cartella `pages/` in `app_pages/`

**Files:**
- Rename: `pages/1_Dashboard.py` … `pages/8_Info.py` → `app_pages/1_Dashboard.py` … `app_pages/8_Info.py`

- [x] Step 1: `git mv pages app_pages` (o spostamento equivalente, con `git add`)
- [x] Step 2: rimuovere i residui non tracciati (`pages/__pycache__`, `app_pages/__pycache__`)

### Task 2: Aggiorna i percorsi delle pagine in `app.py`

**Files:**
- Modify: `app.py`

- [x] Step 1: sostituire `"pages/…"` con `"app_pages/…"` nei `st.Page(...)`
- [x] Step 2: verificare che le pagine e i titoli (e l'ordine, e `default=True` solo su Dashboard) siano invariati

### Task 3: Aggiorna i riferimenti nel resto del progetto

**Files:**
- Modify: `tests/test_remote_query_engine.py`
- Modify: `README.md`, `TODO.md`, `doc/**`, `docs/**` (eccetto il prompt della task `doc/ai-prompt/05-navigazione/prompt.md`)

- [x] Step 1: `tests/test_remote_query_engine.py`: `PROJECT_ROOT / "pages"` → `PROJECT_ROOT / "app_pages"`
- [x] Step 2: sostituzione dei riferimenti a percorsi `pages/…` → `app_pages/…`

### Task 4: Aggiungi test di navigazione

**Files:**
- Create: `tests/test_navigazione.py`

- [x] Step 1: nessuna cartella `pages/` accanto a `app.py`
- [x] Step 2: cartella `app_pages/` con i file pagina attesi
- [x] Step 3: `app.py` non fa più riferimenti a `pages/`
- [x] Step 4: costruzione della navigazione corretta in ciascun caso (modalità non configurata → solo Impostazioni/Info; locale/remoto → tutte le 8)

### Task 5: Esegui la suite di test

- [x] Step 1: pytest completo
