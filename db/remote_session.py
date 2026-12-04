"""Session remota: interfaccia Session-compatible supportata dai servizi.

Le select vengono compilate in SQL PostgreSQL sullo schema barber_app e
eseguite tramite SupabaseQueryService. Le righe sono convertite negli stessi
modelli ORM usati in locale. Le scritture sono bufferizzate (Task 3).
"""

import logging
import re
from datetime import date, datetime, time
from typing import Optional

from sqlalchemy import Column, MetaData, Table, delete, insert, select, update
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
                default=_column.default,
                server_default=_column.server_default,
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

        columns = list(stmt.selected_columns)
        values = []
        for row in rows:
            row_values = []
            row_items = list(row.values()) if isinstance(row, dict) else list(row)
            for i, column in enumerate(columns):
                key = column.key
                if key is not None and key in row:
                    raw = row[key]
                elif i < len(row_items):
                    raw = row_items[i]
                else:
                    raw = None
                row_values.append(_scalar_value(raw))
            values.append(tuple(row_values))
        return RemoteResult(values)

    def get(self, model, primary_key):
        return self.execute(select(model).where(model.id == primary_key)).scalar_one_or_none()

    def query(self, entity) -> _RemoteQuery:
        return _RemoteQuery(self, entity)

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
        values = self._insert_values(obj)
        statement = insert(table).values(values)
        return _compile(statement, qualify=False)

    @staticmethod
    def _insert_values(obj) -> dict:
        """Costruisce i valori dell'INSERT per un oggetto.

        I valori non impostati sull'oggetto vengono sostituiti con i
        default Python-side dei column (es. ``status=BOOKED`` e
        ``payment_status=UNPAID`` per gli appuntamenti), cosi' gli
        INSERT remoti includono tutti i valori obbligatori.
        """
        table = REMOTE_TABLES[obj.__table__.name]
        values = {}
        for column in table.columns:
            value = getattr(obj, column.name, None)
            if value is None and column.default is not None:
                value = column.default.arg
            values[column.name] = value
        return values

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
            obj: snapshot for obj, snapshot in self._snapshots.items() if obj not in self._deleted
        }

    def commit(self) -> None:
        statements = []
        for kind, obj in self._pending:
            if kind == "insert":
                statements.append(self._insert_sql(obj))

        inserted = {obj for kind, obj in self._pending if kind == "insert"}
        for obj, snapshot in list(self._snapshots.items()):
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
        self._refresh_snapshots()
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
        rows = self._query.execute_sql(_compile(select(model).where(model.id == obj.id), qualify=True))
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
