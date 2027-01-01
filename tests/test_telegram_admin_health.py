"""Tests para Issue #171: botón y comando exclusivos de admin en Telegram."""

from unittest.mock import MagicMock

import pytest

from api.core.telegram import admin as telegram_admin
from api.core.telegram.commands import FALLBACK_MESSAGE, TelegramCommandHandler
from api.services import provider_health_service, settings_service


def _keyboard_callbacks(reply_markup):
    return [
        btn["callback_data"]
        for row in (reply_markup or {}).get("inline_keyboard", [])
        for btn in row
    ]


@pytest.fixture(autouse=True)
def _reset_admin_cache():
    telegram_admin.clear_admin_cache()
    yield
    telegram_admin.clear_admin_cache()


@pytest.mark.asyncio
async def test_admin_sees_health_button_and_can_query_salud(monkeypatch):
    handler = TelegramCommandHandler(dollar_service=MagicMock())

    def _fake_get_setting(topic):
        if topic == "telegram.admins":
            return {"enabled": True, "config": {"chat_ids": ["111", "222"]}}
        return None

    monkeypatch.setattr(settings_service, "get_setting", _fake_get_setting)
    monkeypatch.setattr(
        provider_health_service,
        "get_providers_health_snapshot",
        lambda: {
            "overall_status": "degraded",
            "stale": False,
            "last_updated_at": "2026-12-29T12:00:00+00:00",
            "providers": [
                {
                    "market_key": "binance",
                    "provider": "Binance",
                    "status": "down",
                    "consecutive_failures": 2,
                    "last_error_category": "blocked",
                    "last_http_status": 403,
                },
                {
                    "market_key": "bcv",
                    "provider": "Banco Central de Venezuela",
                    "status": "ok",
                    "consecutive_failures": 0,
                    "last_latency_ms": 210,
                },
            ],
        },
    )

    _, start_reply = await handler.handle_message("/start", chat_id=111)
    assert "admin:health" in _keyboard_callbacks(start_reply.reply_markup)

    _, help_reply = await handler.handle_message("/help", chat_id="222")
    assert "admin:health" in _keyboard_callbacks(help_reply.reply_markup)

    _, home_cb = await handler.handle_callback("menu:home", chat_id=111)
    assert "admin:health" in _keyboard_callbacks(home_cb.reply_markup)

    _, help_cb = await handler.handle_callback("menu:help", chat_id=111)
    assert "admin:health" in _keyboard_callbacks(help_cb.reply_markup)

    cmd, health_reply = await handler.handle_message("/salud", chat_id=111)
    assert cmd == "/salud"
    assert "Binance" in health_reply.text
    assert "blocked" in health_reply.text
    assert "HTTP 403" in health_reply.text
    assert "210ms" in health_reply.text
    assert "admin:health" in _keyboard_callbacks(health_reply.reply_markup)

    cb_action, cb_reply = await handler.handle_callback("admin:health", chat_id=111)
    assert cb_action == "admin:health"
    assert "Salud de proveedores" in cb_reply.text


@pytest.mark.asyncio
async def test_non_admin_cannot_see_or_run_health_command(monkeypatch):
    handler = TelegramCommandHandler(dollar_service=MagicMock())
    monkeypatch.setattr(
        settings_service,
        "get_setting",
        lambda topic: (
            {"enabled": True, "config": {"chat_ids": ["111"]}}
            if topic == "telegram.admins"
            else None
        ),
    )

    _, start_reply = await handler.handle_message("/start", chat_id=999)
    assert "admin:health" not in _keyboard_callbacks(start_reply.reply_markup)

    _, salud_reply = await handler.handle_message("/salud", chat_id=999)
    assert salud_reply.text == FALLBACK_MESSAGE
    assert "admin:health" not in _keyboard_callbacks(salud_reply.reply_markup)

    action, cb_reply = await handler.handle_callback("admin:health", chat_id=999)
    assert action == "callback:unknown"
    assert cb_reply.text == FALLBACK_MESSAGE


@pytest.mark.asyncio
async def test_fallback_to_alerts_telegram_chat_id(monkeypatch):
    def _fake_get_setting(topic):
        if topic == "telegram.admins":
            return None
        if topic == "alerts.telegram":
            return {"enabled": False, "config": {"chat_id": "555"}}
        return None

    monkeypatch.setattr(settings_service, "get_setting", _fake_get_setting)

    assert await telegram_admin.is_admin_chat_id(555) is True
    assert await telegram_admin.is_admin_chat_id(777) is False


@pytest.mark.asyncio
async def test_admin_lookup_is_cached_for_15_minutes(monkeypatch):
    calls = 0

    def _fake_get_setting(topic):
        nonlocal calls
        calls += 1
        if topic == "telegram.admins":
            return {"enabled": True, "config": {"chat_ids": ["111"]}}
        return None

    monkeypatch.setattr(settings_service, "get_setting", _fake_get_setting)

    assert await telegram_admin.is_admin_chat_id(111) is True
    assert await telegram_admin.is_admin_chat_id(222) is False
    assert await telegram_admin.is_admin_chat_id(111) is True
    assert calls == 1


@pytest.mark.asyncio
async def test_db_error_is_fail_closed(monkeypatch):
    def _boom(_topic):
        raise RuntimeError("DB down")

    monkeypatch.setattr(settings_service, "get_setting", _boom)

    assert await telegram_admin.is_admin_chat_id(111) is False
