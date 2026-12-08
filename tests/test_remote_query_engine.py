from pathlib import Path

import pytest
from sqlalchemy.orm import Session

import db.database as database
import services.database_mode_service as mode_service
from db.remote_session import RemoteSession

PROJECT_ROOT = Path(__file__).resolve().parent.parent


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


def test_impostazioni_disables_local_tab_in_remote_mode():
    source = (PROJECT_ROOT / "app_pages" / "7_Impostazioni.py").read_text(encoding="utf-8")

    assert 'if mode == "remote":' in source
    assert "Le statistiche e i backup locali sono disabilitati" in source


def test_app_source_does_not_call_init_db_in_remote_branch():
    source = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")

    first_init = source.find("init_db()")
    assert first_init != -1
    before = source[:first_init]
    assert 'if mode != "remote":' in before
