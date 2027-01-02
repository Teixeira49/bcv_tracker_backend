"""Issue #78: formato HTML, teclados inline, callbacks y paginación del bot."""

import json
import logging
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.controller.telegram_controller as tg_ctrl
from api.core import dependencies
from api.core.telegram import (
    TelegramBotClient,
    TelegramCommandHandler,
    build_main_menu_keyboard,
    build_markets_keyboard,
)
from api.core.telegram.commands import (
    build_market_detail_keyboard,
    build_pagination_keyboard,
)
import api.main as main
from api.models.bd_currency import Base, Currency
from api.db import session as db_session
from api.db import seed as db_seed
from api.services import dollar_services
from api.utils.constants.constants import Constants as c

client = TestClient(main.app)
WEBHOOK_URL = "/telegram/webhook"


@pytest.fixture
def isolated_interactive_db(monkeypatch):
    """BD SQLite en memoria compartida entre hilos para tests interactivos."""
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


def _seed_five_platforms(SessionFactory):
    with SessionFactory() as session:
        catalog = db_seed.ensure_reference_catalog(session)
        session.add_all(
            [
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USD"],
                    platform_id=catalog.platform_ids[c.BCV_NAME],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_OFFICIAL,
                    value=60.50,
                    change=1.25,
                ),
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USD"],
                    platform_id=catalog.platform_ids[c.YADIO_NAME],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_PARALLEL,
                    value=62.00,
                    change=-0.50,
                ),
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USDT"],
                    platform_id=catalog.platform_ids[c.BINANCE_NAME],
                    variant=c.VARIANT_BUY,
                    market_type=c.MARKET_TYPE_PARALLEL,
                    value=62.30,
                    change=0.40,
                ),
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USDT"],
                    platform_id=catalog.platform_ids[c.BYBIT_NAME],
                    variant=c.VARIANT_AVERAGE,
                    market_type=c.MARKET_TYPE_PARALLEL,
                    value=62.45,
                    change=0.0,
                ),
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USD"],
                    platform_id=catalog.platform_ids[c.EXCHANGE_MONITOR_NAME],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_PARALLEL,
                    value=63.10,
                    change=0.15,
                ),
            ]
        )
        session.commit()


