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
        normalized = " ".join(sql.split())
        self.calls.append(normalized)
        for needle, rows in self.matching_rows:
            if needle in normalized:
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


def test_add_and_commit_sends_single_transaction_and_assigns_id():
    query = FakeQueryService([("SELECT nextval", [{"nextval": "42"}])])
    session = RemoteSession(query)
    client = Client(name="Mario", phone="333", email=None)

    session.add(client)
    session.commit()

    assert client.id == 42
    batch = [call for call in query.calls if call.startswith("BEGIN;")][0]
    assert batch.endswith("COMMIT;")
    assert batch.count("BEGIN;") == 1
    assert "INSERT INTO barber_app.clients" in batch


def test_update_only_changed_columns():
    query = FakeQueryService([
        ("FROM barber_app.clients WHERE", [{"id": 1, "name": "Mario", "phone": "333", "email": None}]),
    ])
    session = RemoteSession(query)
    client = session.get(Client, 1)

    client.name = "Luigi"
    session.commit()

    update_call = [call for call in query.calls if "UPDATE barber_app.clients" in call][0]
    assert "SET name" in update_call
    assert "'Luigi'" in update_call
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
