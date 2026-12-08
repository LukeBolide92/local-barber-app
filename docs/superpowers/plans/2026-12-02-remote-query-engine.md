# Remote Query Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** far funzionare tutte le query dei servizi in modalità remota tramite Supabase Management API + PAT salvato, mantenendo invariato il comportamento locale.

**Architecture:** `get_session()` diventa un dispatcher: in locale restituisce la Session SQLAlchemy attuale, in remoto una `RemoteSession` con la stessa interfaccia usata dai servizi. `RemoteSession` compila le statement in SQL Postgres sullo schema `barber_app`, passa da un solo client HTTP (`SupabaseQueryService`) e bufferizza le scritture in un blocco transazionale unico.

**Tech Stack:** Python 3.14, SQLAlchemy 2, Alembic, Streamlit, pytest, `requests`, `keyring`.

---

## Struttura file

- Crea `services/supabase_query_service.py`: client HTTP + credenziali + errori.
- Crea `db/remote_session.py`: facciata Session + compilazione SQL + idratazione + buffer scritture.
- Crea `tests/test_supabase_query_service.py`, `tests/test_remote_session.py`, `tests/test_remote_query_engine.py`.
- Modifica `db/database.py`: dispatcher in `get_session()`.
- Modifica `app.py`: niente `init_db()` in remoto.
- Modifica `app_pages/7_Impostazioni.py`: tab locale disabilitata in remoto.

---

### Task 1: Client HTTP delle query remote

**Files:**
- Create: `services/supabase_query_service.py`
- Test: `tests/test_supabase_query_service.py`

- [ ] **Step 1: Scrivi i test che falliscono**

```python
# tests/test_supabase_query_service.py
import pytest

import services.supabase_query_service as mod


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeHttp:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


@pytest.fixture()
def saved_vault(monkeypatch):
    monkeypatch.setattr(mod, "list_saved_project_refs", lambda: ["ref123"])
    monkeypatch.setattr(mod, "read_pat", lambda ref: "secret-pat-123")


def test_execute_sql_sends_pat_only_in_authorization_header(saved_vault):
    http = FakeHttp(FakeResponse(200, {"rows": [{"id": 1}]}))
    service = mod.SupabaseQueryService(http=http)

    rows = service.execute_sql("SELECT 1")

    assert rows == [{"id": 1}]
    url, kwargs = http.calls[0]
    assert url == "https://api.supabase.com/v1/projects/ref123/database/query"
    assert kwargs["headers"] == {"Authorization": "Bearer secret-pat-123"}
    assert kwargs["json"] == {"query": "SELECT 1"}
    assert "secret-pat-123" not in url


def test_execute_sql_accepts_plain_list_response(saved_vault):
    http = FakeHttp(FakeResponse(200, [{"count": 3}]))
    service = mod.SupabaseQueryService(http=http)

    assert service.execute_sql("SELECT count(*)") == [{"count": 3}]


def test_missing_pat_raises_credentials_error(monkeypatch):
    monkeypatch.setattr(mod, "list_saved_project_refs", lambda: ["ref123"])
    monkeypatch.setattr(mod, "read_pat", lambda ref: None)
    service = mod.SupabaseQueryService(http=FakeHttp(FakeResponse()))

    with pytest.raises(mod.SupabaseCredentialsError, match="Credenziali Supabase mancanti"):
        service.execute_sql("SELECT 1")


def test_no_saved_project_raises_credentials_error(monkeypatch):
    monkeypatch.setattr(mod, "list_saved_project_refs", lambda: [])
    service = mod.SupabaseQueryService(http=FakeHttp(FakeResponse()))

    with pytest.raises(mod.SupabaseCredentialsError):
        service.execute_sql("SELECT 1")


def test_401_error_is_redacted(saved_vault):
    http = FakeHttp(FakeResponse(401, text="token secret-pat-123 non valido"))
    service = mod.SupabaseQueryService(http=http)

    with pytest.raises(mod.SupabaseCredentialsError) as exc:
        service.execute_sql("SELECT 1")

    assert "secret-pat-123" not in str(exc.value)


def test_500_error_is_redacted(saved_vault):
    http = FakeHttp(FakeResponse(500, text="errore con secret-pat-123"))
    service = mod.SupabaseQueryService(http=http)

    with pytest.raises(mod.SupabaseQueryError) as exc:
        service.execute_sql("SELECT 1")

    assert "secret-pat-123" not in str(exc.value)
```

- [ ] **Step 2: Verifica che i test falliscano**

Run: `.venv/Scripts/python.exe -m pytest tests/test_supabase_query_service.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'services.supabase_query_service'`.

- [ ] **Step 3: Implementa il client**

