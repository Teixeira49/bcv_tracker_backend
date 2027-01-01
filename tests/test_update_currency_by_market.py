"""Tests para PUT /api/v1/venezuela/update-currencies/{market} (issue #70)."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.controller.venezuela_controller as ctrl
from api.core import dependencies
import api.core.auth.write_auth as write_auth
import api.main as main
from api.db import session as db_session
from api.db import seed as db_seed
from api.db.repositories import currency_repository
from api.core.errors.exceptions import SourceEmptyError, SourceTimeoutError
from api.models.bd_currency import Base, Currency, Platform
from api.schemas.market_request import MarketMode, MarketName, PLATFORM_BY_MARKET
from api.utils.constants.constants import Constants as c


client = TestClient(main.app, raise_server_exceptions=False)
svc = dependencies.dollar_service
V1 = f"{c.API_V1_STR}/venezuela"
UPDATE_BY_MARKET = f"{V1}/update-currencies"


_EXPECTED_DEFAULT_MODES = [
    (MarketName.BCV, MarketMode.LIVE_ALL, "get_raw_bcv_currencies"),
    (MarketName.YADIO, MarketMode.LIVE_ALL, "get_raw_yadio_currencies"),
    (MarketName.BINANCE, MarketMode.BOTH, "get_raw_binance_currencies"),
    (MarketName.BYBIT, MarketMode.BOTH, "get_raw_bybit_currencies"),
    (MarketName.OKX, MarketMode.BOTH, "get_raw_okx_currencies"),
    (MarketName.BITGET, MarketMode.BOTH, "get_raw_bitget_currencies"),
    (MarketName.AIRTM, MarketMode.LIVE_ALL, "get_raw_airtm_currencies"),
    (MarketName.DOLARAPI, MarketMode.LIVE_ALL, "get_raw_dolarapi_currencies"),
    (
        MarketName.EXCHANGE_MONITOR,
        MarketMode.EM_OWN_MONITOR,
        "get_raw_exchange_monitor_currencies",
    ),
]


@pytest.fixture
def isolated_sqlite_db(monkeypatch):
    """BD SQLite en memoria para verificar persistencia real de ``source_date``."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", factory)
    try:
        yield engine, factory
    finally:
        db_seed.clear_catalog_cache(engine)
        engine.dispose()


def _sample_raw_payload(market: MarketName):
    platform = PLATFORM_BY_MARKET[market]
    if market == MarketName.BCV:
        return {
            "date": "2026-12-27",
            "currencies": [
                svc.createCurrency(
                    "USD",
                    "Dólar",
                    52.5,
                    platform,
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_OFFICIAL,
                )
            ],
        }
    if market == MarketName.EXCHANGE_MONITOR:
        return {
            "date": "2026-12-27 14:30",
            "currencies": [
                svc.createCurrency(
                    "USD",
                    "Dólar",
                    61.2,
                    platform,
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_PARALLEL,
                ),
                svc.createCurrency(
                    "USD",
                    "Dólar",
                    60.8,
                    platform,
                    variant=c.VARIANT_AVERAGE,
                    market_type=c.MARKET_TYPE_PARALLEL,
                ),
            ],
        }
    if market in {MarketName.BINANCE, MarketName.BYBIT, MarketName.OKX, MarketName.BITGET}:
        return [
            svc.createCurrency(
                "USDT",
                "Tether",
                62.0,
                platform,
                variant=c.VARIANT_BUY,
                market_type=c.MARKET_TYPE_PARALLEL,
            ),
            svc.createCurrency(
                "USDT",
                "Tether",
                63.0,
                platform,
                variant=c.VARIANT_SELL,
                market_type=c.MARKET_TYPE_PARALLEL,
            ),
        ]
    if market == MarketName.DOLARAPI:
        return [
            svc.createCurrency(
                "USD",
                "Dólar",
                52.5,
                platform,
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_OFFICIAL,
            ),
            svc.createCurrency(
                "USD",
                "Dólar",
                61.0,
                platform,
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_PARALLEL,
            ),
        ]
    return [
        svc.createCurrency(
            "USD",
            "Dólar",
            60.5,
            platform,
            variant=c.VARIANT_NA,
            market_type=c.MARKET_TYPE_PARALLEL,
        )
    ]


