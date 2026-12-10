"""Test strutturali per la nuova revisione Alembic (202611280005_create_apifunctions).

Questi test sono eseguibili in locale (SQLite): verificano la catena delle
revisioni, il dialect guard e la presenza/contenuto delle statement SQL
della migrazione del backend PostgreSQL.
"""
import importlib.util
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
MIGRATION_PATH = REPO_ROOT / "migrations" / "versions" / "202611280005_create_apifunctions.py"
MIGRATION_HARDENING_PATH = REPO_ROOT / "migrations" / "versions" / "202611280006_api_hardening.py"


def load_migration():
    spec = importlib.util.spec_from_file_location("mig_api_functions", MIGRATION_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_hardening_migration():
    spec = importlib.util.spec_from_file_location("mig_api_hardening", MIGRATION_HARDENING_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_revision_chain():
    mod = load_migration()
    assert mod.revision == "202611280005_create_apifunctions"
    assert mod.down_revision == "202611280004_create_appointments"


def test_existing_revisions_unchanged():
    expected = {
        "202611280001_create_clients": None,
        "202611280002_create_services": "202611280001_create_clients",
        "202611280003_create_collaborator": "202611280002_create_services",
        "202611280004_create_appointments": "202611280003_create_collaborator",
        "202611280006_api_hardening": "202611280005_create_apifunctions",
    }
    for path in sorted((REPO_ROOT / "migrations" / "versions").glob("*.py")):
        if path.name.startswith("202611280005"):
            continue
        namespace = {}
        exec(path.read_text(), namespace)
        rev = namespace["revision"]
        down = namespace["down_revision"]
        assert rev in expected
        assert down == expected[rev]


def test_migration_is_postgresql_only():
    src = MIGRATION_PATH.read_text()
    assert 'if op.get_context().dialect.name != "postgresql":' in src
    # su SQLite la migrazione non deve eseguire nulla
    mod = load_migration()
    assert mod.UPGRADE_SQL  # le statement SQL esistono ma non vengono eseguite su SQLite


def test_upgrade_sql_contains_functions():
    mod = load_migration()
    sql = "\n".join(mod.UPGRADE_SQL)
    assert "CREATE SCHEMA IF NOT EXISTS api" in sql
    assert "CREATE FUNCTION api.get_public_services()" in sql
    assert "CREATE FUNCTION api.get_public_availability(" in sql
    assert "CREATE FUNCTION api.create_public_booking(" in sql
    # sicurezza: SECURITY INVOKER e search_path vuoto
    assert "SECURITY INVOKER" in sql
    assert "SET search_path = ''" in sql


def test_privileges_model():
    mod = load_migration()
    sql = "\n".join(mod.UPGRADE_SQL)
    # nessun grant a anon/authenticated sulle funzioni e sullo schema api
    assert "REVOKE ALL ON SCHEMA api FROM PUBLIC, anon, authenticated" in sql
    assert "REVOKE ALL ON FUNCTION api.get_public_services() FROM PUBLIC, anon, authenticated" in sql
    assert "REVOKE ALL ON FUNCTION api.get_public_availability(integer, date, integer, integer) FROM PUBLIC, anon, authenticated" in sql
    assert "REVOKE ALL ON FUNCTION api.create_public_booking(text, text, text, integer, integer, date, time) FROM PUBLIC, anon, authenticated" in sql
    # EXECUTE solo per service_role
    assert "GRANT EXECUTE ON FUNCTION api.get_public_services() TO service_role" in sql
    assert "GRANT EXECUTE ON FUNCTION api.get_public_availability(integer, date, integer, integer) TO service_role" in sql
    assert "GRANT EXECUTE ON FUNCTION api.create_public_booking(text, text, text, integer, integer, date, time) TO service_role" in sql
    # tabelle interne non esposte
    for table in ("clients", "services", "collaborators", "appointments"):
        assert f"REVOKE ALL ON TABLE barber_app.{table} FROM PUBLIC, anon, authenticated" in sql
    # service_role: SELECT su tutte le tabelle interne, INSERT su clients e appointments
    for table in ("clients", "services", "collaborators", "appointments"):
        assert f"GRANT SELECT ON TABLE barber_app.{table} TO service_role" in sql
    assert "GRANT INSERT ON TABLE barber_app.clients TO service_role" in sql
    assert "GRANT INSERT ON TABLE barber_app.appointments TO service_role" in sql
    # sequenze: USAGE e SELECT
    for seq in ("clients_id_seq", "services_id_seq", "collaborators_id_seq", "appointments_id_seq"):
        assert f"GRANT USAGE, SELECT ON SEQUENCE barber_app.{seq} TO service_role" in sql


def test_downgrade_sql():
    mod = load_migration()
    sql = "\n".join(mod.DOWNGRADE_SQL)
    assert "DROP FUNCTION IF EXISTS api.get_public_services()" in sql
    assert "DROP FUNCTION IF EXISTS api.get_public_availability(integer, date, integer, integer)" in sql
    assert "DROP FUNCTION IF EXISTS api.create_public_booking(text, text, text, integer, integer, date, time)" in sql
    assert "DROP SCHEMA api" in sql
    # il downgrade non deve toccare le tabelle interne
    for table in ("clients", "services", "collaborators", "appointments"):
        assert f"DROP TABLE barber_app.{table}" not in sql


def test_offline_sql_generation_is_noop_for_sqlite():
    """L'output offline di Alembic per SQLite non deve contenere oggetti api."""
    import subprocess
    import sys
    from alembic.config import Config

    cfg = Config(str(REPO_ROOT / "alembic.ini"))
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", str(REPO_ROOT / "alembic.ini"),
         "upgrade", "head", "--sql"],
        capture_output=True, text=True, cwd=str(REPO_ROOT), timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "CREATE SCHEMA api" not in result.stdout
    assert "api.get_public_services" not in result.stdout


def test_hardening_revision_chain():
    mod = load_hardening_migration()
    assert mod.revision == "202611280006_api_hardening"
    assert mod.down_revision == "202611280005_create_apifunctions"


def test_hardening_upgrade_sql_uses_create_or_replace():
    mod = load_hardening_migration()
    sql = "\n".join(mod.UPGRADE_SQL)
    assert "CREATE OR REPLACE FUNCTION api.get_public_services()" in sql
    assert "CREATE OR REPLACE FUNCTION api.get_public_availability(" in sql
    assert "CREATE OR REPLACE FUNCTION api.create_public_booking(" in sql


def test_hardening_upgrade_sql_contains_new_checks():
    mod = load_hardening_migration()
    sql = "\n".join(mod.UPGRADE_SQL)
    # validazione orari del collaboratore (in get_public_availability e create_public_booking)
    assert "v_collab.start_time IS NULL OR v_collab.end_time IS NULL" in sql
    # blocco date/ora passate in create_public_booking
    assert "IF p_date < CURRENT_DATE THEN" in sql
    assert "IF p_date = CURRENT_DATE AND p_time <= CURRENT_TIME THEN" in sql
    # griglia degli slot (step 15 min da start_time)
    assert "(EXTRACT(EPOCH FROM p_time)::int / 60 - EXTRACT(EPOCH FROM v_collab.start_time)::int / 60) % 15 <> 0" in sql


def test_hardening_downgrade_restores_original_definitions():
    mod = load_hardening_migration()
    sql = "\n".join(mod.DOWNGRADE_SQL)
    # le definizioni originali non usano CREATE OR REPLACE
    assert "CREATE FUNCTION api.get_public_services()" in sql
    assert "CREATE FUNCTION api.get_public_availability(" in sql
    assert "CREATE FUNCTION api.create_public_booking(" in sql
    assert "CREATE OR REPLACE" not in sql