```python
# services/supabase_query_service.py
"""Client HTTP per le query operative su Supabase Management API.

Il PAT viene letto dal vault e inviato solo nell'header Authorization.
Nessun PAT finisce in URL, body, log o messaggi di errore.
"""

import logging
from typing import Optional

import requests
from requests.exceptions import RequestException

from services.supabase_credential_service import (
    CredentialStoreUnavailableError,
    list_saved_project_refs,
    read_pat,
)
from utils.supabase import mask_token, redact_secrets

logger = logging.getLogger(__name__)

SUPABASE_MANAGEMENT_API_URL = "https://api.supabase.com"
REMOTE_SCHEMA = "barber_app"
DEFAULT_TIMEOUT = 120


class SupabaseQueryError(RuntimeError):
    """Errore durante una query remota."""


class SupabaseCredentialsError(SupabaseQueryError):
    """Credenziali remote mancanti, non disponibili o non autorizzate."""


def _resolve_project_ref(project_ref: Optional[str]) -> Optional[str]:
    if project_ref:
        return project_ref
    try:
        refs = list_saved_project_refs()
    except Exception:
        return None
    return refs[-1] if refs else None


def _read_token(project_ref: str) -> Optional[str]:
    try:
        return read_pat(project_ref)
    except (CredentialStoreUnavailableError, Exception):
        return None


def _parse_rows(response) -> list[dict]:
    if response.status_code == 204:
        return []
    try:
        data = response.json()
    except ValueError:
        return []
    if isinstance(data, dict):
        rows = data.get("rows")
        return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    if isinstance(data, list):
        return [row for row in data if isinstance(row, dict)]
    return []


class SupabaseQueryService:
    """Esegue SQL remoto tramite Management API usando il PAT salvato."""

    def __init__(
        self,
        project_ref: Optional[str] = None,
        http=None,
        verify: bool = False,
        timeout: int = DEFAULT_TIMEOUT,
    ) -> None:
        self.project_ref = _resolve_project_ref(project_ref)
        self._http = http or requests
        self.verify = verify
        self.timeout = timeout

    def execute_sql(self, sql: str) -> list[dict]:
        if not self.project_ref:
            raise SupabaseCredentialsError("Credenziali Supabase mancanti: progetto non configurato.")

        pat = _read_token(self.project_ref)
        if not pat:
            raise SupabaseCredentialsError(
                "Credenziali Supabase mancanti o scadute, aggiornale in Impostazioni "
                f"(progetto {mask_token(self.project_ref)})."
            )

        url = f"{SUPABASE_MANAGEMENT_API_URL}/v1/projects/{self.project_ref}/database/query"
        try:
            response = self._http.post(
                url,
                headers={"Authorization": f"Bearer {pat}"},
                json={"query": sql},
                timeout=self.timeout,
                verify=self.verify,
            )
        except RequestException as exc:
            raise SupabaseQueryError(
                f"Impossibile connettersi a Supabase: {redact_secrets(str(exc), pat)}"
            ) from exc

        if response.status_code in (200, 201, 204):
            return _parse_rows(response)

        detail = redact_secrets(getattr(response, "text", ""), pat).strip()
        if response.status_code in (401, 403):
            raise SupabaseCredentialsError(
                f"Credenziali Supabase scadute o non autorizzate, aggiornale in Impostazioni. {detail}".strip()
            )
        if response.status_code == 404:
            raise SupabaseQueryError(f"Progetto Supabase non trovato. {detail}".strip())
        raise SupabaseQueryError(
            f"Errore Supabase (HTTP {response.status_code}). {detail}".strip()
        )
```

- [ ] **Step 4: Verifica che i test passino**

Run: `.venv/Scripts/python.exe -m pytest tests/test_supabase_query_service.py -v`
Expected: 6 passed.

- [ ] **Step 5: Commit**

```bash
git add services/supabase_query_service.py tests/test_supabase_query_service.py
git commit -m "feat: client query Supabase via Management API con PAT dal vault"
```

---

### Task 2: RemoteSession — lettura e idratazione

**Files:**
- Create: `db/remote_session.py`
- Test: `tests/test_remote_session.py`

- [ ] **Step 1: Scrivi i test della lettura**

