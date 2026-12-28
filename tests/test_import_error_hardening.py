"""Tests para Issue #144: hardening de import error, debug flag e init_db en lifespan."""

import importlib.util
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import api.main as main
from api.core.config.config import Config

MAIN_PATH = Path(main.__file__).resolve()


def _load_isolated_broken_main(monkeypatch, *, break_error_html: bool = False):
    """Carga una copia aislada de api/main.py simulando fallo de arranque sin mutar sys.modules['api.main']."""
    module_name = "_isolated_broken_api_main"
    spec = importlib.util.spec_from_file_location(module_name, MAIN_PATH)
    assert spec is not None and spec.loader is not None
    broken_mod = importlib.util.module_from_spec(spec)

    monkeypatch.setattr(
        Config,
        "validate",
        classmethod(lambda cls: (_ for _ in ()).throw(RuntimeError("internal-secret-boom-xyz"))),
    )
    if break_error_html:
        monkeypatch.setitem(sys.modules, "api.utils.html.error_html", None)

    sys.modules[module_name] = broken_mod
    try:
        spec.loader.exec_module(broken_mod)
        return broken_mod
    except Exception:
        sys.modules.pop(module_name, None)
        raise


def test_config_is_debug_reads_env_dynamically(monkeypatch):
    """Config.is_debug evalúa APP_DEBUG y ENV dinámicamente."""
    monkeypatch.delenv("APP_DEBUG", raising=False)
    monkeypatch.delenv("ENV", raising=False)
    assert Config.is_debug() is False

    monkeypatch.setenv("ENV", "development")
    assert Config.is_debug() is True

    monkeypatch.setenv("ENV", "local")
    assert Config.is_debug() is True

    monkeypatch.setenv("APP_DEBUG", "false")
    assert Config.is_debug() is False

    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("APP_DEBUG", "true")
    assert Config.is_debug() is True

    monkeypatch.setenv("APP_DEBUG", "1")
    assert Config.is_debug() is True


def test_import_error_hidden_when_debug_disabled(monkeypatch):
    """Sin debug, / devuelve 503 HTML genérico y /__import_error devuelve 404."""
    original_main = sys.modules.get("api.main")
    monkeypatch.delenv("APP_DEBUG", raising=False)
    monkeypatch.setenv("ENV", "production")

    broken_mod = _load_isolated_broken_main(monkeypatch)
    try:
        broken_client = TestClient(broken_mod.app, raise_server_exceptions=False)

        root_res = broken_client.get("/")
        assert root_res.status_code == 503
        assert "text/html" in root_res.headers["content-type"]
        assert "internal-secret-boom-xyz" not in root_res.text
        assert "/__import_error" not in root_res.text
        assert "/logo_center.svg" in root_res.text

        err_res = broken_client.get("/__import_error")
        assert err_res.status_code == 404
        assert err_res.json() == {"status": "Error", "message": "Not Found"}
        assert "traceback" not in err_res.text
    finally:
        sys.modules.pop("_isolated_broken_api_main", None)
        assert sys.modules.get("api.main") is original_main


def test_import_error_exposed_when_debug_enabled(monkeypatch):
    """Con debug activo, / muestra diagnóstico y /__import_error expone el traceback."""
    original_main = sys.modules.get("api.main")
    monkeypatch.setenv("APP_DEBUG", "true")

    broken_mod = _load_isolated_broken_main(monkeypatch)
    try:
        broken_client = TestClient(broken_mod.app, raise_server_exceptions=False)

        root_res = broken_client.get("/")
        assert root_res.status_code == 503
        assert "text/html" in root_res.headers["content-type"]
        assert "internal-secret-boom-xyz" in root_res.text
        assert "/__import_error" in root_res.text

        err_res = broken_client.get("/__import_error")
        assert err_res.status_code == 200
        body = err_res.json()
        assert isinstance(body["traceback"], list) and len(body["traceback"]) > 0
        assert "internal-secret-boom-xyz" in "\n".join(body["traceback"])
    finally:
        sys.modules.pop("_isolated_broken_api_main", None)
        assert sys.modules.get("api.main") is original_main


def test_import_error_uses_inline_html_if_error_html_fails(monkeypatch):
    """El bloque except es autocontenido incluso si error_html no puede importarse."""
    original_main = sys.modules.get("api.main")
    monkeypatch.delenv("APP_DEBUG", raising=False)
    monkeypatch.setenv("ENV", "production")

    broken_mod = _load_isolated_broken_main(monkeypatch, break_error_html=True)
    try:
        broken_client = TestClient(broken_mod.app, raise_server_exceptions=False)
        root_res = broken_client.get("/")
        assert root_res.status_code == 503
        assert "text/html" in root_res.headers["content-type"]
        assert "internal-secret-boom-xyz" not in root_res.text
    finally:
        sys.modules.pop("_isolated_broken_api_main", None)
        assert sys.modules.get("api.main") is original_main


@pytest.mark.parametrize(
    ("env_vars", "expected_calls"),
    [
        ({"DATABASE_URL": "postgresql://user:pass@host/db", "ENV": "production"}, 0),
        ({"DATABASE_URL": "postgresql://user:pass@host/db", "APP_DEBUG": "true"}, 1),
        ({"DATABASE_URL": "postgresql://user:pass@host/db", "ENV": "development"}, 1),
        ({"DATABASE_URL": "postgresql://user:pass@host/db", "RUN_INIT_DB_ON_STARTUP": "true"}, 1),
        ({"DATABASE_URL": "sqlite:///:memory:", "ENV": "production"}, 1),
    ],
)
def test_lifespan_skips_init_db_in_production_postgres(monkeypatch, env_vars, expected_calls):
    """init_db() solo corre en debug, SQLite o bajo flag explícito RUN_INIT_DB_ON_STARTUP."""
    monkeypatch.delenv("APP_DEBUG", raising=False)
    monkeypatch.delenv("ENV", raising=False)
    monkeypatch.delenv("RUN_INIT_DB_ON_STARTUP", raising=False)
    for key, val in env_vars.items():
        monkeypatch.setenv(key, val)

    with patch("api.services.bd_service.init_db") as mock_init:
        with TestClient(main.app):
            pass
        assert mock_init.call_count == expected_calls
