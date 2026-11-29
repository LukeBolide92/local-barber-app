from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine, text

from db.database import Base
from services.supabase_bootstrap_service import (
    SupabaseBootstrapError,
    analyze_schema,
    apply_migrations,
    bootstrap_database,
    run_remote_migration_via_management_api,
    stamp_schema,
    verify_project_connection,
)
from utils.supabase import extract_project_ref


class TestVerifyProjectConnection:
    def test_missing_url_or_pat_raises(self):
        with pytest.raises(SupabaseBootstrapError):
            verify_project_connection("", "pat-token")

    def test_missing_pat_raises(self):
        with pytest.raises(SupabaseBootstrapError):
            verify_project_connection("https://abc123xyz.supabase.co", "")

    @patch("services.supabase_bootstrap_service.requests.get")
    def test_success_returns_ok(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {"ref": "abc123xyz"}
        mock_get.return_value = mock_response

        result = verify_project_connection("https://abc123xyz.supabase.co", "pat-token")

        assert result["status"] == "ok"
        assert result["project_ref"] == "abc123xyz"
        assert result["project"] == {"ref": "abc123xyz"}
        mock_get.assert_called_once()

    @patch("services.supabase_bootstrap_service.requests.get")
    def test_success_passes_verify_false(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        result = verify_project_connection("https://abc123xyz.supabase.co", "pat-token", verify=False)

        assert result["status"] == "ok"
        assert mock_get.call_args.kwargs["verify"] is False

    @patch("services.supabase_bootstrap_service.requests.get")
    def test_sends_bearer_token(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        verify_project_connection("https://abc123xyz.supabase.co", "pat-token")

        call_kwargs = mock_get.call_args.kwargs
        assert call_kwargs["headers"]["Authorization"] == "Bearer pat-token"

    @patch("services.supabase_bootstrap_service.requests.get")
    def test_unauthorized_raises(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_get.return_value = mock_response

        with pytest.raises(SupabaseBootstrapError):
            verify_project_connection("https://abc123xyz.supabase.co", "pat-token")

    @patch("services.supabase_bootstrap_service.requests.get")
    def test_not_found_raises(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_get.return_value = mock_response

        with pytest.raises(SupabaseBootstrapError):
            verify_project_connection("https://abc123xyz.supabase.co", "pat-token")

    @patch("services.supabase_bootstrap_service.requests.get")
    def test_server_error_raises(self, mock_get):
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_get.return_value = mock_response

        with pytest.raises(SupabaseBootstrapError):
            verify_project_connection("https://abc123xyz.supabase.co", "pat-token")

    @patch("services.supabase_bootstrap_service.requests.get")
    def test_connection_error_raises_supabase_error(self, mock_get):
        from requests.exceptions import ConnectionError as RequestsConnectionError

        mock_get.side_effect = RequestsConnectionError("connection refused")

        with pytest.raises(SupabaseBootstrapError):
            verify_project_connection("https://abc123xyz.supabase.co", "pat-token")


class TestStampSchema:
    def test_stamp_marks_db_as_head(self):
        db_file = Path("/tmp/test_stamp_schema.db")
        if db_file.exists():
            db_file.unlink()
        engine = create_engine(f"sqlite:///{db_file}")
        stamp_schema(f"sqlite:///{db_file}", "head")
        with engine.begin() as conn:
            rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        assert rows[0][0] == "202611280004_create_appointments"


class TestAnalyzeSchema:
    def test_empty_database_returns_empty(self):
        engine = create_engine("sqlite:///:memory:")
        result = analyze_schema(engine)
        assert result["status"] == "empty"
        assert result["missing_tables"] == sorted(set(Base.metadata.tables.keys()))

    def test_ready_database_returns_ready(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        result = analyze_schema(engine)
        assert result["status"] == "ready"

    def test_incomplete_database_returns_incomplete(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine, tables=[Base.metadata.tables["clients"]])
        result = analyze_schema(engine)
        assert result["status"] == "incomplete"
        assert result["missing_tables"] == sorted(set(Base.metadata.tables.keys()) - {"clients"})


class TestApplyMigrations:
    def test_apply_migrations_creates_schema_on_empty_db(self):
        db_file = Path("/tmp/test_apply_migrations_fresh.db")
        if db_file.exists():
            db_file.unlink()
        url = f"sqlite:///{db_file}"
        apply_migrations(url, "head")
        engine = create_engine(url)
        result = analyze_schema(engine)
        assert result["status"] == "ready"
        with engine.begin() as conn:
            rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        assert rows[0][0] == "202611280004_create_appointments"
        engine.dispose()

    def test_apply_migrations_idempotent_on_ready_db(self):
        db_file = Path("/tmp/test_apply_migrations_fresh.db")
        if db_file.exists():
            db_file.unlink()
        url = f"sqlite:///{db_file}"
        apply_migrations(url, "head")
        apply_migrations(url, "head")
        engine = create_engine(url)
        result = analyze_schema(engine)
        assert result["status"] == "ready"
        engine.dispose()


class TestBootstrapDatabase:
    @patch("services.supabase_bootstrap_service.verify_project_connection")
    def test_bootstrap_database_ready_returns_not_migrated(self, mock_verify):
        mock_verify.return_value = {"status": "ok", "project_ref": "abc123xyz"}
        db_file = Path("/tmp/test_bootstrap_ready.db")
        if db_file.exists():
            db_file.unlink()
        url = f"sqlite:///{db_file}"
        engine = create_engine(url)
        Base.metadata.create_all(engine)
        engine.dispose()

        result = bootstrap_database("https://abc123xyz.supabase.co", "pat-token", url)

        assert result["status"] == "ready"
        assert result["migrated"] is False
        mock_verify.assert_called_once()

    @patch("services.supabase_bootstrap_service.verify_project_connection")
    def test_bootstrap_database_empty_applies_migrations(self, mock_verify):
        mock_verify.return_value = {"status": "ok", "project_ref": "abc123xyz"}
        db_file = Path("/tmp/test_bootstrap_empty_v1.db")
        if db_file.exists():
            db_file.unlink()
        url = f"sqlite:///{db_file}"

        result = bootstrap_database("https://abc123xyz.supabase.co", "pat-token", url)

        assert result["migrated"] is True
        assert result["status"] == "ready"


class TestRunRemoteMigrationViaManagementApi:
    @patch("services.supabase_bootstrap_service.requests.post")
    def test_run_remote_migration_ok(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_post.return_value = mock_response

        result = run_remote_migration_via_management_api("https://abc123xyz.supabase.co", "pat-token")

        assert result["status"] == "ok"
        assert result["project_ref"] == "abc123xyz"
        assert mock_post.call_count == 3

    @patch("services.supabase_bootstrap_service.requests.post")
    def test_run_remote_migration_unauthorized(self, mock_post):
        mock_response = MagicMock()
        mock_response.status_code = 401
        mock_post.return_value = mock_response

        with pytest.raises(SupabaseBootstrapError):
            run_remote_migration_via_management_api("https://abc123xyz.supabase.co", "pat-token")