```python
# tests/test_remote_session.py
from datetime import date, time

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from db.remote_session import RemoteSession
from models import Appointment, Client, Service


class FakeQueryService:
    def __init__(self, matching_rows=None):
        self.matching_rows = matching_rows or []
        self.calls = []

    def execute_sql(self, sql):
        self.calls.append(sql)
        for needle, rows in self.matching_rows:
            if needle in sql:
                return rows
        return []


def test_select_client_hydrates_model_and_qualifies_schema():
    query = FakeQueryService([
        ("FROM barber_app.clients", [{"id": 1, "name": "Mario", "phone": "333", "email": None}]),
    ])
    session = RemoteSession(query)

    clients = session.execute(select(Client).order_by(Client.name)).scalars().all()

    assert len(clients) == 1
    assert isinstance(clients[0], Client)
    assert clients[0].name == "Mario"
    assert clients[0].email is None
    assert "FROM barber_app.clients" in query.calls[0]


def test_select_appointment_hydrates_dates_and_relationships():
    query = FakeQueryService([
        ("FROM barber_app.clients WHERE", [{"id": 7, "name": "Mario", "phone": "333", "email": None}]),
        ("FROM barber_app.services WHERE", [{"id": 3, "name": "Taglio", "duration_minutes": 30, "price": 20.0}]),
        ("FROM barber_app.collaborators WHERE", []),
        ("FROM barber_app.appointments", [{
            "id": 10,
            "client_id": 7,
            "service_id": 3,
            "collaborator_id": 99,
            "date": "2026-12-02",
            "time": "10:30:00",
            "notes": "nota",
            "status": "BOOKED",
            "payment_status": "UNPAID",
            "amount_paid": None,
            "payment_datetime": None,
            "payment_method": None,
            "price": 20.0,
            "duration_minutes": 30,
        }]),
    ])
    session = RemoteSession(query)
    stmt = select(Appointment).options(joinedload(Appointment.client), joinedload(Appointment.service))

    appointments = session.execute(stmt).scalars().all()

    appt = appointments[0]
    assert appt.date == date(2026, 12, 2)
    assert appt.time == time(10, 30)
    assert appt.client.name == "Mario"
    assert appt.service.name == "Taglio"
    assert appt.collaborator is None


def test_scalar_count_is_converted_to_int():
    query = FakeQueryService([("count(", [{"count_1": "4"}])])
    session = RemoteSession(query)

    total = session.execute(
        select(func.count(Appointment.id)).where(Appointment.status == "BOOKED")
    ).scalar()

    assert total == 4
    assert "FROM barber_app.appointments" in query.calls[0]


def test_multi_column_select_returns_indexable_rows():
    query = FakeQueryService([("GROUP BY", [{
        "service_id": 3,
        "service_name": "Taglio",
        "service_count": "2",
        "total_revenue": "40.0",
    }])])
    session = RemoteSession(query)

    rows = session.execute(
        select(
            Appointment.service_id.label("service_id"),
            Service.name.label("service_name"),
            func.count(Appointment.id).label("service_count"),
            func.coalesce(func.sum(Appointment.amount_paid), 0.0).label("total_revenue"),
        ).join(Service, Appointment.service_id == Service.id).group_by(
            Appointment.service_id, Service.name
        )
    ).all()

    assert rows[0][0] == 3
    assert rows[0][1] == "Taglio"
    assert rows[0][2] == 2
    assert rows[0][3] == 40.0


def test_get_and_query_count():
    query = FakeQueryService([
        ("FROM barber_app.clients WHERE", [{"id": 1, "name": "Mario", "phone": "333", "email": None}]),
        ("count(", [{"count_1": 1}]),
    ])
    session = RemoteSession(query)

    client = session.get(Client, 1)
    total = session.query(func.count(Client.id)).filter(Client.name == "Mario").scalar()

    assert client.name == "Mario"
    assert total == 1
```

- [ ] **Step 2: Verifica che i test falliscano**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_session.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'db.remote_session'`.

- [ ] **Step 3: Implementa la facciata (parte lettura)**

```python
# db/remote_session.py
"""Session remota: interfaccia Session-compatible supportata dai servizi.

Le select vengono compilate in SQL PostgreSQL sullo schema barber_app e
eseguite tramite SupabaseQueryService. Le righe sono convertite negli stessi
modelli ORM usati in locale. Le scritture sono bufferizzate (Task 3).
"""

import logging
import re
from datetime import date, datetime, time
from typing import Optional

from sqlalchemy import Column, MetaData, Table, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.sql import Select

from db.database import Base
from services.supabase_query_service import REMOTE_SCHEMA, SupabaseQueryService

logger = logging.getLogger(__name__)

_TABLE_NAMES = re.compile(r"\b(clients|services|collaborators|appointments)\b")

REMOTE_METADATA = MetaData()
REMOTE_TABLES: dict[str, Table] = {}
for _name, _table in Base.metadata.tables.items():
    _remote = Table(_name, REMOTE_METADATA, schema=REMOTE_SCHEMA)
    for _column in _table.columns:
        _remote.append_column(
            Column(
                _column.name,
                _column.type,
                primary_key=_column.primary_key,
                nullable=_column.nullable,
            )
        )
    REMOTE_TABLES[_name] = _remote


def _qualify(sql: str) -> str:
    """Prefissa i nomi delle tabelle, lasciando intatte le stringhe letterali."""
    parts = sql.split("'")
    for index in range(0, len(parts), 2):
        parts[index] = _TABLE_NAMES.sub(rf"{REMOTE_SCHEMA}.\1", parts[index])
    return "'".join(parts)


