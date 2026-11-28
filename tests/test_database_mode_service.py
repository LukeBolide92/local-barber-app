import json
from pathlib import Path

import pytest

from services import database_mode_service as mode_service
from services.database_mode_service import get_mode, set_mode


def _mode_file(root: Path) -> Path:
    return root / "data" / "database_mode.json"


def test_get_mode_returns_none_when_file_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(mode_service, "_APP_ROOT", tmp_path)
    assert get_mode() is None


def test_set_mode_writes_file(tmp_path, monkeypatch):
    monkeypatch.setattr(mode_service, "_APP_ROOT", tmp_path)
    assert set_mode("local") is True
    assert _mode_file(tmp_path).exists()
    assert json.loads(_mode_file(tmp_path).read_text(encoding="utf-8"))["mode"] == "local"


def test_get_mode_reads_back_local(tmp_path, monkeypatch):
    monkeypatch.setattr(mode_service, "_APP_ROOT", tmp_path)
    assert set_mode("local") is True
    assert get_mode() == "local"


def test_get_mode_reads_back_remote(tmp_path, monkeypatch):
    monkeypatch.setattr(mode_service, "_APP_ROOT", tmp_path)
    assert set_mode("remote") is True
    assert get_mode() == "remote"


def test_get_mode_returns_none_for_invalid_value(tmp_path, monkeypatch):
    monkeypatch.setattr(mode_service, "_APP_ROOT", tmp_path)
    _mode_file(tmp_path).parent.mkdir(parents=True, exist_ok=True)
    _mode_file(tmp_path).write_text(json.dumps({"mode": "mysql"}), encoding="utf-8")
    assert get_mode() is None


def test_set_mode_rejects_invalid_value(tmp_path, monkeypatch):
    monkeypatch.setattr(mode_service, "_APP_ROOT", tmp_path)
    assert set_mode("mysql") is False
