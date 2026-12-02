import pytest
from sqlalchemy.orm import Session

import db.database as database
import services.database_mode_service as mode_service
from db.remote_session import RemoteSession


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
