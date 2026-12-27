"""Issue #122: handler genérico de logging para notificar cualquier error vía AlertDispatcher."""

import asyncio
import logging
import threading
from unittest.mock import AsyncMock

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from api.core.alerts import AlertEvent, AlertLoggingHandler
import api.core.alerts.dispatcher as dispatcher_module
from api.core.logging.logger import configure_logging, get_logger
import api.main as main
from api.utils.constants.constants import Constants as c


def test_configure_logging_attaches_alert_handler_idempotently():
    """configure_logging() adjunta exactamente un AlertLoggingHandler al logger raíz."""
    root = configure_logging()
    configure_logging()

    alert_handlers = [h for h in root.handlers if isinstance(h, AlertLoggingHandler)]
    assert len(alert_handlers) == 1


@pytest.mark.asyncio
async def test_error_and_critical_logs_dispatch_alerts():
    """logger.error y logger.critical disparan AlertEvent con severidad y detalles."""
    fake_dispatcher = AsyncMock()
    handler = AlertLoggingHandler(dispatcher=fake_dispatcher)

    logger = logging.getLogger(f"{c.LOGGER_NAMESPACE}.test_dispatch")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addHandler(handler)
    try:
        logger.error("Fallo en servicio %s", "BCV")
        logger.critical("Caída crítica de BD")
        await asyncio.sleep(0)
    finally:
        logger.removeHandler(handler)

    assert fake_dispatcher.notify.await_count == 2
    first_event = fake_dispatcher.notify.await_args_list[0].args[0]
    second_event = fake_dispatcher.notify.await_args_list[1].args[0]

    assert first_event.source == f"{c.LOGGER_NAMESPACE}.test_dispatch"
    assert first_event.error_type == "LogError"
    assert first_event.message == "Fallo en servicio BCV"
    assert first_event.severity == "error"
    assert first_event.details["level"] == "ERROR"

    assert second_event.severity == "critical"
    assert second_event.message == "Caída crítica de BD"


@pytest.mark.asyncio
async def test_exception_log_captures_exception_type():
    """logger.exception captura el nombre real de la excepción como error_type."""
    fake_dispatcher = AsyncMock()
    handler = AlertLoggingHandler(dispatcher=fake_dispatcher)

    logger = logging.getLogger(f"{c.LOGGER_NAMESPACE}.test_exception")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addHandler(handler)
    try:
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            logger.exception("Error inesperado")
        await asyncio.sleep(0)
    finally:
        logger.removeHandler(handler)

    fake_dispatcher.notify.assert_awaited_once()
    event = fake_dispatcher.notify.await_args.args[0]
    assert event.error_type == "RuntimeError"
    assert event.severity == "error"
    assert event.message == "Error inesperado"


def test_sync_thread_dispatch_works_without_running_event_loop():
    """Fuera de un event loop, AlertLoggingHandler despacha sin bloquear ni fallar."""
    done = threading.Event()
    received = []

    class SyncFakeDispatcher:
        async def notify(self, event: AlertEvent):
            received.append(event)
            done.set()
            return {}

    handler = AlertLoggingHandler(dispatcher=SyncFakeDispatcher())  # type: ignore[arg-type]
    logger = logging.getLogger(f"{c.LOGGER_NAMESPACE}.test_sync")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addHandler(handler)
    try:
        logger.error("Error síncrono")
        assert done.wait(timeout=2.0)
    finally:
        logger.removeHandler(handler)

    assert len(received) == 1
    assert received[0].message == "Error síncrono"


@pytest.mark.asyncio
async def test_info_warning_skip_alert_and_alerts_namespace_are_ignored():
    """Ignora INFO/WARNING, logs con skip_alert=True y logs de dolartracker.alerts."""
    fake_dispatcher = AsyncMock()
    handler = AlertLoggingHandler(dispatcher=fake_dispatcher)

    app_logger = logging.getLogger(f"{c.LOGGER_NAMESPACE}.test_ignore")
    alerts_logger = get_logger("alerts")
    app_logger.setLevel(logging.DEBUG)
    alerts_logger.setLevel(logging.DEBUG)
    app_logger.propagate = False
    alerts_logger.propagate = False
    app_logger.addHandler(handler)
    alerts_logger.addHandler(handler)
    try:
        app_logger.info("info")
        app_logger.warning("warning")
        app_logger.error("ya notificado explícitamente", extra={"skip_alert": True})
        alerts_logger.error("fallo interno en canal de alertas")
        await asyncio.sleep(0)
    finally:
        app_logger.removeHandler(handler)
        alerts_logger.removeHandler(handler)

    fake_dispatcher.notify.assert_not_awaited()


def test_http_500_exception_dispatches_alert(monkeypatch):
    """Un HTTPException >= 500 dispara alerta HTTP500, pero un 404 no."""
    called = []

    async def fake_dispatch(event: AlertEvent):
        called.append(event)
        return {"alerts.email": True}

    monkeypatch.setattr(main, "dispatch_alert", fake_dispatch)
    monkeypatch.setattr(dispatcher_module, "dispatch_alert", fake_dispatch)

    route_path = "/__test_http_500_alert"

    @main.app.get(route_path, include_in_schema=False)
    async def _raise_500():
        raise HTTPException(status_code=500, detail="fallo interno simulado")

    client = TestClient(main.app, raise_server_exceptions=False)
    try:
        res_404 = client.get("/ruta-inexistente-alert-check")
        assert res_404.status_code == 404
        assert len(called) == 0

        res_500 = client.get(route_path)
        assert res_500.status_code == 500
        assert len(called) == 1
        assert called[0].error_type == "HTTP500"
        assert called[0].severity == "error"
        assert called[0].endpoint == f"GET {route_path}"
    finally:
        main.app.router.routes = [
            r for r in main.app.router.routes if getattr(r, "path", None) != route_path
        ]
