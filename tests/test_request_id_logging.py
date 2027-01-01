"""Tests para Issue #145: middleware ASGI X-Request-ID y logs JSON estructurados."""

import json
import logging
from unittest.mock import AsyncMock
import uuid

from fastapi.testclient import TestClient
from starlette.middleware.base import BaseHTTPMiddleware

import api.controller.venezuela_controller as ctrl
from api.core import dependencies
from api.core.alerts import AlertEvent, TelegramAlertChannel
from api.core.logging.logger import (
    JsonLogFormatter,
    TextLogFormatter,
    configure_logging,
    get_logger,
)
from api.core.middleware import RequestIDMiddleware, get_request_id, request_id_var
from api.core.telegram import TelegramBotClient
import api.main as main
from api.utils.constants.constants import Constants as c
from api.utils.html.alert_email_html import alert_email_html

client = TestClient(main.app, raise_server_exceptions=False)


def test_request_id_middleware_is_pure_asgi_and_registered_outermost():
    """RequestIDMiddleware no hereda de BaseHTTPMiddleware y envuelve todo el stack."""
    assert not issubclass(RequestIDMiddleware, BaseHTTPMiddleware)
    stack = main.app.build_middleware_stack()
    assert isinstance(stack, RequestIDMiddleware)


def test_cors_constants_and_headers_include_x_request_id():
    """CORS expone y permite X-Request-ID."""
    assert c.REQUEST_ID_HEADER in c.CORS_ALLOW_HEADERS
    assert c.REQUEST_ID_HEADER in c.CORS_EXPOSE_HEADERS

    res = client.get("/health", headers={"Origin": "http://localhost:3000"})
    assert res.status_code == 200
    assert c.REQUEST_ID_HEADER.lower() in {
        h.strip().lower()
        for h in res.headers.get("access-control-expose-headers", "").split(",")
        if h.strip()
    }


def test_request_id_generated_and_propagated_across_responses_and_errors(monkeypatch):
    """Toda respuesta incluye X-Request-ID y respeta/sanitiza el entrante."""
    # Sin header: genera UUID4 válido
    res = client.get("/health")
    assert res.status_code == 200
    generated = res.headers.get(c.REQUEST_ID_HEADER)
    assert generated is not None
    assert str(uuid.UUID(generated)) == generated
    assert get_request_id() is None

    # Con header entrante válido: se respeta
    res_custom = client.get("/health", headers={c.REQUEST_ID_HEADER: "req-custom-123"})
    assert res_custom.status_code == 200
    assert res_custom.headers.get(c.REQUEST_ID_HEADER) == "req-custom-123"
    assert get_request_id() is None

    # Sanitización: recorta a 128 chars y limpia espacios/control
    oversized = "  abc\t123_" + ("x" * 200)
    res_sanitized = client.get("/health", headers={c.REQUEST_ID_HEADER: oversized})
    returned = res_sanitized.headers.get(c.REQUEST_ID_HEADER)
    assert returned is not None
    assert len(returned) == c.REQUEST_ID_MAX_LENGTH
    assert "\t" not in returned and " " not in returned

    # También presente en respuestas de error (404 / 500)
    res_404 = client.get("/ruta-que-no-existe", headers={c.REQUEST_ID_HEADER: "err-404"})
    assert res_404.status_code == 404
    assert res_404.headers.get(c.REQUEST_ID_HEADER) == "err-404"

    monkeypatch.setattr(
        dependencies.dollar_service,
        "getCurrenciesByBCV",
        AsyncMock(side_effect=RuntimeError("boom")),
    )
    res_500 = client.get(
        f"{c.API_V1_STR}/venezuela/bcv",
        headers={c.REQUEST_ID_HEADER: "err-500"},
    )
    assert res_500.status_code == 500
    assert res_500.headers.get(c.REQUEST_ID_HEADER) == "err-500"
    assert get_request_id() is None


