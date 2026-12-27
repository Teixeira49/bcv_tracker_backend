"""Issue #76: infraestructura base del bot de Telegram (webhook + token + secret)."""

import json
import logging
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import httpx
import pytest

import api.controller.telegram_controller as tg_ctrl
from api.core.telegram import TelegramBotClient, build_main_menu_keyboard
import api.main as main
from api.utils.constants.constants import Constants as c
from scripts import register_telegram_webhook as register_script

client = TestClient(main.app)
WEBHOOK_URL = "/telegram/webhook"


@pytest.mark.parametrize(
    ("env_secret", "header_secret"),
    [
        (None, None),
        (None, "any-secret"),
        ("expected-secret", None),
        ("expected-secret", "wrong-secret"),
    ],
)
def test_telegram_webhook_rejects_invalid_or_missing_secret(
    monkeypatch,
    env_secret: str | None,
    header_secret: str | None,
):
    """El webhook falla cerrado (401 ErrorResponse) si el secret falta o no coincide."""
    if env_secret is None:
        monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    else:
        monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", env_secret)

    headers = (
        {"X-Telegram-Bot-Api-Secret-Token": header_secret}
        if header_secret is not None
        else {}
    )
    res = client.post(WEBHOOK_URL, json={"update_id": 1}, headers=headers)
    body = res.json()

    assert res.status_code == 401
    assert set(body.keys()) == {"status", "message"}
    assert body["status"] == c.STATUS_ERROR_MSG


@pytest.mark.parametrize("text", ["/start", "/start@DolarTrackerBot", "/start ref_123"])
def test_telegram_webhook_handles_start_command(monkeypatch, text: str):
    """Con secret válido, /start envía bienvenida al chat_id y responde 200."""
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret-123")
    send_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(tg_ctrl.telegram_client, "send_message", send_mock)

    res = client.post(
        WEBHOOK_URL,
        json={
            "update_id": 42,
            "message": {"chat": {"id": 987654321}, "text": text},
        },
        headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret-123"},
    )

    assert res.status_code == 200
    assert res.json()["data"] == {"handled": True, "command": "/start"}
    send_mock.assert_awaited_once_with(
        987654321,
        tg_ctrl.WELCOME_MESSAGE,
        parse_mode="HTML",
        reply_markup=build_main_menu_keyboard(),
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"update_id": 10},
        {"update_id": 11, "message": {"chat": {"id": 123}}},
        {"update_id": 12, "message": {"chat": {"id": 123}, "text": "   "}},
    ],
)
def test_telegram_webhook_ignores_non_start_updates_gracefully(monkeypatch, payload: dict):
    """Updates sin mensaje o con texto vacío responden 200 (handled=False) sin enviar mensaje."""
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret-123")
    send_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(tg_ctrl.telegram_client, "send_message", send_mock)

    res = client.post(
        WEBHOOK_URL,
        json=payload,
        headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret-123"},
    )

    assert res.status_code == 200
    assert res.json()["data"]["handled"] is False
    send_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_telegram_bot_client_send_message_and_safe_logging(caplog):
    """TelegramBotClient envía POST correcto y nunca expone el token en logs."""
    secret_token = "999999:SUPER_SECRET_BOT_TOKEN"
    captured = {}

    def ok_handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["method"] = request.method
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as mock_client:
        bot = TelegramBotClient(token=secret_token, client=mock_client)
        assert await bot.send_message(12345, "Hola") is True

    assert captured["method"] == "POST"
    assert captured["url"] == f"https://api.telegram.org/bot{secret_token}/sendMessage"
    assert captured["body"] == {"chat_id": 12345, "text": "Hola"}

    caplog.set_level(logging.WARNING, logger="dolartracker.telegram")

    def error_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed connecting to {request.url}", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(error_handler)) as err_client:
        bot_err = TelegramBotClient(token=secret_token, client=err_client)
        assert await bot_err.send_message(12345, "Hola") is False

    def http_500_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, text="internal error")

    async with httpx.AsyncClient(transport=httpx.MockTransport(http_500_handler)) as c500:
        bot_500 = TelegramBotClient(token=secret_token, client=c500)
        assert await bot_500.send_message(12345, "Hola") is False

    assert secret_token not in caplog.text


def test_register_telegram_webhook_dry_run_without_token(monkeypatch, capsys):
    """--dry-run termina con código 0 sin requerir TELEGRAM_BOT_TOKEN."""
    monkeypatch.setattr(register_script, "load_dotenv", lambda **kw: False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_WEBHOOK_SECRET", raising=False)
    monkeypatch.delenv("BACKEND_BASE_URL", raising=False)

    exit_code = register_script.main(["--dry-run"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "[DRY-RUN]" in out
    assert "https://example.com/telegram/webhook" in out
    assert "setMyCommands" in out
