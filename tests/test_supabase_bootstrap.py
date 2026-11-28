from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import create_engine, text

from db.database import Base
from services.supabase_bootstrap_service import SupabaseBootstrapError, analyze_schema, stamp_schema, verify_project_connection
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
        engine = create_engine("sqlite:////tmp/test_stamp_schema.db")
        stamp_schema("sqlite:////tmp/test_stamp_schema.db", "head")
        with engine.begin() as conn:
            rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        assert rows[0][0] == "0001_initial_schema"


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