# --------------------------------------------------------------------------- #
#  Cobertura de los 9 MarketName y modos por defecto
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("market,expected_mode,raw_method", _EXPECTED_DEFAULT_MODES)
def test_update_by_market_covers_all_markets_and_default_mode(
    monkeypatch, market: MarketName, expected_mode: MarketMode, raw_method: str
):
    """Cada uno de los 9 MarketName resuelve su modo en vivo y persiste solo ese mercado."""
    captured_selections = []
    original_update = svc.update_from_selection

    async def _spy_update(selection):
        captured_selections.append(selection)
        return await original_update(selection)

    monkeypatch.setattr(svc, "update_from_selection", _spy_update)
    monkeypatch.setattr(svc, raw_method, AsyncMock(return_value=_sample_raw_payload(market)))
    saved_mock = AsyncMock(return_value={"message": "ok", "updated_count": 1})
    monkeypatch.setattr(svc, "save_currencies_to_db_async", saved_mock)

    resp = client.put(f"{UPDATE_BY_MARKET}/{market.value}")

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == c.STATUS_OK_MSG
    data = body["data"]
    assert set(data.keys()) == {"message", "updated_count", "succeeded_markets", "failed_markets"}
    assert data["updated_count"] == 1
    assert data["succeeded_markets"] == [market.value]
    assert data["failed_markets"] == []

    assert len(captured_selections) == 1
    assert captured_selections[0].markets == {market: expected_mode}

    persisted_currencies = saved_mock.call_args[0][0]
    expected_platform = PLATFORM_BY_MARKET[market]
    assert persisted_currencies
    assert all(cur.platform == expected_platform for cur in persisted_currencies)


def test_default_mode_table_covers_every_enum_member():
    """Garantiza que todos los miembros de MarketName están probados y mapeados."""
    tested_markets = {market for market, _, _ in _EXPECTED_DEFAULT_MODES}
    assert tested_markets == set(MarketName)


def test_unknown_market_returns_422():
    """Un mercado desconocido en la ruta responde 422 sin tocar servicios."""
    resp = client.put(f"{UPDATE_BY_MARKET}/mercado_inexistente")
    assert resp.status_code == 422


# --------------------------------------------------------------------------- #
#  Persistencia de source_date para BCV y Exchange Monitor
# --------------------------------------------------------------------------- #
def test_bcv_source_date_persisted_in_db(monkeypatch, isolated_sqlite_db):
    """PUT /update-currencies/bcv persiste las tasas y su source_date en BD."""
    _, factory = isolated_sqlite_db
    monkeypatch.setattr(
        svc,
        "get_raw_bcv_currencies",
        AsyncMock(return_value=_sample_raw_payload(MarketName.BCV)),
    )

    resp = client.put(f"{UPDATE_BY_MARKET}/bcv")

    assert resp.status_code == 200
    assert resp.json()["data"]["updated_count"] == 1

    session = factory()
    try:
        rows = (
            session.query(Currency)
            .join(Currency.platform_entity)
            .filter(Platform.name == c.BCV_NAME)
            .all()
        )
        assert len(rows) == 1
        assert rows[0].source_date == "2026-12-27"
        assert rows[0].value == 52.5
    finally:
        session.close()


def test_exchange_monitor_source_date_persisted_in_db(monkeypatch, isolated_sqlite_db):
    """PUT /update-currencies/exchange_monitor persiste own+monitor con source_date."""
    _, factory = isolated_sqlite_db
    monkeypatch.setattr(
        svc,
        "get_raw_exchange_monitor_currencies",
        AsyncMock(return_value=_sample_raw_payload(MarketName.EXCHANGE_MONITOR)),
    )

    resp = client.put(f"{UPDATE_BY_MARKET}/exchange_monitor")

    assert resp.status_code == 200
    assert resp.json()["data"]["updated_count"] == 2

    session = factory()
    try:
        rows = (
            session.query(Currency)
            .join(Currency.platform_entity)
            .filter(Platform.name == c.EXCHANGE_MONITOR_NAME)
            .order_by(Currency.variant.asc())
            .all()
        )
        assert len(rows) == 2
        assert {row.variant for row in rows} == {c.VARIANT_AVERAGE, c.VARIANT_NA}
        assert all(row.source_date == "2026-12-27 14:30" for row in rows)
    finally:
        session.close()