def _compile(stmt, *, qualify: bool) -> str:
    sql = str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))
    return _qualify(sql) if qualify else sql


def _convert(value, column_type):
    if value is None:
        return None
    try:
        python_type = column_type.python_type
    except Exception:
        return value
    if python_type is datetime and not isinstance(value, datetime):
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if python_type is date and not isinstance(value, date):
        return date.fromisoformat(str(value)[:10])
    if python_type is time and not isinstance(value, time):
        return time.fromisoformat(str(value)[:8])
    if python_type is int:
        return int(value)
    if python_type is float:
        return float(value)
    if python_type is bool:
        return value if isinstance(value, bool) else str(value).lower() in ("t", "true", "1")
    return value


def _scalar_value(value):
    if isinstance(value, str):
        if re.fullmatch(r"-?\d+", value):
            return int(value)
        try:
            return float(value)
        except ValueError:
            return value
    return value


def _hydrate(model, row: dict):
    obj = model()
    for column in model.__table__.columns:
        if column.name in row:
            setattr(obj, column.name, _convert(row[column.name], column.type))
    return obj


def _entity_of(stmt: Select):
    """Restituisce l'entità solo per `select(Model)`, non per select di colonne."""
    descriptions = stmt.column_descriptions
    if len(descriptions) != 1:
        return None
    entity = descriptions[0].get("entity")
    if not (isinstance(entity, type) and issubclass(entity, Base)):
        return None
    return entity if descriptions[0].get("name") == entity.__name__ else None


class RemoteResult:
    """Risultato minimo: supporta scalars()/all()/scalar()/scalar_one_or_none()."""

    def __init__(self, rows: list) -> None:
        self._rows = list(rows)

    def all(self) -> list:
        return list(self._rows)

    def scalars(self) -> "RemoteResult":
        return self

    def scalar(self):
        if not self._rows:
            return None
        first = self._rows[0]
        return first[0] if isinstance(first, (tuple, list)) else first

    def scalar_one_or_none(self):
        if not self._rows:
            return None
        if len(self._rows) > 1:
            raise ValueError("Multiple rows returned")
        first = self._rows[0]
        return first[0] if isinstance(first, (tuple, list)) else first


class _RemoteQuery:
    """Compat per session.query(func.count(...)).filter(...).scalar()."""

    def __init__(self, session: "RemoteSession", entity) -> None:
        self._session = session
        self._stmt = select(entity)

    def filter(self, *criteria) -> "_RemoteQuery":
        self._stmt = self._stmt.where(*criteria)
        return self

    def scalar(self):
        return self._session.execute(self._stmt).scalar()


class RemoteSession:
    """Sottoinsieme di sqlalchemy.orm.Session usato dai servizi del gestionale."""

    def __init__(
        self,
        query_service: Optional[SupabaseQueryService] = None,
    ) -> None:
        self._query = query_service or SupabaseQueryService()
        self._pending: list[tuple[str, object]] = []
        self._deleted: set = set()
        self._snapshots: dict = {}

    def execute(self, stmt: Select) -> RemoteResult:
        sql = _compile(stmt, qualify=True)
        rows = self._query.execute_sql(sql)
        entity = _entity_of(stmt)
        if entity is not None:
            objects = [_hydrate(entity, row) for row in rows]
            for obj in objects:
                self._track(obj)
            if entity.__name__ == "Appointment":
                self._load_relationships(objects)
            return RemoteResult(objects)

        labels = [column.key for column in stmt.selected_columns]
        values = []
        for row in rows:
            values.append(tuple(_scalar_value(row.get(label)) for label in labels))
        return RemoteResult(values)

    def get(self, model, primary_key):
        return self.execute(select(model).where(model.id == primary_key)).scalar_one_or_none()

    def query(self, entity) -> _RemoteQuery:
        return _RemoteQuery(self, entity)

    def _track(self, obj) -> None:
        self._snapshots.setdefault(obj, self._snapshot(obj))

    @staticmethod
    def _snapshot(obj) -> dict:
        return {column.name: getattr(obj, column.name, None) for column in obj.__table__.columns}

    def _load_relationships(self, appointments: list) -> None:
        from models import Client, Collaborator, Service

        wanted = {
            "client": {a.client_id for a in appointments if a.client_id is not None},
            "service": {a.service_id for a in appointments if a.service_id is not None},
            "collaborator": {a.collaborator_id for a in appointments if a.collaborator_id is not None},
        }
        models = {
            "client": Client,
            "service": Service,
            "collaborator": Collaborator,
        }
        maps = {}
        for key, model in models.items():
            ids = sorted(wanted[key])
            if ids:
                found = self.execute(select(model).where(model.id.in_(ids))).scalars().all()
                maps[key] = {obj.id: obj for obj in found}
            else:
                maps[key] = {}

        for appointment in appointments:
            appointment.client = maps["client"].get(appointment.client_id)
            appointment.service = maps["service"].get(appointment.service_id)
            appointment.collaborator = maps["collaborator"].get(appointment.collaborator_id)

    def close(self) -> None:
        self._pending.clear()
        self._deleted.clear()
        self._snapshots.clear()
