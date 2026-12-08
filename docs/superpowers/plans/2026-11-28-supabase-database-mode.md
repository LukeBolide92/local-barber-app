# [Supabase Database Mode] Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Permettere la scelta della modalità database (locale/remoto) con onboarding automatico verso le impostazioni e esecuzione della migrazione subito dopo la scelta.

**Architecture:** Servizio dedicato (`database_mode_service`) + navigazione condizionale in `app.py` + flusso UI in `app_pages/7_Impostazioni.py`.

**Tech Stack:** Python 3.14, Streamlit, SQLAlchemy, Alembic, pytest.

---

## Tasks

### Task 1: Add database mode service

**Files:**
- Create: `services/database_mode_service.py`
- Create: `tests/test_database_mode_service.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_database_mode_service.py
from services.database_mode_service import get_mode, set_mode

def test_get_mode_returns_none_when_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr("services.database_mode_service.Path", lambda *a, **k: tmp_path)
    ...
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/Scripts/python.exe -m pytest tests/test_database_mode_service.py -q`
Expected: FAIL (modulo non esistente)

- [ ] **Step 3: Implement service**

```python
# services/database_mode_service.py
import json
import logging
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)
MODE_FILE_NAME = "database_mode.json"
_VALID_MODES = ("local", "remote")


def get_mode() -> Optional[str]:
    app_root = Path(__file__).resolve().parent.parent
    mode_file = app_root / "data" / MODE_FILE_NAME
    if not mode_file.exists():
        return None
    try:
        data = json.loads(mode_file.read_text(encoding="utf-8"))
        mode = data.get("mode") if isinstance(data, dict) else None
        return mode if mode in _VALID_MODES else None
    except Exception:
        return None


def set_mode(mode: str) -> bool:
    if mode not in _VALID_MODES:
        return False
    app_root = Path(__file__).resolve().parent.parent
    mode_file = app_root / "data" / MODE_FILE_NAME
    try:
        mode_file.parent.mkdir(parents=True, exist_ok=True)
        mode_file.write_text(json.dumps({"mode": mode}), encoding="utf-8")
        return True
    except Exception:
        return False
```

- [ ] **Step 4: Run tests and make them pass**

Run: `.venv/Scripts/python.exe -m pytest tests/test_database_mode_service.py -q`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add services/database_mode_service.py tests/test_database_mode_service.py
git commit -m "feat: fase 9 - servizio modalita database locale/remoto"
```

### Task 2: Conditional navigation in `app.py`

**Files:**
- Modify: `app.py`

- [ ] **Step 1: Update navigation**

```python
import streamlit as st
from db.database import init_db
from services.database_mode_service import get_mode

st.set_page_config(...)

init_db()

mode = get_mode()

if mode is None:
    pg = st.navigation([
        st.Page("app_pages/7_Impostazioni.py", title="Impostazioni", default=True),
    ])
elif mode == "remote":
    pg = st.navigation([
        st.Page("app_pages/1_Dashboard.py", title="Dashboard", default=True),
        st.Page("app_pages/2_Appuntamenti.py", title="Appuntamenti"),
        st.Page("app_pages/3_Clienti.py", title="Clienti"),
        st.Page("app_pages/4_Servizi.py", title="Servizi"),
        st.Page("app_pages/5_Collaboratori.py", title="Collaboratori"),
        st.Page("app_pages/6_Incassi.py", title="Incassi"),
        st.Page("app_pages/7_Impostazioni.py", title="Impostazioni"),
    ])
else:
    pg = st.navigation([
        st.Page("app_pages/1_Dashboard.py", title="Dashboard", default=True),
        st.Page("app_pages/2_Appuntamenti.py", title="Appuntamenti"),
        st.Page("app_pages/3_Clienti.py", title="Clienti"),
        st.Page("app_pages/4_Servizi.py", title="Servizi"),
        st.Page("app_pages/5_Collaboratori.py", title="Collaboratori"),
        st.Page("app_pages/6_Incassi.py", title="Incassi"),
        st.Page("app_pages/7_Impostazioni.py", title="Impostazioni"),
    ])

pg.run()
```

- [ ] **Step 2: Verify**

Run full test suite; confirm no regressions.

- [ ] **Step 3: Commit**

```bash
git add app.py
git commit -m "feat: fase 9 - navigazione condizionale in base alla modalita"
```

### Task 3: Settings UI – introduzione + scelta modalità

**Files:**
- Modify: `app_pages/7_Impostazioni.py`

- [ ] **Step 1: Import del servizio modalità**

Add to imports:
```python
from services.database_mode_service import get_mode, set_mode
```

- [ ] **Step 2: Blocco scelta (modalità None)**

Dopo `st.subheader("Impostazioni")` e prima dei tab, aggiungere:
```python
mode = get_mode()
if mode is None:
    st.markdown("**Introduzione** – ... spiegazione gestionale ...")
    selected_mode = st.radio("Modalità database", options=["local", "remote"])
    if st.button("Conferma scelta", type="primary"):
        if set_mode(selected_mode):
            if selected_mode == "local":
                init_db()
            st.rerun()
```

- [ ] **Step 3: Blocco scelta (modalità impostata)**

```python
else:
    selected_mode = st.radio("Modalità database", options=["local", "remote"])
    if st.button("Salva modalità"):
        if set_mode(selected_mode):
            st.rerun()
```

- [ ] **Step 4: Verifica e commit**

- [ ] **Step 5: Commit**

### Task 4: Esecuzione migrazione post-scelta

**Files:**
- Modify: `app_pages/7_Impostazioni.py` (e/o servizio bootstrap)

- [ ] **Step 1: Local choice → `init_db()`**

Dopo `set_mode("local")`: chiamare `init_db()`.

- [ ] **Step 2: Remote choice → `bootstrap_database(...)`**

Dopo la conferma remota (PAT → verify → bootstrap): chiamare `bootstrap_database(project_url, pat, db_url, verify=...)` che applica le migrazioni; salvare modalità `"remote"`.

- [ ] **Step 3: Commit**

### Task 5: Full test suite

- [ ] **Step 1: Run full suite**

Command: `.venv/Scripts/python.exe -m pytest tests/ -q`
Expected: all pass.

- [ ] **Step 2: Commit**

---

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-11-28-supabase-database-mode.md`. Two execution options:

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
