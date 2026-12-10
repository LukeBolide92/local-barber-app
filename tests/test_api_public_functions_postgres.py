"""Test di integrazione per le funzioni del backend PostgreSQL (schema "api").

Configurazione:
    export BARBER_TEST_POSTGRES_DSN="postgresql://postgres:postgres@localhost:5432/postgres"

Se la variabile non è impostata (o psycopg2 non è installato), i test vengono
saltati: non vengono dichiarati superati.
"""
import datetime
import os
import textwrap

import pytest

DSN = os.environ.get("BARBER_TEST_POSTGRES_DSN")


def _next_workday():
    d = datetime.date.today() + datetime.timedelta(days=1)
    while d.weekday() >= 5:
        d += datetime.timedelta(days=1)
    return d


def _next_weekend():
    d = datetime.date.today()
    delta = (5 - d.weekday()) % 7
    if delta == 0:
        delta = 7
    return d + datetime.timedelta(days=delta)


# Date future usate nei test: un giorno feriale (lunedì-venerdì) per i test di
# prenotazioni/affollamento, un sabato per i test "giorno non lavorativo".
FUTURE_DATE = _next_workday().isoformat()
FUTURE_WEEKEND_DATE = _next_weekend().isoformat()


def _driver_available():
    try:
        import psycopg2  # noqa: F401
        return True
    except ImportError:
        return False


def _postgres_available():
    return bool(DSN) and _driver_available()


pytestmark = pytest.mark.skipif(
    not _postgres_available(),
    reason="BARBER_TEST_POSTGRES_DSN non impostato oppure psycopg2 non installato: "
    "test PostgreSQL non eseguibili",
)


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
        conn.execute(__import__("sqlalchemy").text(f"""
            INSERT INTO barber_app.clients (name, phone) VALUES ('Mario Rossi', '333-123-4567');
            INSERT INTO barber_app.services (name, duration_minutes, price)
                VALUES ('Taglio', 30, 25.0), ('Pulizia', 45, 40.0);
            INSERT INTO barber_app.collaborators (name, role, availability, start_time, end_time, work_days)
                VALUES ('Mario', 'Barbiere', 1, '09:00', '18:00', '["Lunedì","Martedì","Mercoledì","Giovedì","Venerdì"]'),
                       ('Luca', 'Barbiere', 0, '09:00', '18:00', '["Lunedì"])');
            INSERT INTO barber_app.appointments (client_id, service_id, collaborator_id, date, time,
                notes, status, payment_status, amount_paid, price, duration_minutes)
            VALUES (1, 1, 1, '{FUTURE_DATE}', '10:00', NULL, 'BOOKED', 'UNPAID', NULL, 25.0, 30);
        """))
    return engine


def q(db_engine, sql):
    """Esegue una query di sola lettura in modalita' autocommit.

    Le query di sola lettura non aprono transazioni: leggono solo dati
    effettivamente committati.
    """
    from sqlalchemy import text

    with db_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        return conn.execute(text(sql)).fetchall()