# --------------------------------------------------------------------------- #
#  Autenticación (401) y Rate-Limit (429)
# --------------------------------------------------------------------------- #
@pytest.mark.auth_enforced
def test_update_by_market_requires_auth_and_accepts_bearer_or_qstash(monkeypatch):
    """Rechaza 401 sin credenciales/inválidas y autoriza Bearer o QStash válido."""
    monkeypatch.setenv("UPDATE_API_KEY", "secret-market-key")
    monkeypatch.setenv("QSTASH_CURRENT_SIGNING_KEY", "sig_curr")
    monkeypatch.setenv("QSTASH_NEXT_SIGNING_KEY", "sig_next")

    # Sin headers -> 401
    unauth = client.put(f"{UPDATE_BY_MARKET}/bcv")
    assert unauth.status_code == 401
    assert set(unauth.json().keys()) == {"status", "message"}

    # Bearer inválido -> 401
    bad_bearer = client.put(
        f"{UPDATE_BY_MARKET}/bcv",
        headers={"Authorization": "Bearer wrong"},
    )
    assert bad_bearer.status_code == 401

    # Bearer válido -> 200
    monkeypatch.setattr(
        svc,
        "get_raw_bcv_currencies",
        AsyncMock(return_value=_sample_raw_payload(MarketName.BCV)),
    )
    monkeypatch.setattr(
        svc,
        "save_currencies_to_db_async",
        AsyncMock(return_value={"message": "ok", "updated_count": 1}),
    )
    ok_bearer = client.put(
        f"{UPDATE_BY_MARKET}/bcv",
        headers={"Authorization": "Bearer secret-market-key"},
    )
    assert ok_bearer.status_code == 200

    # QStash signature válida -> 200
    captured = {}

    class FakeReceiver:
        def __init__(self, current_signing_key: str, next_signing_key: str):
            captured["keys"] = (current_signing_key, next_signing_key)

        def verify(self, *, signature: str, body: str):
            captured["signature"] = signature
            captured["body"] = body

    monkeypatch.setattr(write_auth, "Receiver", FakeReceiver)
    ok_qstash = client.put(
        f"{UPDATE_BY_MARKET}/bcv",
        headers={"Upstash-Signature": "jwt.qstash.sig"},
    )
    assert ok_qstash.status_code == 200
    assert captured["signature"] == "jwt.qstash.sig"
    assert json.loads(json.dumps(captured["body"])) == ""

    # QStash signature inválida -> 401
    class FailingReceiver:
        def __init__(self, current_signing_key: str, next_signing_key: str):
            pass

        def verify(self, *, signature: str, body: str):
            raise ValueError("Invalid signature")

    monkeypatch.setattr(write_auth, "Receiver", FailingReceiver)
    bad_qstash = client.put(
        f"{UPDATE_BY_MARKET}/bcv",
        headers={"Upstash-Signature": "bad.sig"},
    )
    assert bad_qstash.status_code == 401


def test_update_by_market_enforces_rate_limit_429(monkeypatch):
    """Exceder WRITE_RATE_LIMIT_MAX_REQUESTS devuelve 429 con Retry-After."""
    monkeypatch.setattr(
        svc,
        "update_from_selection",
        AsyncMock(
            return_value={
                "message": "ok",
                "updated_count": 1,
                "succeeded_markets": ["yadio"],
                "failed_markets": [],
            }
        ),
    )
    headers = {"X-Forwarded-For": "198.51.100.70"}

    for _ in range(c.WRITE_RATE_LIMIT_MAX_REQUESTS):
        res = client.put(f"{UPDATE_BY_MARKET}/yadio", headers=headers)
        assert res.status_code == 200

    blocked = client.put(f"{UPDATE_BY_MARKET}/yadio", headers=headers)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.json() == {
        "status": c.STATUS_ERROR_MSG,
        "message": c.WRITE_RATE_LIMIT_EXCEEDED_MSG,
    }


# --------------------------------------------------------------------------- #
#  Propagación de errores 408 / 502 y no invalidación en fallo
# --------------------------------------------------------------------------- #
def test_timeout_error_returns_408_without_saving_or_invalidating_cache(monkeypatch):
    """SourceTimeoutError propaga HTTP 408 y no invalida caché ni persiste."""
    monkeypatch.setattr(
        svc,
        "get_raw_airtm_currencies",
        AsyncMock(side_effect=SourceTimeoutError(c.AIRTM_NAME)),
    )
    save_mock = AsyncMock()
    monkeypatch.setattr(svc, "save_currencies_to_db_async", save_mock)
    invalidate_spy = []
    monkeypatch.setattr(svc, "invalidate_market_cache", lambda m: invalidate_spy.append(m) or 0)

    resp = client.put(f"{UPDATE_BY_MARKET}/airtm")

    assert resp.status_code == 408
    assert resp.json()["status"] == c.STATUS_ERROR_MSG
    save_mock.assert_not_awaited()
    assert invalidate_spy == []