```

- [ ] **Step 4: Verifica che i test passino**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_session.py -v`
Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add db/remote_session.py tests/test_remote_session.py
git commit -m "feat: RemoteSession con select, idratazione e prefetch relazioni"
```

---

### Task 3: RemoteSession — scritture transazionali

**Files:**
- Modify: `db/remote_session.py`
- Test: `tests/test_remote_session.py`

- [ ] **Step 1: Aggiungi i test delle scritture**

```python
# da aggiungere in fondo a tests/test_remote_session.py
def test_add_and_commit_sends_single_transaction_and_assigns_id():
    query = FakeQueryService([("SELECT nextval", [{"nextval": "42"}])])
    session = RemoteSession(query)
    client = Client(name="Mario", phone="333", email=None)

    session.add(client)
    session.commit()

    assert client.id == 42
    batch = [call for call in query.calls if call.startswith("BEGIN;")][0]
    assert "INSERT INTO barber_app.clients" in batch
    assert batch.endswith("COMMIT;")
    assert "BEGIN;" not in batch.replace("BEGIN;\n", "", 1)


def test_update_only_changed_columns():
    query = FakeQueryService([
        ("FROM barber_app.clients WHERE", [{"id": 1, "name": "Mario", "phone": "333", "email": None}]),
    ])
    session = RemoteSession(query)
    client = session.get(Client, 1)

    client.name = "Luigi"
    session.commit()

    update_call = [call for call in query.calls if "UPDATE barber_app.clients" in call][0]
    assert "name = 'Luigi'" in update_call
    assert "phone" not in update_call


def test_delete_sends_delete_in_batch():
    query = FakeQueryService([
        ("FROM barber_app.clients WHERE", [{"id": 1, "name": "Mario", "phone": "333", "email": None}]),
    ])
    session = RemoteSession(query)
    client = session.get(Client, 1)

    session.delete(client)
    session.commit()

    batch = [call for call in query.calls if call.startswith("BEGIN;")][0]
    assert "DELETE FROM barber_app.clients WHERE barber_app.clients.id = 1" in batch


def test_rollback_discards_writes_without_api_write():
    query = FakeQueryService([("SELECT nextval", [{"nextval": "42"}])])
    session = RemoteSession(query)
    client = Client(name="Mario", phone="333", email=None)
    session.add(client)

    session.rollback()

    assert not any(call.startswith("BEGIN;") for call in query.calls)
    assert not any("INSERT INTO" in call for call in query.calls)


def test_commit_error_sends_rollback_and_raises():
    class FailingQuery(FakeQueryService):
        def execute_sql(self, sql):
            self.calls.append(sql)
            if sql.startswith("BEGIN;"):
                raise RuntimeError("errore remoto")
            return super().execute_sql(sql)

    query = FailingQuery([("SELECT nextval", [{"nextval": "42"}])])
    session = RemoteSession(query)
    session.add(Client(name="Mario", phone="333", email=None))

    with pytest.raises(RuntimeError, match="errore remoto"):
        session.commit()

    assert "ROLLBACK;" in query.calls


def test_context_manager_commits_without_exception():
    query = FakeQueryService([("SELECT nextval", [{"nextval": "9"}])])
    with RemoteSession(query) as session:
        session.add(Client(name="Mario", phone="333", email=None))

    assert any(call.startswith("BEGIN;") for call in query.calls)
```

- [ ] **Step 2: Verifica che i test falliscano**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_session.py -v`
Expected: FAIL su `AttributeError: 'RemoteSession' object has no attribute 'add'`.

- [ ] **Step 3: Aggiungi import e metodi di scrittura**

Sostituisci la riga di import SQLAlchemy in `db/remote_session.py`:

```python
# vecchia riga
from sqlalchemy import Column, MetaData, Table, select
# nuova riga
from sqlalchemy import Column, MetaData, Table, delete, insert, select, update
```

Aggiungi i metodi seguenti alla classe `RemoteSession`, subito dopo `query()`:

