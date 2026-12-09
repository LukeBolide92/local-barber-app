"""Test di integrazione per le funzioni del backend PostgreSQL (schema "api").

Configurazione:
    export BARBER_TEST_POSTGRES_DSN="postgresql://postgres:postgres@localhost:5432/postgres"

Se la variabile non è impostata (o psycopg2 non è installato), i test vengono
saltati: non vengono dichiarati superati.
"""
import os
import textwrap

import pytest

DSN = os.environ.get("BARBER_TEST_POSTGRES_DSN")

pytestmark = pytest.mark.skipif(
    not DSN, reason="BARBER_TEST_POSTGRES_DSN non impostato: test PostgreSQL non eseguibili"
)


def _driver_available():
    try:
        import psycopg2  # noqa: F401
        return True
    except ImportError:
        return False


pytestmark = pytest.mark.skipif(not _driver_available(), reason="psycopg2 non installato")


def _engine():
    from sqlalchemy import create_engine

    return create_engine(DSN, pool_pre_ping=True)


@pytest.fixture(scope="module")
def db_engine():
    engine = _engine()
    from services.supabase_bootstrap_service import apply_migrations

    apply_migrations(DSN, "head")
    with engine.begin() as conn:
        conn.execute(__import__("sqlalchemy").text(textwrap.dedent("""
            DO $$ BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN CREATE ROLE anon NOLOGIN; END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF;
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='service_role') THEN CREATE ROLE service_role NOLOGIN; END IF;
            END $$;
        """)))
        conn.execute(__import__("sqlalchemy").text("""
            INSERT INTO barber_app.clients (name, phone) VALUES ('Mario Rossi', '333-123-4567');
            INSERT INTO barber_app.services (name, duration_minutes, price)
                VALUES ('Taglio', 30, 25.0), ('Pulizia', 45, 40.0);
            INSERT INTO barber_app.collaborators (name, role, availability, start_time, end_time, work_days)
                VALUES ('Mario', 'Barbiere', 1, '09:00', '18:00', '["Lunedì","Martedì","Mercoledì","Giovedì","Venerdì"]'),
                       ('Luca', 'Barbiere', 0, '09:00', '18:00', '["Lunedì"])');
            INSERT INTO barber_app.appointments (client_id, service_id, collaborator_id, date, time,
                notes, status, payment_status, amount_paid, price, duration_minutes)
            VALUES (1, 1, 1, '2026-01-05', '10:00', NULL, 'BOOKED', 'UNPAID', NULL, 25.0, 30);
        """))
    return engine


def q(db_engine, sql):
    """Esegue una query e restituisce le righe."""
    from sqlalchemy import text

    with db_engine.connect() as conn:
        return conn.execute(text(sql)).fetchall()