@pytest.mark.asyncio
async def test_telegram_bot_client_callback_and_edit_message(caplog):
    """answer_callback_query y edit_message_text envían payloads válidos sin filtrar token."""
    secret_token = "888888:CALLBACK_SECRET_TOKEN"
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(
            {
                "url": str(request.url),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        return httpx.Response(200, json={"ok": True, "result": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_http:
        bot = TelegramBotClient(token=secret_token, client=mock_http)
        edited = await bot.edit_message_text(
            chat_id=12345,
            message_id=99,
            text="<b>Actualizado</b>",
            parse_mode="HTML",
            reply_markup=build_main_menu_keyboard(),
        )
        answered = await bot.answer_callback_query(
            callback_query_id="cbq_42",
            text="Tasas actualizadas",
            show_alert=True,
        )

    assert edited is True
    assert answered is True
    assert calls[0]["url"].endswith("/editMessageText")
    assert calls[0]["body"]["chat_id"] == 12345
    assert calls[0]["body"]["message_id"] == 99
    assert calls[0]["body"]["parse_mode"] == "HTML"
    assert "inline_keyboard" in calls[0]["body"]["reply_markup"]

    assert calls[1]["url"].endswith("/answerCallbackQuery")
    assert calls[1]["body"] == {
        "callback_query_id": "cbq_42",
        "text": "Tasas actualizadas",
        "show_alert": True,
    }

    caplog.set_level(logging.WARNING, logger="dolartracker.telegram")

    def err_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed {request.url}", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(err_handler)) as err_http:
        bot_err = TelegramBotClient(token=secret_token, client=err_http)
        assert await bot_err.edit_message_text(12345, 99, "hola") is False
        assert await bot_err.answer_callback_query("cbq_42", text="ok") is False

    assert secret_token not in caplog.text


def test_all_inline_keyboard_callback_data_within_telegram_64_byte_limit():
    """Todos los botones inline respetan el límite máximo de 64 bytes de Telegram."""
    keyboards = [
        build_main_menu_keyboard(),
        build_markets_keyboard(),
        build_pagination_keyboard("rates:all", page=2, total_pages=3),
        build_pagination_keyboard("rates:usd", page=1, total_pages=1),
        build_market_detail_keyboard("exchangemonitor"),
    ]

    for kb in keyboards:
        assert kb["inline_keyboard"]
        for row in kb["inline_keyboard"]:
            assert row
            for btn in row:
                data = btn["callback_data"]
                assert data
                assert len(data.encode("utf-8")) <= 64


@pytest.mark.asyncio
async def test_tasas_pagination_splits_platforms_and_clamps_page_bounds(
    isolated_interactive_db,
):
    """5 plataformas se dividen en 2 páginas y los límites fuera de rango se ajustan."""
    _seed_five_platforms(isolated_interactive_db)
    handler = TelegramCommandHandler()

    _, page1 = await handler.handle_callback("rates:all:1")
    assert "Página 1/2" in page1.text
    assert c.BCV_NAME in page1.text
    assert c.BYBIT_NAME not in page1.text
    p1_buttons = [
        btn["text"]
        for row in page1.reply_markup["inline_keyboard"]
        for btn in row
    ]
    assert "Siguiente ▶️" in p1_buttons
    assert "◀️ Anterior" not in p1_buttons

    _, page2 = await handler.handle_callback("rates:all:2")
    assert "Página 2/2" in page2.text
    assert c.BYBIT_NAME in page2.text
    assert c.BCV_NAME not in page2.text
    p2_buttons = [
        btn["text"]
        for row in page2.reply_markup["inline_keyboard"]
        for btn in row
    ]
    assert "◀️ Anterior" in p2_buttons
    assert "Siguiente ▶️" not in p2_buttons

    _, high = await handler.handle_callback("rates:all:99")
    assert "Página 2/2" in high.text

    _, zero = await handler.handle_callback("rates:all:0")
    assert "Página 1/2" in zero.text

    _, invalid = await handler.handle_callback("rates:all:abc")
    assert "Página 1/2" in invalid.text


@pytest.mark.parametrize(
    ("cb_data", "expected_action", "expected_fragment"),
    [
        ("menu:markets", "menu:markets", "Selecciona un mercado"),
        ("mkt:bcv", "mkt:bcv", c.BCV_NAME),
        ("rates:all:1", "rates:all", "Resumen de tasas"),
        ("rates:usd:1", "rates:usd", "Dólar por fuente"),
    ],
)
def test_webhook_handles_callback_query_menus_markets_and_pagination(
    isolated_interactive_db,
    monkeypatch,
    cb_data: str,
    expected_action: str,
    expected_fragment: str,
):
    """El webhook edita el mensaje existente y responde callback_query ante botones."""
    _seed_five_platforms(isolated_interactive_db)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    edit_mock = AsyncMock(return_value=True)
    answer_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(dependencies.telegram_client, "edit_message_text", edit_mock)
    monkeypatch.setattr(dependencies.telegram_client, "answer_callback_query", answer_mock)

    res = client.post(
        WEBHOOK_URL,
        json={
            "update_id": 200,
            "callback_query": {
                "id": "cbq_100",
                "data": cb_data,
                "message": {"message_id": 55, "chat": {"id": 987654}},
            },
        },
        headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret"},
    )

    assert res.status_code == 200
    assert res.json()["data"] == {"handled": True, "command": expected_action}
    edit_mock.assert_awaited_once()
    edited_text = edit_mock.await_args.args[2]
    assert expected_fragment in edited_text
    assert edit_mock.await_args.kwargs["parse_mode"] == "HTML"
    assert "inline_keyboard" in edit_mock.await_args.kwargs["reply_markup"]
    answer_mock.assert_awaited_once()


@pytest.mark.parametrize(
    "bad_callback",
    [
        "mkt:<script>alert(1)</script>",
        "unknown:action",
    ],
)
def test_webhook_handles_unknown_or_malicious_callback_data_safely(
    monkeypatch, bad_callback: str
):
    """Callbacks desconocidos o maliciosos no reflejan input ni rompen el webhook."""
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    edit_mock = AsyncMock(return_value=True)
    answer_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(dependencies.telegram_client, "edit_message_text", edit_mock)
    monkeypatch.setattr(dependencies.telegram_client, "answer_callback_query", answer_mock)

    res = client.post(
        WEBHOOK_URL,
        json={
            "update_id": 201,
            "callback_query": {
                "id": "cbq_bad",
                "data": bad_callback,
                "message": {"message_id": 56, "chat": {"id": 987654}},
            },
        },
        headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret"},
    )

    assert res.status_code == 200
    assert res.json()["data"] == {"handled": True, "command": "callback:unknown"}
    edited_text = edit_mock.await_args.args[2]
    assert "<script>" not in edited_text
    assert "DolarTracker" in edited_text
    answer_mock.assert_awaited_once_with("cbq_bad", text="Opción no disponible")
