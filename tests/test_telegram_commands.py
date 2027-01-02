"""Issue #77: comandos del bot de Telegram para consultar tasas, /help y setMyCommands."""

from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.controller.telegram_controller as tg_ctrl
from api.core import dependencies
from api.core.telegram import BOT_COMMANDS, TelegramCommandHandler
import api.main as main
from api.models.bd_currency import Base, Currency
from api.db import session as db_session
from api.db import seed as db_seed
from api.services import dollar_services
from api.utils.constants.constants import Constants as c
from scripts import register_telegram_webhook as register_script

client = TestClient(main.app)
WEBHOOK_URL = "/telegram/webhook"


@pytest.fixture
def isolated_rates_db(monkeypatch):
    """BD SQLite en memoria compartida entre hilos para consultar saved-currencies."""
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


def _seed_sample_rates(SessionFactory):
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
                    currency_id=catalog.currency_ids["EUR"],
                    platform_id=catalog.platform_ids[c.BCV_NAME],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_OFFICIAL,
                    value=65.10,
                    change=-0.30,
                ),
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USDT"],
                    platform_id=catalog.platform_ids[c.BINANCE_NAME],
                    variant=c.VARIANT_BUY,
                    market_type=c.MARKET_TYPE_PARALLEL,
                    value=62.10,
                    change=0.50,
                ),
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USDC"],
                    platform_id=catalog.platform_ids[c.BINANCE_NAME],
                    variant=c.VARIANT_SELL,
                    market_type=c.MARKET_TYPE_PARALLEL,
                    value=61.90,
                    change=0.0,
                ),
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USD"],
                    platform_id=catalog.platform_ids[c.EXCHANGE_MONITOR_NAME],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_PARALLEL,
                    value=63.00,
                    change=0.10,
                ),
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USD"],
                    platform_id=catalog.platform_ids[c.EXCHANGE_MONITOR_NAME],
                    variant=c.VARIANT_AVERAGE,
                    market_type=c.MARKET_TYPE_PARALLEL,
                    value=62.80,
                    change=0.05,
                ),
            ]
        )
        session.commit()


def _seed_dolarapi_rates(SessionFactory):
    with SessionFactory() as session:
        catalog = db_seed.ensure_reference_catalog(session)
        session.add_all(
            [
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USD"],
                    platform_id=catalog.platform_ids[c.DOLARAPI_NAME],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_OFFICIAL,
                    value=60.50,
                    change=0.0,
                ),
                Currency(
                    country_code="VE",
                    currency_id=catalog.currency_ids["USD"],
                    platform_id=catalog.platform_ids[c.DOLARAPI_NAME],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_PARALLEL,
                    value=63.20,
                    change=0.0,
                ),
            ]
        )
        session.commit()


@pytest.mark.asyncio
async def test_start_and_help_commands_list_available_commands():
    """/start y /help presentan la guía de comandos /tasas, /dolar, /mercado y /help."""
    handler = TelegramCommandHandler()

    cmd_start, start_text = await handler.handle_text("/start")
    cmd_help, help_text = await handler.handle_text("/help@DolarTrackerBot")

    assert cmd_start == "/start"
    assert cmd_help == "/help"
    for body in (start_text, help_text):
        assert "/tasas" in body
        assert "/dolar" in body
        assert "/mercado" in body
        assert "/help" in body


@pytest.mark.asyncio
async def test_tasas_command_reads_from_db_and_formats_grouped_rates(isolated_rates_db):
    """/tasas consulta BD por defecto y agrupa las tasas por plataforma."""
    _seed_sample_rates(isolated_rates_db)
    handler = TelegramCommandHandler()

    command, reply = await handler.handle_text("/tasas")

    assert command == "/tasas"
    assert "Banco Central de Venezuela" in reply
    assert "Binance" in reply
    assert "Exchange Monitor" in reply
    assert "USD" in reply
    assert "EUR" in reply
    assert "USDT (Compra)" in reply
    assert "USDC (Venta)" in reply
    assert "<code>Bs. 60.50</code>" in reply
    assert "+1.25%" in reply


@pytest.mark.asyncio
async def test_dolar_command_returns_usd_and_usdt_excluding_usdc(isolated_rates_db):
    """/dolar incluye USD y USDT de plataformas cripto, omitiendo EUR y USDC."""
    _seed_sample_rates(isolated_rates_db)
    handler = TelegramCommandHandler()

    command, reply = await handler.handle_text("/dolar")

    assert command == "/dolar"
    assert "USD" in reply
    assert "USDT (Compra)" in reply
    assert "EUR" not in reply
    assert "USDC" not in reply


