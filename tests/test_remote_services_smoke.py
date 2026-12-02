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
        normalized = " ".join(sql.split())
        self.calls.append(normalized)
        for needle, rows in self.rows_by_needle:
            if needle in normalized:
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