```python
    def add(self, obj) -> None:
        self._track(obj)
        self._pending.append(("insert", obj))

    def delete(self, obj) -> None:
        self._deleted.add(obj)
        self._pending = [(kind, item) for kind, item in self._pending if item is not obj]

    def _insert_sql(self, obj) -> str:
        table = REMOTE_TABLES[obj.__table__.name]
        sequence_sql = (
            f"SELECT nextval(pg_get_serial_sequence('{REMOTE_SCHEMA}.{table.name}', 'id'))"
        )
        rows = self._query.execute_sql(sequence_sql)
        new_id = _scalar_value(list(rows[0].values())[0])
        setattr(obj, "id", int(new_id))
        values = {column.name: getattr(obj, column.name, None) for column in table.columns}
        statement = insert(table).values(values)
        return _compile(statement, qualify=False)

    def _changes(self, obj) -> dict:
        snapshot = self._snapshots.get(obj, {})
        changes = {}
        for column in obj.__table__.columns:
            if column.name == "id":
                continue
            current = getattr(obj, column.name, None)
            if current != snapshot.get(column.name):
                changes[column.name] = current
        return changes

    def _update_sql(self, obj, changes: dict) -> str:
        table = REMOTE_TABLES[obj.__table__.name]
        statement = update(table).where(table.c.id == obj.id).values(changes)
        return _compile(statement, qualify=False)

    def _delete_sql(self, obj) -> str:
        table = REMOTE_TABLES[obj.__table__.name]
        statement = delete(table).where(table.c.id == obj.id)
        return _compile(statement, qualify=False)

    def _refresh_snapshots(self) -> None:
        self._snapshots = {
            obj: self._snapshot(obj)
            for obj in self._snapshots
            if obj not in self._deleted
        }

    def commit(self) -> None:
        statements = []
        for _, obj in self._pending:
            if obj not in self._deleted:
                statements.append(self._insert_sql(obj))

        inserted = {obj for _, obj in self._pending}
        for obj, _ in list(self._snapshots.items()):
            if obj in self._deleted or obj in inserted:
                continue
            changes = self._changes(obj)
            if changes:
                statements.append(self._update_sql(obj, changes))

        for obj in self._deleted:
            if getattr(obj, "id", None) is not None:
                statements.append(self._delete_sql(obj))

        self._pending.clear()
        deleted = set(self._deleted)
        self._deleted.clear()

        if not statements:
            self._snapshots = {
                obj: snapshot for obj, snapshot in self._snapshots.items() if obj not in deleted
            }
            return

        sql = "BEGIN;\n" + ";\n".join(statements) + ";\nCOMMIT;"
        try:
            self._query.execute_sql(sql)
        except Exception:
            try:
                self._query.execute_sql("ROLLBACK;")
            except Exception:
                logger.warning("Impossibile inviare ROLLBACK esplicito a Supabase.")
            raise
        self._snapshots = {
            obj: snapshot for obj, snapshot in self._snapshots.items() if obj not in deleted
        }
        for obj in self._snapshots:
            self._snapshots[obj] = self._snapshot(obj)

    def rollback(self) -> None:
        for obj, snapshot in self._snapshots.items():
            for name, value in snapshot.items():
                setattr(obj, name, value)
        self._pending.clear()
        self._deleted.clear()
        self._snapshots.clear()

    def refresh(self, obj) -> None:
        model = type(obj)
        rows = self._query.execute_sql(
            _compile(select(model).where(model.id == obj.id), qualify=True)
        )
        if not rows:
            return
        for name, value in rows[0].items():
            column = model.__table__.columns.get(name)
            if column is not None:
                setattr(obj, name, _convert(value, column.type))
        self._snapshots[obj] = self._snapshot(obj)

    def __enter__(self) -> "RemoteSession":
        return self

    def __exit__(self, exc_type, exc, traceback) -> bool:
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        self.close()
        return False
```

- [ ] **Step 4: Verifica che tutti i test di RemoteSession passino**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_session.py -v`
Expected: 11 passed.

- [ ] **Step 5: Commit**

```bash
git add db/remote_session.py tests/test_remote_session.py
git commit -m "feat: buffer transazionale e CRUD in RemoteSession"
```

---

### Task 4: Dispatcher in `get_session()`

**Files:**
- Modify: `db/database.py`
- Test: `tests/test_remote_query_engine.py`

- [ ] **Step 1: Scrivi i test del dispatcher**

```python
# tests/test_remote_query_engine.py
import pytest
from sqlalchemy.orm import Session

import db.database as database
import services.database_mode_service as mode_service
from db.remote_session import RemoteSession


@pytest.fixture()
def fake_mode(monkeypatch):
    def _set(mode):
        monkeypatch.setattr(mode_service, "get_mode", lambda: mode)
    return _set


def test_local_mode_keeps_sqlalchemy_session(fake_mode):
    fake_mode("local")

    with database.get_session() as session:
        assert isinstance(session, Session)


