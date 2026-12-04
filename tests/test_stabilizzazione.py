"""Test mirati ai problemi corretti in fase di stabilizzazione.

Riferimento: doc/ai-prompt/03-stabilizzazione/stabilizzazione.md
"""

import inspect
from datetime import date, time
from pathlib import Path

from sqlalchemy import create_engine, inspect as sa_inspect, text

from models import Appointment, Client, Collaborator, Service
from services.supabase_bootstrap_service import (
    apply_migrations,
    run_remote_migration_via_management_api,
    verify_project_connection,
)
from services.supabase_query_service import SupabaseQueryService
from db.remote_session import RemoteSession

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class FakeQueryService:
    """Fake del SupabaseQueryService usato per osservare le SQL inviate."""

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


class TestModelAnnotations:
    def test_annotations_accessible_for_all_models(self):
        """Con Python 3.14 (PEP 649) le annotazioni dei modelli devono essere
        accessibili anche se le classi correlate sono importate solo per
        il type checking."""
        for model in (Client, Service, Collaborator, Appointment):
            annotations = model.__annotations__
            assert isinstance(annotations, dict)
            column_names = set(model.__table__.columns.keys())
            assert column_names <= set(annotations.keys())

    def test_all_models_importable(self):
        import models

        assert set(models.__all__) == {"Client", "Service", "Collaborator", "Appointment"}


class TestDependencies:
    def test_requirements_lists_keyring(self):
        content = (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8")
        assert "keyring" in content


class TestVerifySSLConfig:
    """Il default e' True; il file .env (chiave SUPABASE_VERIFY_SSL) puo' disattivare."""

    def test_signature_defaults_are_auto_resolved(self):
        for func in (verify_project_connection, run_remote_migration_via_management_api):
            parameters = inspect.signature(func).parameters
            assert parameters["verify"].default is None

    def test_ssl_verify_defaults_to_true_without_dotenv(self, monkeypatch, tmp_path):
        from utils.supabase import ssl_verify

        monkeypatch.setenv("BARBER_DOTENV", str(tmp_path / "missing.env"))
        assert ssl_verify() is True

    def test_ssl_verify_reads_dotenv_false(self, tmp_path, monkeypatch):
        from utils.supabase import ssl_verify

        env_file = tmp_path / ".env"
        env_file.write_text("SUPABASE_VERIFY_SSL=false\n", encoding="utf-8")
        monkeypatch.setenv("BARBER_DOTENV", str(env_file))
        assert ssl_verify() is False

    def test_ssl_verify_reads_dotenv_true(self, tmp_path, monkeypatch):
        from utils.supabase import ssl_verify

        env_file = tmp_path / ".env"
        env_file.write_text("SUPABASE_VERIFY_SSL=true\n", encoding="utf-8")
        monkeypatch.setenv("BARBER_DOTENV", str(env_file))
        assert ssl_verify() is True

    def test_supabase_query_service_verify_defaults_to_true_without_dotenv(self, monkeypatch, tmp_path):
        monkeypatch.setenv("BARBER_DOTENV", str(tmp_path / "missing.env"))
        service = SupabaseQueryService()
        assert service.verify is True

    def test_supabase_query_service_verify_follows_dotenv(self, tmp_path, monkeypatch):
        env_file = tmp_path / ".env"
        env_file.write_text("SUPABASE_VERIFY_SSL=false\n", encoding="utf-8")
        monkeypatch.setenv("BARBER_DOTENV", str(env_file))
        service = SupabaseQueryService()
        assert service.verify is False

    def test_verify_project_connection_follows_dotenv(self, tmp_path, monkeypatch):
        from unittest.mock import MagicMock, patch

        env_file = tmp_path / ".env"
        env_file.write_text("SUPABASE_VERIFY_SSL=false" + chr(10), encoding="utf-8")
        monkeypatch.setenv("BARBER_DOTENV", str(env_file))

        with patch("services.supabase_bootstrap_service.requests.get") as mock_get:
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.json.return_value = {"ref": "abc123xyz"}
            mock_get.return_value = mock_response
            verify_project_connection("https://abc123xyz.supabase.co", "pat-token")

        assert mock_get.call_args.kwargs["verify"] is False


class TestRemoteSessionInsertDefaults:
    def _appointment(self, **kwargs):
        values = dict(
            client_id=1,
            service_id=1,
            collaborator_id=1,
            date=date(2026, 12, 2),
            time=time(10, 30),
            price=20.0,
            duration_minutes=30,
        )
        values.update(kwargs)
        return Appointment(**values)

    def test_appointment_insert_includes_python_defaults(self):
        query = FakeQueryService([("SELECT nextval", [{"nextval": "42"}])])
        session = RemoteSession(query)
        session.add(self._appointment())

        session.commit()

        insert_call = next(c for c in query.calls if "INSERT INTO barber_app.appointments" in c)
        assert "NULL, 'BOOKED', 'UNPAID'" in insert_call

    def test_appointment_insert_respects_explicit_status(self):
        query = FakeQueryService([("SELECT nextval", [{"nextval": "42"}])])
        session = RemoteSession(query)
        session.add(self._appointment(status=Appointment.STATUS_CANCELLED))

        session.commit()

        insert_call = next(c for c in query.calls if "INSERT INTO barber_app.appointments" in c)
        assert "NULL, 'CANCELLED', 'UNPAID'" in insert_call


class TestSqliteMigrations:
    def test_migrations_create_foreign_keys_and_matching_columns(self, tmp_path):
        db_file = tmp_path / "stabilizzazione.db"
        url = f"sqlite:///{db_file}"
        apply_migrations(url, "head")

        engine = create_engine(url)

        with engine.connect() as conn:
            fk_rows = conn.execute(
                text("PRAGMA foreign_key_list(appointments)")
            ).fetchall()
        referred_tables = sorted({row[2] for row in fk_rows})
        assert referred_tables == ["clients", "collaborators", "services"]

        inspector = sa_inspect(engine)
        columns = {c["name"]: c for c in inspector.get_columns("collaborators")}
        assert columns["name"]["type"].length == 100

        engine.dispose()
