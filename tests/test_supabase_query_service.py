import pytest

import services.supabase_query_service as mod


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeHttp:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


@pytest.fixture()
def saved_vault(monkeypatch):
    monkeypatch.setattr(mod, "list_saved_project_refs", lambda: ["ref123"])
    monkeypatch.setattr(mod, "read_pat", lambda ref: "secret-pat-123")


def test_execute_sql_sends_pat_only_in_authorization_header(saved_vault):
    http = FakeHttp(FakeResponse(200, {"rows": [{"id": 1}]}))
    service = mod.SupabaseQueryService(http=http)

    rows = service.execute_sql("SELECT 1")

    assert rows == [{"id": 1}]
    url, kwargs = http.calls[0]
    assert url == "https://api.supabase.com/v1/projects/ref123/database/query"
    assert kwargs["headers"] == {"Authorization": "Bearer secret-pat-123"}
    assert kwargs["json"] == {"query": "SELECT 1"}
    assert "secret-pat-123" not in url


def test_execute_sql_accepts_plain_list_response(saved_vault):
    http = FakeHttp(FakeResponse(200, [{"count": 3}]))
    service = mod.SupabaseQueryService(http=http)

    assert service.execute_sql("SELECT count(*)") == [{"count": 3}]


def test_missing_pat_raises_credentials_error(monkeypatch):
    monkeypatch.setattr(mod, "list_saved_project_refs", lambda: ["ref123"])
    monkeypatch.setattr(mod, "read_pat", lambda ref: None)
    service = mod.SupabaseQueryService(http=FakeHttp(FakeResponse()))

    with pytest.raises(mod.SupabaseCredentialsError, match="Credenziali Supabase mancanti"):
        service.execute_sql("SELECT 1")


def test_no_saved_project_raises_credentials_error(monkeypatch):
    monkeypatch.setattr(mod, "list_saved_project_refs", lambda: [])
    service = mod.SupabaseQueryService(http=FakeHttp(FakeResponse()))

    with pytest.raises(mod.SupabaseCredentialsError):
        service.execute_sql("SELECT 1")


def test_401_error_is_redacted(saved_vault):
    http = FakeHttp(FakeResponse(401, text="token secret-pat-123 non valido"))
    service = mod.SupabaseQueryService(http=http)

    with pytest.raises(mod.SupabaseCredentialsError) as exc:
        service.execute_sql("SELECT 1")

    assert "secret-pat-123" not in str(exc.value)


def test_500_error_is_redacted(saved_vault):
    http = FakeHttp(FakeResponse(500, text="errore con secret-pat-123"))
    service = mod.SupabaseQueryService(http=http)

    with pytest.raises(mod.SupabaseQueryError) as exc:
        service.execute_sql("SELECT 1")

    assert "secret-pat-123" not in str(exc.value)
