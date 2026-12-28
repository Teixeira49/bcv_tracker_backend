"""Tests para Issue #144: readiness check (GET /health/ready) y liveness (GET /health)."""

import threading
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

import api.main as main
from api.services import bd_service
from api.utils.constants.constants import Constants as c

client = TestClient(main.app, raise_server_exceptions=False)


def test_health_liveness_does_not_query_db(monkeypatch):
    """GET /health permanece como liveness ligero sin tocar la base de datos."""
    called = False

    def _boom():
        nonlocal called
        called = True
        return True

    monkeypatch.setattr(bd_service, "check_db_ready", _boom)

    res = client.get("/health")

    assert res.status_code == 200
    assert res.json() == {
        "status": "ok",
        "version": c.VERSION,
        "app_name": c.APP_NAME,
    }
    assert called is False


def test_health_ready_returns_200_when_db_is_healthy(monkeypatch):
    """GET /health/ready devuelve 200 cuando SELECT 1 responde y corre en worker thread."""
    caller_threads = []

    def _ok_ready():
        caller_threads.append(threading.get_ident())
        return True

    monkeypatch.setattr(bd_service, "check_db_ready", _ok_ready)

    main_thread = threading.get_ident()
    res = client.get("/health/ready")

    assert res.status_code == 200
    assert res.json() == {
        "status": "ok",
        "version": c.VERSION,
        "app_name": c.APP_NAME,
    }
    assert len(caller_threads) == 1
    assert caller_threads[0] != main_thread


def test_health_ready_returns_503_when_db_raises(monkeypatch):
    """GET /health/ready devuelve 503 ErrorResponse sin filtrar detalles internos."""
    secret_dsn = "postgresql://admin:supersecret@db.internal:5432/prod"

    def _failing_ready():
        raise ConnectionError(f"could not connect to {secret_dsn}")

    monkeypatch.setattr(bd_service, "check_db_ready", _failing_ready)

    res = client.get("/health/ready")

    assert res.status_code == 503
    body = res.json()
    assert body["status"] == c.STATUS_ERROR_MSG
    assert "message" in body and body["message"]
    assert secret_dsn not in res.text
    assert "supersecret" not in res.text


def test_health_ready_returns_503_when_check_returns_false(monkeypatch):
    """GET /health/ready devuelve 503 si check_db_ready retorna False."""
    monkeypatch.setattr(bd_service, "check_db_ready", lambda: False)

    res = client.get("/health/ready")

    assert res.status_code == 503
    assert res.json()["status"] == c.STATUS_ERROR_MSG


def test_check_db_ready_executes_select_1_and_closes_session():
    """check_db_ready ejecuta SELECT 1 y cierra la sesión incluso ante fallo."""
    fake_session = MagicMock()
    with patch("api.services.bd_service.SessionLocal", return_value=fake_session):
        assert bd_service.check_db_ready() is True

    fake_session.execute.assert_called_once()
    executed_sql = str(fake_session.execute.call_args.args[0])
    assert "SELECT 1" in executed_sql
    fake_session.close.assert_called_once()

    failing_session = MagicMock()
    failing_session.execute.side_effect = RuntimeError("db down")
    with patch("api.services.bd_service.SessionLocal", return_value=failing_session):
        try:
            bd_service.check_db_ready()
            assert False, "Se esperaba que propagara RuntimeError"
        except RuntimeError:
            pass
    failing_session.close.assert_called_once()