def test_remote_mode_returns_remote_session(fake_mode, monkeypatch):
    fake_mode("remote")
    fake_query = object()
    monkeypatch.setattr(
        database, "_build_remote_session", lambda: RemoteSession(fake_query)
    )

    with database.get_session() as session:
        assert isinstance(session, RemoteSession)
        assert session._query is fake_query


def test_session_factory_still_overrides_dispatcher(fake_mode):
    class FakeLocalSession:
        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    fake_mode("remote")

    with database.get_session(session_factory=FakeLocalSession) as session:
        assert isinstance(session, FakeLocalSession)
```

- [ ] **Step 2: Verifica che i test falliscano**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_query_engine.py -v`
Expected: FAIL — `AttributeError: module 'db.database' has no attribute '_build_remote_session'`.

- [ ] **Step 3: Aggiungi il dispatcher**

In `db/database.py`, aggiungi prima di `get_session()`:

```python
def _build_remote_session():
    """Costruisce una RemoteSession con il client HTTP remoto."""
    from db.remote_session import RemoteSession
    from services.supabase_query_service import SupabaseQueryService

    return RemoteSession(SupabaseQueryService())
```

Sostituisci l’intero corpo di `get_session()` con:

```python
@contextmanager
def get_session(session_factory=None) -> Session:
    """Restituisce una sessione locale o remota in base alla modalità DB.

    Con ``session_factory`` il comportamento resta quello storico: viene usata
    sempre la factory passata, ignorando la modalità (usato dai test).
    """
    if session_factory is not None:
        session = session_factory()
    else:
        from services.database_mode_service import get_mode

        session = (
            _build_remote_session()
            if get_mode() == "remote"
            else SessionLocal()
        )

    try:
        yield session
        session.commit()
    except Exception as e:
        session.rollback()
        logger.error(f"Database session error: {e}", exc_info=True)
        raise
    finally:
        session.close()
```

- [ ] **Step 4: Verifica che i test passino**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_query_engine.py -v`
Expected: 3 passed.

- [ ] **Step 5: Commit**

```bash
git add db/database.py tests/test_remote_query_engine.py
git commit -m "feat: get_session sceglie engine locale o remoto"
```

---

### Task 5: `app.py` non migra SQLite in remoto

**Files:**
- Modify: `app.py`
- Test: `tests/test_remote_query_engine.py`

- [ ] **Step 1: Scrivi il test**

```python
# da aggiungere a tests/test_remote_query_engine.py
def test_app_source_does_not_call_init_db_in_remote_branch():
    source = open("app.py", encoding="utf-8").read()

    remote_block = source.split("elif mode == \"remote\":", 1)[1].split("else:", 1)[0]
    assert "init_db()" not in remote_block
    assert "st.navigation(" in remote_block
```

- [ ] **Step 2: Verifica che il test falliscano**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_query_engine.py::test_app_source_does_not_call_init_db_in_remote_branch -v`
Expected: FAIL — il blocco remoto contiene ancora `init_db()` sopra `mode = get_mode()`.

- [ ] **Step 3: Modifica `app.py`**

Sostituisci:

```python
init_db()

mode = get_mode()
```

con:

```python
mode = get_mode()

if mode != "remote":
    init_db()
```

- [ ] **Step 4: Verifica che il test passi**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_query_engine.py -v`
Expected: 4 passed.

- [ ] **Step 5: Commit**

```bash
git add app.py tests/test_remote_query_engine.py
git commit -m "fix: salta init_db locale in modalità remota"
```

---

### Task 6: Impostazioni — tab locale disabilitata in remoto

**Files:**
- Modify: `app_pages/7_Impostazioni.py`
- Test: `tests/test_remote_query_engine.py`

- [ ] **Step 1: Scrivi il test**

```python
# da aggiungere a tests/test_remote_query_engine.py
def test_impostazioni_disables_local_tab_in_remote_mode():
    source = open("app_pages/7_Impostazioni.py", encoding="utf-8").read()

    assert "if mode == \"remote\":" in source
    assert "Le statistiche e i backup locali sono disabilitati" in source
```

- [ ] **Step 2: Verifica che il test fallisca**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_query_engine.py::test_impostazioni_disables_local_tab_in_remote_mode -v`
Expected: FAIL — il messaggio non è presente.

- [ ] **Step 3: Modifica il blocco `with tab_locale:`**

Subito dopo la riga:

```python
with tab_locale:
```

inserisci:

```python
    if mode == "remote":
        st.info(
            "Modalità remota attiva: il database locale non è in uso. "
            "Le statistiche e i backup locali sono disabilitati."
        )
    else:
```

Poi indenta di 4 spazi tutto il codice esistente del blocco `with tab_locale:`, dalla riga `st.info("Configura il tuo gestionale per il salvataggio locale dei tuoi dati")` fino alla riga precedente `def expand_already_have_supabase():`.

