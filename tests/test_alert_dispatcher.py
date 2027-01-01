from api.db import session as db_session
from api.core import dependencies
"""Issue #113: sistema de alertas por correo (Resend HTTP API) y cooldown anti-spam."""

import json
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.controller import venezuela as ctrl
from api.core.alerts import (
    AlertDispatcher,
    AlertEvent,
    ResendEmailAlertChannel,
)
from api.core.errors.exceptions import SourceUnavailableError
import api.main as main
from api.models.bd_currency import Base
from api.services import settings_service
from api.utils.constants.constants import Constants as c

client = TestClient(main.app, raise_server_exceptions=False)


@pytest.fixture
def isolated_alerts_db(monkeypatch):
    """BD SQLite en memoria compartida entre hilos para tests de AlertDispatcher."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", TestingSessionLocal)
    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _make_event(**overrides) -> AlertEvent:
    data = {
        "source": "BCV",
        "error_type": "SourceUnavailableError",
        "message": "Portal caído <script>alert(1)</script>",
        "severity": "error",
        "endpoint": "GET /api/v1/venezuela/bcv",
        "timestamp": "2026-12-26T23:55:00-04:00",
    }
    data.update(overrides)
    return AlertEvent(**data)


@pytest.mark.asyncio
async def test_dispatcher_skips_when_topic_missing_or_disabled(isolated_alerts_db):
    """No envía si alerts.email no existe o tiene enabled=False."""
    fake_channel = ResendEmailAlertChannel()
    fake_channel.send = AsyncMock(return_value=True)
    dispatcher = AlertDispatcher(channels=[fake_channel])

    res_missing = await dispatcher.notify(_make_event())
    assert res_missing == {"alerts.email": False}
    fake_channel.send.assert_not_awaited()

    settings_service.upsert_setting(
        "alerts.email",
        {"email": "ops@example.com", "min_severity": "error", "cooldown_seconds": 300},
        enabled=False,
    )
    res_disabled = await dispatcher.notify(_make_event())
    assert res_disabled == {"alerts.email": False}
    fake_channel.send.assert_not_awaited()


@pytest.mark.asyncio
async def test_dispatcher_filters_by_min_severity(isolated_alerts_db):
    """min_severity='critical' bloquea warning/error y permite critical."""
    settings_service.upsert_setting(
        "alerts.email",
        {"email": "ops@example.com", "min_severity": "critical", "cooldown_seconds": 0},
        enabled=True,
    )
    fake_channel = ResendEmailAlertChannel()
    fake_channel.send = AsyncMock(return_value=True)
    dispatcher = AlertDispatcher(channels=[fake_channel])

    assert await dispatcher.notify(_make_event(severity="warning")) == {"alerts.email": False}
    assert await dispatcher.notify(_make_event(severity="error")) == {"alerts.email": False}
    assert fake_channel.send.await_count == 0

    assert await dispatcher.notify(_make_event(severity="critical")) == {"alerts.email": True}
    assert fake_channel.send.await_count == 1


@pytest.mark.asyncio
async def test_resend_channel_sends_valid_payload_and_escapes_html(
    isolated_alerts_db, monkeypatch
):
    """Envía POST a Resend con Bearer, destinatario, remitente y HTML escapado."""
    monkeypatch.setenv("RESEND_API_KEY", "re_test_123")
    monkeypatch.setenv("ALERT_EMAIL_FROM", "Alerts <alerts@example.com>")
    settings_service.upsert_setting(
        "alerts.email",
        {"email": "dev@example.com", "min_severity": "error", "cooldown_seconds": 300},
        enabled=True,
    )

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["method"] = request.method
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"id": "email_123"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        channel = ResendEmailAlertChannel(client=mock_client)
        dispatcher = AlertDispatcher(channels=[channel])
        result = await dispatcher.notify(_make_event(details={"raw": "<b>x</b>"}))

    assert result == {"alerts.email": True}
    assert captured["method"] == "POST"
    assert captured["url"] == "https://api.resend.com/emails"
    assert captured["auth"] == "Bearer re_test_123"
    assert captured["body"]["from"] == "Alerts <alerts@example.com>"
    assert captured["body"]["to"] == ["dev@example.com"]
    assert "[DolarTracker][ERROR] BCV - SourceUnavailableError" == captured["body"]["subject"]
    assert "<script>" not in captured["body"]["html"]
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in captured["body"]["html"]
    assert "&lt;b&gt;x&lt;/b&gt;" in captured["body"]["html"]


@pytest.mark.asyncio
async def test_resend_channel_prefers_db_from_email_and_falls_back_to_default(
    isolated_alerts_db, monkeypatch
):
    """from_email en BD tiene prioridad sobre env; si faltan ambos usa DEFAULT_FROM."""
    monkeypatch.setenv("RESEND_API_KEY", "re_test_123")
    monkeypatch.setenv("ALERT_EMAIL_FROM", "Env Alerts <env@example.com>")

    sent_from = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent_from.append(json.loads(request.content.decode("utf-8"))["from"])
        return httpx.Response(200, json={"id": "email_123"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
        channel = ResendEmailAlertChannel(client=mock_client)
        dispatcher = AlertDispatcher(channels=[channel])

        settings_service.upsert_setting(
            "alerts.email",
            {
                "email": "dev@example.com",
                "from_email": "BD Alerts <bd@example.com>",
                "cooldown_seconds": 0,
            },
            enabled=True,
        )
        assert await dispatcher.notify(_make_event()) == {"alerts.email": True}

        monkeypatch.delenv("ALERT_EMAIL_FROM", raising=False)
        settings_service.upsert_setting(
            "alerts.email",
            {"email": "dev@example.com", "cooldown_seconds": 0},
            enabled=True,
        )
        assert await dispatcher.notify(_make_event()) == {"alerts.email": True}

    assert sent_from == [
        "BD Alerts <bd@example.com>",
        ResendEmailAlertChannel.DEFAULT_FROM,
    ]


@pytest.mark.asyncio
async def test_dispatcher_enforces_cooldown_and_resets_after_window(isolated_alerts_db):
    """Suprime eventos repetidos dentro del cooldown y reenvía al expirar o cambiar clave."""
    settings_service.upsert_setting(
        "alerts.email",
        {"email": "ops@example.com", "min_severity": "error", "cooldown_seconds": 300},
        enabled=True,
    )
    now = [1000.0]
    fake_channel = ResendEmailAlertChannel()
    fake_channel.send = AsyncMock(return_value=True)
    dispatcher = AlertDispatcher(channels=[fake_channel], clock=lambda: now[0])

    # Primer envío pasa
    assert await dispatcher.notify(_make_event()) == {"alerts.email": True}
    # Mismo source/error/severity dentro de 300s se suprime
    now[0] = 1100.0
    assert await dispatcher.notify(_make_event()) == {"alerts.email": False}
    # Fuente distinta sí pasa dentro de la misma ventana
    assert await dispatcher.notify(_make_event(source="Yadio.io")) == {"alerts.email": True}
    # Superados los 300s vuelve a enviar BCV
    now[0] = 1301.0
    assert await dispatcher.notify(_make_event()) == {"alerts.email": True}
    assert fake_channel.send.await_count == 3


@pytest.mark.asyncio
async def test_resend_channel_fails_safely_on_missing_key_http_error_or_network(
    monkeypatch,
):
    """Nunca propaga excepciones si falta RESEND_API_KEY o Resend falla."""
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    channel = ResendEmailAlertChannel()
    assert await channel.send(_make_event(), {"email": "ops@example.com"}) is False

    monkeypatch.setenv("RESEND_API_KEY", "re_test_123")

    def failing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "internal"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(failing_handler)) as c_500:
        assert (
            await ResendEmailAlertChannel(client=c_500).send(
                _make_event(), {"email": "ops@example.com"}
            )
            is False
        )

    def network_error_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(network_error_handler)) as c_err:
        assert (
            await ResendEmailAlertChannel(client=c_err).send(
                _make_event(), {"email": "ops@example.com"}
            )
            is False
        )


def test_external_source_error_dispatches_alert_without_breaking_502_response(monkeypatch):
    """Un fallo en dispatch_alert o en fuente externa mantiene el envelope 502 intacto."""
    called = []

    async def fake_dispatch(event: AlertEvent):
        called.append(event)
        return {"alerts.email": True}

    monkeypatch.setattr(main, "dispatch_alert", fake_dispatch)
    monkeypatch.setattr(
        dependencies.dollar_service,
        "getCurrenciesByBCV",
        AsyncMock(side_effect=SourceUnavailableError(c.BCV_NAME, "503")),
    )

    res = client.get(f"{c.API_V1_STR}/venezuela/bcv")
    body = res.json()

    assert res.status_code == 502
    assert body["status"] == c.STATUS_ERROR_MSG
    assert len(called) == 1
    assert called[0].source == c.BCV_NAME
    assert called[0].error_type == "SourceUnavailableError"
    assert called[0].severity == "error"
    assert called[0].endpoint == f"GET {c.API_V1_STR}/venezuela/bcv"


def test_partial_update_207_dispatches_warning_alert(monkeypatch):
    """update-currencies con failed_markets dispara alerta de severidad warning."""
    called = []

    async def fake_dispatch(event: AlertEvent):
        called.append(event)
        return {"alerts.email": True}

    monkeypatch.setattr("api.controller.venezuela.sync.dispatch_alert", fake_dispatch)
    monkeypatch.setattr(
        dependencies.dollar_service,
        "update_from_selection",
        AsyncMock(
            return_value={
                "message": "Actualizado parcialmente",
                "updated_count": 2,
                "succeeded_markets": ["yadio"],
                "failed_markets": [{"market": "binance", "error": "502 Bad Gateway"}],
            }
        ),
    )

    res = client.put(
        f"{c.API_V1_STR}/venezuela/update-currencies",
        json={"markets": {"yadio": "todas", "binance": "ambas"}},
    )

    assert res.status_code == 207
    assert len(called) == 1
    assert called[0].severity == "warning"
    assert called[0].error_type == "PartialUpdateFailure"
    assert called[0].source == "binance"
    assert called[0].details == {
        "failed_markets": [{"market": "binance", "error": "502 Bad Gateway"}]
    }