def test_json_and_text_formatters_include_request_id_and_extras(monkeypatch, capsys):
    """JsonLogFormatter emite JSON válido de 1 línea y TextLogFormatter incluye [req=...]."""
    monkeypatch.setenv("LOG_FORMAT", "json")
    configure_logging()

    token = request_id_var.set("req-trace-99")
    try:
        record = logging.LogRecord(
            name="dolartracker.access",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="%s %s -> %s",
            args=("GET", "/health", 200),
            exc_info=None,
        )
        record.method = "GET"
        record.path = "/health"
        record.status_code = 200
        record.duration_ms = 3.45

        json_line = JsonLogFormatter().format(record)
        assert "\n" not in json_line
        parsed = json.loads(json_line)
        assert parsed["level"] == "INFO"
        assert parsed["logger"] == "dolartracker.access"
        assert parsed["request_id"] == "req-trace-99"
        assert parsed["message"] == "GET /health -> 200"
        assert parsed["method"] == "GET"
        assert parsed["path"] == "/health"
        assert parsed["status_code"] == 200
        assert parsed["duration_ms"] == 3.45
        assert "timestamp" in parsed

        text_line = TextLogFormatter().format(record)
        assert "[req=req-trace-99]" in text_line
        assert "GET /health -> 200" in text_line
    finally:
        request_id_var.reset(token)

    # Sin request_id activo: TextLogFormatter omite [req=...]
    no_req_record = logging.LogRecord(
        name="dolartracker.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="startup ok",
        args=(),
        exc_info=None,
    )
    assert "[req=" not in TextLogFormatter().format(no_req_record)
    parsed_no_req = json.loads(JsonLogFormatter().format(no_req_record))
    assert parsed_no_req["request_id"] is None


def test_request_logs_emit_parseable_json_access_entry(monkeypatch, caplog):
    """Durante un request HTTP los logs y el access log comparten el mismo request_id."""
    monkeypatch.setenv("LOG_FORMAT", "json")
    configure_logging()

    app_logger = get_logger("test_ctx")
    route_path = "/__test_req_id_ctx"

    @main.app.get(route_path, include_in_schema=False)
    async def _handler():
        app_logger.info("inside handler")
        return {"request_id": get_request_id()}

    try:
        with caplog.at_level(logging.INFO, logger=c.LOGGER_NAMESPACE):
            res = client.get(route_path, headers={c.REQUEST_ID_HEADER: "corr-id-42"})

        assert res.status_code == 200
        assert res.json() == {"request_id": "corr-id-42"}
        assert res.headers.get(c.REQUEST_ID_HEADER) == "corr-id-42"

        formatter = JsonLogFormatter()
        json_records = [
            json.loads(formatter.format(rec))
            for rec in caplog.records
            if rec.name in ("dolartracker.test_ctx", "dolartracker.access")
        ]
        assert any(
            r["logger"] == "dolartracker.test_ctx" and r["request_id"] == "corr-id-42"
            for r in json_records
        )
        access_records = [
            r
            for r in json_records
            if r["logger"] == "dolartracker.access" and r.get("path") == route_path
        ]
        assert len(access_records) == 1
        assert access_records[0]["request_id"] == "corr-id-42"
        assert access_records[0]["method"] == "GET"
        assert access_records[0]["status_code"] == 200
        assert isinstance(access_records[0]["duration_ms"], float)
    finally:
        main.app.router.routes = [
            r for r in main.app.router.routes if getattr(r, "path", None) != route_path
        ]


def test_alert_event_captures_request_id_without_affecting_dedup_key():
    """AlertEvent captura request_id de contextvars y lo muestra sin alterar dedup_key()."""
    token = request_id_var.set("req-alert-<77>")
    try:
        ev = AlertEvent(
            source="BCV",
            error_type="SourceUnavailableError",
            message="Fallo",
            severity="error",
        )
    finally:
        request_id_var.reset(token)

    assert ev.request_id == "req-alert-<77>"
    assert ev.dedup_key() == "BCV:SourceUnavailableError:error"

    email_html = alert_email_html(
        severity=ev.severity,
        source=ev.source,
        error_type=ev.error_type,
        message=ev.message,
        timestamp="2026-12-28T00:00:00Z",
        request_id=ev.request_id,
    )
    assert "req-alert-&lt;77&gt;" in email_html

    tg_html = TelegramAlertChannel(client=TelegramBotClient(token="123:abc"))._format_message(ev)
    assert "req-alert-&lt;77&gt;" in tg_html