def expect_pg_error(db_engine, sql):
    """Esegue la query aspettando un'eccezione PostgreSQL."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    with db_engine.connect() as conn:
        try:
            conn.execute(text(sql))
        except DBAPIError:
            return
    raise AssertionError("attesa un'eccezione PostgreSQL")


# ---------------------------------------------------------------------------
# api.get_public_services
# ---------------------------------------------------------------------------

def test_get_public_services_returns_only_public_columns(db_engine):
    rows = q(db_engine, "SELECT * FROM api.get_public_services() ORDER BY id")
    assert [r[0] for r in rows] == [1, 2]
    for row in rows:
        assert len(row) == 4  # id, name, duration_minutes, price


# ---------------------------------------------------------------------------
# api.get_public_availability
# ---------------------------------------------------------------------------

def test_get_public_availability_slot_available_and_conflict(db_engine):
    rows = q(db_engine, "SELECT slot_start FROM api.get_public_availability(1, '2026-01-05', NULL, 15) ORDER BY slot_start")
    starts = [str(r[0]) for r in rows]
    # l'appuntamento BOOKED alle 10:00 (durata 30) esclude gli slot che incodano [10:00, 10:30)
    assert "09:45" not in starts
    assert "10:00" not in starts
    assert "10:15" not in starts
    assert "09:30" in starts
    assert "10:30" in starts


def test_get_public_availability_service_missing(db_engine):
    expect_pg_error(db_engine, "SELECT * FROM api.get_public_availability(999, '2026-01-05', NULL, 15)")


def test_get_public_availability_inactive_collaborator(db_engine):
    expect_pg_error(db_engine, "SELECT * FROM api.get_public_availability(1, '2026-01-05', 2, 15)")


def test_get_public_availability_non_workday(db_engine):
    rows = q(db_engine, "SELECT * FROM api.get_public_availability(1, '2026-01-03', NULL, 15)")
    assert rows == []


# ---------------------------------------------------------------------------
# api.create_public_booking
# ---------------------------------------------------------------------------

def test_create_public_booking_success(db_engine):
    rows = q(db_engine, "SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '2026-01-05', '09:00')")
    assert len(rows) == 1
    assert rows[0][0] == "ok"
    assert str(rows[0][1]).startswith("2026-01-05")
    assert rows[0][2] is not None
    assert rows[0][3] == "Taglio"
    assert rows[0][4] == "Mario"


def test_create_public_booking_creates_client(db_engine):
    before = q(db_engine, "SELECT COUNT(*) AS c FROM barber_app.clients")[0][0]
    q(db_engine, "SELECT * FROM api.create_public_booking('  Luca Verdi ', '333-999-0000', NULL, 1, 1, '2026-01-05', '11:00')")
    after = q(db_engine, "SELECT COUNT(*) AS c FROM barber_app.clients")[0][0]
    assert after == before + 1


def test_create_public_booking_reuses_existing_client(db_engine):
    before = q(db_engine, "SELECT COUNT(*) AS c FROM barber_app.clients")[0][0]
    q(db_engine, "SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '2026-01-05', '12:00')")
    after = q(db_engine, "SELECT COUNT(*) AS c FROM barber_app.clients")[0][0]
    assert after == before


def test_create_public_booking_conflict_with_booked(db_engine):
    expect_pg_error(db_engine, "SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '2026-01-05', '10:15')")


def test_create_public_booking_non_workday(db_engine):
    expect_pg_error(db_engine, "SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '2026-01-03', '10:00')")


def test_create_public_booking_out_of_turn(db_engine):
    expect_pg_error(db_engine, "SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '2026-01-05', '08:00')")


def test_create_public_booking_exceeds_closing_time(db_engine):
    expect_pg_error(db_engine, "SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '2026-01-05', '17:45')")


def test_create_public_booking_inactive_collaborator(db_engine):
    expect_pg_error(db_engine, "SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 2, '2026-01-05', '10:00')")


def test_create_public_booking_missing_name(db_engine):
    expect_pg_error(db_engine, "SELECT * FROM api.create_public_booking(NULL, '333-123-4567', NULL, 1, 1, '2026-01-05', '10:00')")


# ---------------------------------------------------------------------------
# privilegi
# ---------------------------------------------------------------------------

def test_privileges_roles(db_engine):
    from sqlalchemy import create_engine, text

    engine = create_engine(DSN)
    with engine.connect() as conn:
        conn.execute(text("SET ROLE anon"))
        with pytest.raises(Exception):
            conn.execute(text("SELECT * FROM api.get_public_services()"))
        conn.execute(text("RESET ROLE"))
        conn.execute(text("SET ROLE service_role"))
        rows = conn.execute(text("SELECT * FROM api.get_public_services()")).fetchall()
        assert len(rows) >= 2
        conn.execute(text("RESET ROLE"))
        conn.execute(text("SET ROLE anon"))
        with pytest.raises(Exception):
            conn.execute(text("SELECT * FROM barber_app.clients"))
        conn.execute(text("RESET ROLE"))