def test_source_empty_or_unavailable_returns_502_without_saving_or_invalidating_cache(monkeypatch):
    """SourceEmptyError propaga HTTP 502 tras reintento y no invalida caché."""
    monkeypatch.setattr(
        svc,
        "get_raw_bybit_currencies",
        AsyncMock(side_effect=SourceEmptyError(c.BYBIT_NAME)),
    )
    save_mock = AsyncMock()
    monkeypatch.setattr(svc, "save_currencies_to_db_async", save_mock)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    invalidate_spy = []
    monkeypatch.setattr(svc, "invalidate_market_cache", lambda m: invalidate_spy.append(m) or 0)

    resp = client.put(f"{UPDATE_BY_MARKET}/bybit")

    assert resp.status_code == 502
    assert resp.json()["status"] == c.STATUS_ERROR_MSG
    save_mock.assert_not_awaited()
    assert invalidate_spy == []


# --------------------------------------------------------------------------- #
#  Invalidación de caché TTL y preservación del endpoint global / Swagger tag
# --------------------------------------------------------------------------- #
def test_update_by_market_invalidates_only_target_market_cache(monkeypatch):
    """Actualizar /update-currencies/bcv invalida bcv:* sin evictar otros mercados."""
    bcv_payload_1 = {
        "date": "2026-12-27",
        "currencies": [svc.serialize_with_image(cur) for cur in _sample_raw_payload(MarketName.BCV)["currencies"]],
    }
    bcv_v2 = svc.createCurrency(
        "USD",
        "Dólar",
        55.0,
        c.BCV_NAME,
        variant=c.VARIANT_NA,
        market_type=c.MARKET_TYPE_OFFICIAL,
    )
    bcv_payload_2 = {
        "date": "2026-12-28",
        "currencies": [svc.serialize_with_image(bcv_v2)],
    }
    bcv_live_mock = AsyncMock(side_effect=[bcv_payload_1, bcv_payload_2])
    yadio_live_mock = AsyncMock(
        return_value=[svc.serialize_with_image(cur) for cur in _sample_raw_payload(MarketName.YADIO)]
    )
    monkeypatch.setattr(svc, "getCurrenciesByBCV", bcv_live_mock)
    monkeypatch.setattr(svc, "getCurrenciesByYadio", yadio_live_mock)
    monkeypatch.setattr(
        svc,
        "update_from_selection",
        AsyncMock(
            return_value={
                "message": "ok",
                "updated_count": 1,
                "succeeded_markets": ["bcv"],
                "failed_markets": [],
            }
        ),
    )

    assert client.get(f"{V1}/bcv").json()["data"]["currencies"][0]["value"] == 52.5
    assert client.get(f"{V1}/yadio").json()["data"][0]["value"] == 60.5

    upd = client.put(f"{UPDATE_BY_MARKET}/bcv")
    assert upd.status_code == 200

    # BCV se invalidó y vuelve a consultar en vivo
    assert client.get(f"{V1}/bcv").json()["data"]["currencies"][0]["value"] == 55.0
    assert bcv_live_mock.await_count == 2
    # Yadio permanece en caché
    assert client.get(f"{V1}/yadio").json()["data"][0]["value"] == 60.5
    assert yadio_live_mock.await_count == 1


def test_swagger_tag_and_global_update_endpoint_intact():
    """El endpoint parametrizado usa 'Venezuela | Save Data' y preserva /update-currencies."""
    main.app.openapi_schema = None
    schema = main.app.openapi()
    paths = schema["paths"]

    by_market_op = paths[f"{UPDATE_BY_MARKET}/{{market}}"]["put"]
    global_op = paths[UPDATE_BY_MARKET]["put"]

    assert by_market_op["tags"] == ["Venezuela | Save Data"]
    assert global_op["tags"] == ["Venezuela | Save Data"]
    assert "200" in by_market_op["responses"]
    assert "401" in by_market_op["responses"]
    assert "429" in by_market_op["responses"]
    assert "422" in by_market_op["responses"]
    assert "408" in by_market_op["responses"]
    assert "502" in by_market_op["responses"]
    assert "500" in by_market_op["responses"]