@pytest.mark.asyncio
async def test_mercado_command_handles_valid_aliases_and_invalid_inputs(isolated_rates_db):
    """/mercado acepta alias válidos (incluyendo exchangemonitor) y valida argumentos."""
    _seed_sample_rates(isolated_rates_db)
    handler = TelegramCommandHandler()

    cmd_bcv, reply_bcv = await handler.handle_text("/mercado bcv")
    assert cmd_bcv == "/mercado"
    assert "Banco Central de Venezuela" in reply_bcv
    assert "Binance" not in reply_bcv

    cmd_em, reply_em = await handler.handle_text("/mercado exchangemonitor")
    assert cmd_em == "/mercado"
    assert "Exchange Monitor" in reply_em
    assert "USD (Paralelo)" in reply_em
    assert "USD (Promedio)" in reply_em
    assert "Bs. 63.00" in reply_em

    _seed_dolarapi_rates(isolated_rates_db)
    cmd_da, reply_da = await handler.handle_text("/mercado dolarapi")
    assert cmd_da == "/mercado"
    assert "DolarAPI" in reply_da
    assert "USD (Oficial)" in reply_da
    assert "USD (Paralelo)" in reply_da

    cmd_missing, reply_missing = await handler.handle_text("/mercado")
    assert cmd_missing == "/mercado"
    assert "Debes indicar un mercado válido" in reply_missing
    assert "bcv" in reply_missing

    cmd_unknown, reply_unknown = await handler.handle_text("/mercado desconocido")
    assert cmd_unknown == "/mercado"
    assert "Debes indicar un mercado válido" in reply_unknown


@pytest.mark.asyncio
async def test_tasas_command_handles_empty_db_gracefully(isolated_rates_db):
    """BD vacía responde un mensaje amigable sin lanzar excepciones."""
    handler = TelegramCommandHandler()

    command, reply = await handler.handle_text("/tasas")

    assert command == "/tasas"
    assert "No hay tasas almacenadas" in reply


def test_webhook_handles_service_error_with_friendly_200_response(monkeypatch):
    """Si falla la lectura en DollarService, el bot responde mensaje amigable y HTTP 200."""
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    send_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(dependencies.telegram_client, "send_message", send_mock)
    monkeypatch.setattr(
        dependencies.command_handler._dollar_service,
        "read_from_selection",
        AsyncMock(side_effect=RuntimeError("db down")),
    )

    res = client.post(
        WEBHOOK_URL,
        json={"update_id": 100, "message": {"chat": {"id": 555}, "text": "/tasas"}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret"},
    )

    assert res.status_code == 200
    assert res.json()["data"] == {"handled": True, "command": "/tasas"}
    send_mock.assert_awaited_once()
    sent_text = send_mock.await_args.args[1]
    assert "No se pudieron consultar las tasas" in sent_text
    assert send_mock.await_args.kwargs["parse_mode"] == "HTML"
    assert "inline_keyboard" in (send_mock.await_args.kwargs["reply_markup"] or {})


@pytest.mark.parametrize(
    ("text", "expected_cmd"),
    [
        ("hola mundo", None),
        ("/noexiste", "/noexiste"),
    ],
)
def test_webhook_sends_friendly_fallback_for_free_text_and_unknown_commands(
    monkeypatch, text: str, expected_cmd: str | None
):
    """Texto libre y comandos desconocidos reciben fallback invitando a /help y /tasas."""
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    send_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(dependencies.telegram_client, "send_message", send_mock)

    res = client.post(
        WEBHOOK_URL,
        json={"update_id": 101, "message": {"chat": {"id": 777}, "text": text}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret"},
    )

    assert res.status_code == 200
    assert res.json()["data"] == {"handled": True, "command": expected_cmd}
    send_mock.assert_awaited_once()
    sent_text = send_mock.await_args.args[1]
    assert "/help" in sent_text
    assert "/tasas" in sent_text


@pytest.mark.asyncio
async def test_tasas_truncates_oversized_results_safely():
    """Listas extensas se truncan <= 4096 caracteres sin dejar etiquetas HTML abiertas."""
    fake_rows = [
        {
            "code": f"CUR{i}",
            "platform": "Plataforma <0>",
            "variant": "buy",
            "value": 60.0 + i,
            "change": 0.25,
        }
        for i in range(180)
    ]
    handler = TelegramCommandHandler()
    handler._dollar_service.read_from_selection = AsyncMock(return_value=fake_rows)

    command, reply = await handler.handle_text("/tasas")

    assert command == "/tasas"
    assert len(reply) <= 4096
    assert "y más resultados" in reply
    assert reply.count("<b>") == reply.count("</b>")
    assert reply.count("<code>") == reply.count("</code>")


def test_register_telegram_webhook_commands_flag_calls_set_my_commands(monkeypatch, capsys):
    """--commands llama a TelegramBotClient.set_my_commands con BOT_COMMANDS."""
    monkeypatch.setattr(register_script, "load_dotenv", lambda **kw: False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:token")
    set_commands_mock = AsyncMock(return_value=True)
    monkeypatch.setattr(
        register_script.TelegramBotClient, "set_my_commands", set_commands_mock
    )

    exit_code = register_script.main(["--commands"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert "Menú nativo de comandos registrado correctamente" in out
    set_commands_mock.assert_awaited_once_with(BOT_COMMANDS)
