from api.db import session as db_session
"""Issue #114: canal de alertas de error en vivo por Telegram (TelegramAlertChannel)."""

import json
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.core.alerts import (
    AlertDispatcher,
    AlertEvent,
    ResendEmailAlertChannel,
    TelegramAlertChannel,
)
from api.core.telegram import TelegramBotClient
from api.models.bd_currency import Base
from api.services import settings_service


@pytest.fixture
def isolated_telegram_alerts_db(monkeypatch):
    """BD SQLite en memoria compartida entre hilos para tests de alertas Telegram."""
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
        "message": "Portal caído <script>alert(1)</script> & <b>test</b>",
        "severity": "error",
        "endpoint": "GET /api/v1/venezuela/bcv",
        "timestamp": "2026-12-27T01:05:00-04:00",
        "details": {"status": 502, "hint": "<tag>"},
    }
    data.update(overrides)
    return AlertEvent(**data)


@pytest.mark.asyncio
async def test_telegram_channel_skips_when_missing_or_disabled(isolated_telegram_alerts_db):
    """No envía si alerts.telegram no existe o tiene enabled=False."""
    fake_tg = TelegramBotClient(token="123:abc")
    fake_tg.send_message = AsyncMock(return_value=True)
    channel = TelegramAlertChannel(client=fake_tg)
    dispatcher = AlertDispatcher(channels=[channel])

    assert await dispatcher.notify(_make_event()) == {"alerts.telegram": False}
    fake_tg.send_message.assert_not_awaited()

    settings_service.upsert_setting(
        "alerts.telegram",
        {"chat_id": "999888777", "min_severity": "error", "cooldown_seconds": 300},
        enabled=False,
    )
    assert await dispatcher.notify(_make_event()) == {"alerts.telegram": False}
    fake_tg.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_telegram_channel_filters_by_min_severity(isolated_telegram_alerts_db):
    """Respeta min_severity configurado en app_settings."""
    settings_service.upsert_setting(
        "alerts.telegram",
        {"chat_id": "999888777", "min_severity": "critical", "cooldown_seconds": 0},
        enabled=True,
    )
    fake_tg = TelegramBotClient(token="123:abc")
    fake_tg.send_message = AsyncMock(return_value=True)
    dispatcher = AlertDispatcher(channels=[TelegramAlertChannel(client=fake_tg)])

    assert await dispatcher.notify(_make_event(severity="error")) == {
        "alerts.telegram": False
    }
    assert fake_tg.send_message.await_count == 0

    assert await dispatcher.notify(_make_event(severity="critical")) == {
        "alerts.telegram": True
    }
    assert fake_tg.send_message.await_count == 1


@pytest.mark.asyncio
async def test_telegram_channel_sends_escaped_html_via_bot_api(
    isolated_telegram_alerts_db,
):
    """Envía mensaje HTML escapado al chat_id configurado usando TelegramBotClient."""
    settings_service.upsert_setting(
        "alerts.telegram",
        {"chat_id": "-100123456", "min_severity": "error", "cooldown_seconds": 300},
        enabled=True,
    )
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 77}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        bot_client = TelegramBotClient(token="123:tg_secret", client=mock_http)
        channel = TelegramAlertChannel(client=bot_client)
        dispatcher = AlertDispatcher(channels=[channel])
        result = await dispatcher.notify(_make_event())

    assert result == {"alerts.telegram": True}
    assert captured["url"] == "https://api.telegram.org/bot123:tg_secret/sendMessage"
    body = captured["body"]
    assert body["chat_id"] == "-100123456"
    assert body["parse_mode"] == "HTML"
    text = body["text"]
    assert "BCV" in text
    assert "SourceUnavailableError" in text
    assert "GET /api/v1/venezuela/bcv" in text
    assert "<script>" not in text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in text
    assert "&lt;b&gt;test&lt;/b&gt;" in text
    assert "&lt;tag&gt;" in text


@pytest.mark.asyncio
async def test_telegram_channel_fails_safely_on_missing_chat_id_or_client_error():
    """Falta chat_id o excepción en send_message devuelve False sin propagar."""
    fake_tg = TelegramBotClient(token="123:abc")
    fake_tg.send_message = AsyncMock(side_effect=RuntimeError("network boom"))
    channel = TelegramAlertChannel(client=fake_tg)

    assert await channel.send(_make_event(), {}) is False
    fake_tg.send_message.assert_not_awaited()

    assert await channel.send(_make_event(), {"chat_id": "12345"}) is False


@pytest.mark.asyncio
async def test_dispatcher_independent_cooldowns_for_email_and_telegram(
    isolated_telegram_alerts_db, monkeypatch
):
    """Email y Telegram aplican sus propias ventanas de cooldown de forma independiente."""
    monkeypatch.setenv("RESEND_API_KEY", "re_test")
    settings_service.upsert_setting(
        "alerts.email",
        {"email": "ops@example.com", "min_severity": "error", "cooldown_seconds": 300},
        enabled=True,
    )
    settings_service.upsert_setting(
        "alerts.telegram",
        {"chat_id": "555", "min_severity": "error", "cooldown_seconds": 60},
        enabled=True,
    )

    now = [1000.0]
    email_ch = ResendEmailAlertChannel()
    email_ch.send = AsyncMock(return_value=True)
    tg_ch = TelegramAlertChannel()
    tg_ch.send = AsyncMock(return_value=True)

    dispatcher = AlertDispatcher(channels=[email_ch, tg_ch], clock=lambda: now[0])

    first = await dispatcher.notify(_make_event())
    assert first == {"alerts.email": True, "alerts.telegram": True}

    # A los 70s: Telegram (60s) vuelve a enviar, Email (300s) sigue en cooldown
    now[0] = 1070.0
    second = await dispatcher.notify(_make_event())
    assert second == {"alerts.email": False, "alerts.telegram": True}


def test_telegram_channel_truncates_oversized_messages_safely():
    """Mensajes muy largos (>5000 chars) se truncan <= 4096 sin romper etiquetas HTML."""
    channel = TelegramAlertChannel(client=TelegramBotClient(token="123:abc"))
    long_msg = "X" * 5500
    long_details = {"blob": "Y" * 4000}

    formatted = channel._format_message(
        _make_event(message=long_msg, details=long_details)
    )

    assert len(formatted) <= 4096
    assert "<b>DolarTracker" in formatted
    assert formatted.count("<pre>") == formatted.count("</pre>")