def expect_pg_error(db_engine, sql):
    """Esegue la query aspettando un'eccezione PostgreSQL."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    with db_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        try:
            conn.execute(text(sql))
        except DBAPIError:
            return
    raise AssertionError("attesa un'eccezione PostgreSQL")


def run(db_engine, sql):
    """Esegue una scrittura e la rende persistente (commit)."""
    from sqlalchemy import text

    with db_engine.begin() as conn:
        conn.execute(text(sql))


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
    rows = q(db_engine, f"SELECT slot_start FROM api.get_public_availability(1, '{FUTURE_DATE}', NULL, 15) ORDER BY slot_start")
    starts = [str(r[0]) for r in rows]
    # l'appuntamento BOOKED alle 10:00 (durata 30) esclude gli slot che incodano [10:00, 10:30)
    assert "09:45" not in starts
    assert "10:00" not in starts
    assert "10:15" not in starts
    assert "09:30" in starts
    assert "10:30" in starts


def test_get_public_availability_service_missing(db_engine):
    expect_pg_error(db_engine, f"SELECT * FROM api.get_public_availability(999, '{FUTURE_DATE}', NULL, 15)")


def test_get_public_availability_inactive_collaborator(db_engine):
    expect_pg_error(db_engine, f"SELECT * FROM api.get_public_availability(1, '{FUTURE_DATE}', 2, 15)")


def test_get_public_availability_non_workday(db_engine):
    rows = q(db_engine, f"SELECT * FROM api.get_public_availability(1, '{FUTURE_WEEKEND_DATE}', NULL, 15)")
    assert rows == []


# ---------------------------------------------------------------------------
# api.create_public_booking
# ---------------------------------------------------------------------------

def test_create_public_booking_success(db_engine):
    rows = q(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '{FUTURE_DATE}', '09:00')")
    assert len(rows) == 1
    assert rows[0][0] == "ok"
    assert str(rows[0][1]).startswith(FUTURE_DATE)
    assert rows[0][2] is not None
    assert rows[0][3] == "Taglio"
    assert rows[0][4] == "Mario"


def test_create_public_booking_creates_client(db_engine):
    before = q(db_engine, "SELECT COUNT(*) AS c FROM barber_app.clients")[0][0]
    q(db_engine, f"SELECT * FROM api.create_public_booking('  Luca Verdi ', '333-999-0000', NULL, 1, 1, '{FUTURE_DATE}', '11:00')")
    after = q(db_engine, "SELECT COUNT(*) AS c FROM barber_app.clients")[0][0]
    assert after == before + 1


def test_create_public_booking_reuses_existing_client(db_engine):
    before = q(db_engine, "SELECT COUNT(*) AS c FROM barber_app.clients")[0][0]
    q(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '{FUTURE_DATE}', '12:00')")
    after = q(db_engine, "SELECT COUNT(*) AS c FROM barber_app.clients")[0][0]
    assert after == before


def test_create_public_booking_conflict_with_booked(db_engine):
    expect_pg_error(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '{FUTURE_DATE}', '10:15')")


def test_create_public_booking_non_workday(db_engine):
    expect_pg_error(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '{FUTURE_WEEKEND_DATE}', '10:00')")


def test_create_public_booking_out_of_turn(db_engine):
    expect_pg_error(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '{FUTURE_DATE}', '08:00')")


def test_create_public_booking_exceeds_closing_time(db_engine):
    expect_pg_error(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '{FUTURE_DATE}', '17:45')")


def test_create_public_booking_inactive_collaborator(db_engine):
    expect_pg_error(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 2, '{FUTURE_DATE}', '10:00')")


def test_create_public_booking_missing_name(db_engine):
    expect_pg_error(db_engine, f"SELECT * FROM api.create_public_booking(NULL, '333-123-4567', NULL, 1, 1, '{FUTURE_DATE}', '10:00')")


def test_create_public_booking_persists_booking_and_client(db_engine):
    # crea una prenotazione (il cliente esistente Mario Rossi viene riuso)
    q(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '{FUTURE_DATE}', '13:00')")
    # la prenotazione deve essere persistita e il cliente associato deve essere presente
    rows = q(db_engine, "SELECT c.id FROM barber_app.clients AS c "
                        "JOIN barber_app.appointments AS a ON a.client_id = c.id "
                        f"WHERE a.date = '{FUTURE_DATE}' AND a.time = '13:00'")
    assert len(rows) == 1


def test_create_public_booking_rejects_past_date(db_engine):
    past = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    expect_pg_error(db_engine, "SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '%s', '10:00')" % past)


def test_create_public_booking_rejects_past_time_today(db_engine):
    today = datetime.date.today().isoformat()
    expect_pg_error(db_engine, "SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '%s', '00:00')" % today)


def test_create_public_booking_rejects_off_grid_time(db_engine):
    # Mario inizia alle 09:00 e la griglia pubblica ha step 15 min:
    # 09:07 non e' allineato alla griglia
    expect_pg_error(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '{FUTURE_DATE}', '09:07')")


def test_get_public_availability_rejects_incoherent_collaborator_hours(db_engine):
    run(db_engine, "UPDATE barber_app.collaborators SET end_time = '08:00' WHERE id = 1")
    try:
        expect_pg_error(db_engine, f"SELECT * FROM api.get_public_availability(1, '{FUTURE_DATE}', 1, 15)")
    finally:
        run(db_engine, "UPDATE barber_app.collaborators SET end_time = '18:00' WHERE id = 1")


def test_create_public_booking_rejects_incoherent_collaborator_hours(db_engine):
    run(db_engine, "UPDATE barber_app.collaborators SET end_time = '08:00' WHERE id = 1")
    try:
        expect_pg_error(db_engine, f"SELECT * FROM api.create_public_booking('  Mario Rossi ', '333-123-4567', NULL, 1, 1, '{FUTURE_DATE}', '10:00')")
    finally:
        run(db_engine, "UPDATE barber_app.collaborators SET end_time = '18:00' WHERE id = 1")


# ---------------------------------------------------------------------------
# Test di concorrenza (due connessioni indipendenti, transazioni concorrenti)
# ---------------------------------------------------------------------------

def _booking_call(client, phone, service_id, collab_id, date, time):
    return ("SELECT * FROM api.create_public_booking('%s', '%s', NULL, %d, %d, '%s', '%s')"
            % (client, phone, service_id, collab_id, date, time))


def _run_two_booking_attempts(sql_a, sql_b):
    """Esegue due tentativi concorrenti di prenotazione con due connessioni
    indipendenti (ogni connessione ha la propria transazione)."""
    import psycopg2
    import threading

    conn_a = psycopg2.connect(DSN)
    conn_b = psycopg2.connect(DSN)
    results = {}

    def attempt(conn, sql, key):
        cur = conn.cursor()
        try:
            cur.execute(sql)
            conn.commit()
            results[key] = "ok"
        except Exception:
            results[key] = "err"
        finally:
            try:
                conn.close()
            except Exception:
                pass

    t_a = threading.Thread(target=attempt, args=(conn_a, sql_a, "a"))
    t_b = threading.Thread(target=attempt, args=(conn_b, sql_b, "b"))
    t_a.start()
    t_b.start()
    t_a.join()
    t_b.join()
    return results


def test_concurrent_same_slot_only_one_accepted(db_engine):
    sql = _booking_call('Mario Rossi', '333-123-4567', 1, 1, FUTURE_DATE, '15:00')
    results = _run_two_booking_attempts(sql, sql)
    assert sorted(results.values()) == ["err", "ok"], "una sola prenotazione deve essere accettata"
    rows = q(db_engine, f"SELECT COUNT(*) AS c FROM barber_app.appointments WHERE date='{FUTURE_DATE}' AND time='15:00'")
    assert rows[0][0] == 1


def test_concurrent_non_overlapping_times_both_accepted(db_engine):
    sql_a = _booking_call('Mario Rossi', '333-123-4567', 1, 1, FUTURE_DATE, '16:00')
    sql_b = _booking_call('Mario Rossi', '333-123-4567', 1, 1, FUTURE_DATE, '16:30')
    results = _run_two_booking_attempts(sql_a, sql_b)
    assert results == {"a": "ok", "b": "ok"}, "i due orari non sovrapposti devono essere entrambi accettati"
    rows = q(db_engine, f"SELECT COUNT(*) AS c FROM barber_app.appointments WHERE date='{FUTURE_DATE}' AND time IN ('16:00', '16:30')")
    assert rows[0][0] == 2


def test_concurrent_different_collaborators_do_not_block(db_engine):
    # aggiunge un secondo collaboratore attivo (Luca2) senza restrizioni di giorno
    run(db_engine, "INSERT INTO barber_app.collaborators (name, role, availability, start_time, end_time) "
                    "VALUES ('Luca2', 'Barbiere', 1, '09:00', '18:00')")
    sql_a = _booking_call('Mario Rossi', '333-123-4567', 1, 1, FUTURE_DATE, '14:00')
    sql_b = _booking_call('Luca2', '333-222-3333', 1, 3, FUTURE_DATE, '14:00')
    results = _run_two_booking_attempts(sql_a, sql_b)
    assert results == {"a": "ok", "b": "ok"}, "collaboratori diversi non devono bloccarsi"
    rows = q(db_engine, f"SELECT COUNT(*) AS c FROM barber_app.appointments WHERE date='{FUTURE_DATE}' AND time='14:00'")
    assert rows[0][0] == 2


def test_concurrent_overlapping_durations_only_one_accepted(db_engine):
    sql_a = _booking_call('Mario Rossi', '333-123-4567', 1, 1, FUTURE_DATE, '17:00')
    sql_b = _booking_call('Mario Rossi', '333-123-4567', 1, 1, FUTURE_DATE, '17:15')
    results = _run_two_booking_attempts(sql_a, sql_b)
    assert sorted(results.values()) == ["err", "ok"], "di due prenotazioni che si sovrappongono solo una deve essere accettata"
    rows = q(db_engine, f"SELECT COUNT(*) AS c FROM barber_app.appointments WHERE date='{FUTURE_DATE}' AND time IN ('17:00', '17:15')")
    assert rows[0][0] == 1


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