Dopo la modifica la struttura è esattamente questa: `with tab_locale:` contiene un `if mode == "remote":` con il messaggio informativo, poi un `else:` che contiene tutto il codice locale esistente (`st.info`, `with st.expander("Configura il tuo database locale")`, statistiche, backup, download, ripristino), indentato di 4 spazi aggiuntivi rispetto all'originale. Nessuna riga del blocco locale viene rimossa o riscritta: cambia solo l'indentazione.

- [ ] **Step 4: Verifica che il test passi e che il file compili**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_query_engine.py -v`
Run: `.venv/Scripts/python.exe -m py_compile app_pages/7_Impostazioni.py`
Expected: 5 passed e nessun errore di compilazione.

- [ ] **Step 5: Commit**

```bash
git add app_pages/7_Impostazioni.py tests/test_remote_query_engine.py
git commit -m "fix: disabilita statistiche e backup locali in modalità remota"
```

---

### Task 7: Smoke test dei servizi reali e verifica finale

**Files:**
- Test: `tests/test_remote_services_smoke.py`

- [ ] **Step 1: Scrivi gli smoke test con API fake**

```python
# tests/test_remote_services_smoke.py
from datetime import date, time

from db.remote_session import RemoteSession
from services.appointment_service import get_appointments
from services.client_service import create_client, get_clients, search_clients
from services.revenue_service import get_revenue_today


class FakeQueryService:
    def __init__(self, rows_by_needle):
        self.rows_by_needle = rows_by_needle
        self.calls = []

    def execute_sql(self, sql):
        self.calls.append(sql)
        for needle, rows in self.rows_by_needle:
            if needle in sql:
                return rows
        return []


def test_client_services_run_on_remote_session():
    query = FakeQueryService([
        ("SELECT nextval", [{"nextval": "1"}]),
        ("FROM barber_app.clients WHERE", []),
        ("FROM barber_app.clients ORDER BY", [
            {"id": 1, "name": "Mario", "phone": "333", "email": None},
        ]),
    ])
    session = RemoteSession(query)

    client = create_client(session, "Mario", "333")
    assert client.name == "Mario"
    assert any(call.startswith("BEGIN;") and "barber_app.clients" in call for call in query.calls)


def test_appointment_and_revenue_services_run_on_remote_session():
    appointment_row = {
        "id": 5,
        "client_id": 1,
        "service_id": 2,
        "collaborator_id": 3,
        "date": "2026-12-02",
        "time": "09:00:00",
        "notes": None,
        "status": "COMPLETED",
        "payment_status": "PAID",
        "amount_paid": 25.0,
        "payment_datetime": "2026-12-02T10:00:00",
        "payment_method": "Contanti",
        "price": 25.0,
        "duration_minutes": 30,
    }
    query = FakeQueryService([
        ("FROM barber_app.clients WHERE", [{"id": 1, "name": "Mario", "phone": "333", "email": None}]),
        ("FROM barber_app.services WHERE", [{"id": 2, "name": "Taglio", "duration_minutes": 30, "price": 25.0}]),
        ("FROM barber_app.collaborators WHERE", []),
        ("FROM barber_app.appointments", [appointment_row]),
    ])
    session = RemoteSession(query)

    appointments = get_appointments(session, date_filter=date(2026, 12, 2))

    assert appointments[0].client.name == "Mario"
    assert appointments[0].service.price == 25.0
    assert get_revenue_today(session) >= 0.0
```

- [ ] **Step 2: Verifica che il test fallisca**

Run: `.venv/Scripts/python.exe -m pytest tests/test_remote_services_smoke.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tests.test_remote_services_smoke'` oppure errori dovuti al backend remoto non ancora aggregato nei task precedenti.

- [ ] **Step 3: Non servono nuove implementazioni**

I servizi non vengono modificati: il test deve passare con il codice prodotto nei Task 1-6. Se fallisce, correggi solo `db/remote_session.py` o `services/supabase_query_service.py`, mai i servizi.

- [ ] **Step 4: Verifica l’intera suite**

Run: `.venv/Scripts/python.exe -m pytest tests/ -v`
Expected: tutti i test passano (suite locale esistente + nuovi test).

- [ ] **Step 5: Commit**

```bash
git add tests/test_remote_services_smoke.py
git commit -m "test: smoke servizi reali con RemoteSession"
```

---

## Verifica finale prima del commit conclusivo

- [ ] Nessun PAT nei file tracciati: `git grep -n "pat-token\|secret-pat" -- ':!tests' ':!docs'` non deve mostrare segreti reali.
- [ ] `git status --short` mostra solo i file attesi (escludere i `.pyc` già modificati prima dell’inizio).
- [ ] `.venv/Scripts/python.exe -m pytest tests/ -v` completato con successo.
