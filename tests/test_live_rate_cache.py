"""Issue #44: caché en memoria con TTL por fuente para endpoints de tasas en vivo."""

from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

import api.controller.venezuela_controller as ctrl
from api.core import dependencies
import api.main as main
from api.core.cache import ttl_cache as cache_module
from api.core.errors.exceptions import SourceUnavailableError
from api.utils.constants.constants import Constants as c


client = TestClient(main.app, raise_server_exceptions=False)
svc = dependencies.dollar_service
V1 = f"{c.API_V1_STR}/venezuela"


def _bcv_payload(usd_value=50.0):
    return {
        "date": "2026-12-27T00:00:00-04:00",
        "currencies": [
            {
                "id": None,
                "code": "USD",
                "name": "Dolar",
                "platform": c.BCV_NAME,
                "variant": c.VARIANT_NA,
                "value": usd_value,
                "change": 0.0,
                "createDate": None,
                "updateDate": None,
                "platform_img": c.BCV_LOGO_URL,
            }
        ],
    }


def _cur_dict(code, platform, value):
    return {
        "id": None,
        "code": code,
        "name": code,
        "platform": platform,
        "variant": c.VARIANT_NA,
        "value": value,
        "change": 0.0,
        "createDate": None,
        "updateDate": None,
        "platform_img": None,
    }


def test_bcv_endpoint_serves_from_cache_without_extra_io(monkeypatch):
    """Un HIT en GET /bcv no vuelve a consultar la fuente externa."""
    bcv_mock = AsyncMock(return_value=_bcv_payload(50.0))
    monkeypatch.setattr(svc, "getCurrenciesByBCV", bcv_mock)

    r1 = client.get(f"{V1}/bcv")
    r2 = client.get(f"{V1}/bcv")

    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json() == r2.json()
    assert bcv_mock.await_count == 1


def test_cache_expires_after_source_ttl(monkeypatch):
    """Al vencer CACHE_TTL_BCV_SECONDS se vuelve a consultar la fuente."""
    clock = {"now": 100.0}
    monkeypatch.setattr(cache_module.time, "monotonic", lambda: clock["now"])

    bcv_mock = AsyncMock(side_effect=[_bcv_payload(50.0), _bcv_payload(51.0)])
    monkeypatch.setattr(svc, "getCurrenciesByBCV", bcv_mock)

    assert client.get(f"{V1}/bcv").json()["data"]["currencies"][0]["value"] == 50.0
    clock["now"] += c.CACHE_TTL_BCV_SECONDS - 1
    assert client.get(f"{V1}/bcv").json()["data"]["currencies"][0]["value"] == 50.0
    assert bcv_mock.await_count == 1

    clock["now"] += 2
    assert client.get(f"{V1}/bcv").json()["data"]["currencies"][0]["value"] == 51.0
    assert bcv_mock.await_count == 2


def test_shared_cache_between_bcv_and_all_currencies(monkeypatch):
    """Calentar bcv:all en GET /bcv evita re-scrapear el BCV en GET /."""
    bcv_mock = AsyncMock(return_value=_bcv_payload(50.0))
    monkeypatch.setattr(svc, "getCurrenciesByBCV", bcv_mock)
    monkeypatch.setattr(
        svc, "getCurrenciesByYadio", AsyncMock(return_value=[_cur_dict("USD", c.YADIO_NAME, 60.0)])
    )
    monkeypatch.setattr(
        svc,
        "get_raw_bybit_currencies",
        AsyncMock(return_value=[svc.createCurrency("USDT", "Tether", 61.0, c.BYBIT_NAME, variant=c.VARIANT_BUY, market_type=c.MARKET_TYPE_PARALLEL)]),
    )
    monkeypatch.setattr(
        svc,
        "getCurrenciesByExchangeMonitor",
        AsyncMock(return_value={"date": None, "currencies": [_cur_dict("USD", c.EXCHANGE_MONITOR_NAME, 62.0)]}),
    )
    monkeypatch.setattr(
        svc,
        "get_raw_binance_currencies",
        AsyncMock(return_value=[svc.createCurrency("USDT", "Tether", 63.0, c.BINANCE_NAME, variant=c.VARIANT_BUY, market_type=c.MARKET_TYPE_PARALLEL)]),
    )

    assert client.get(f"{V1}/bcv").status_code == 200
    assert client.get(V1).status_code == 200
    assert bcv_mock.await_count == 1


def test_errors_are_never_cached(monkeypatch):
    """Una excepción de fuente externa no se cachea; el siguiente request reintenta."""
    bcv_mock = AsyncMock(side_effect=[SourceUnavailableError(c.BCV_NAME), _bcv_payload(52.0)])
    monkeypatch.setattr(svc, "getCurrenciesByBCV", bcv_mock)

    assert client.get(f"{V1}/bcv").status_code == 502
    ok = client.get(f"{V1}/bcv")
    assert ok.status_code == 200
    assert ok.json()["data"]["currencies"][0]["value"] == 52.0
    assert bcv_mock.await_count == 2


def test_update_currencies_invalidates_cached_market(monkeypatch):
    """PUT /update-currencies invalida la caché de cada mercado actualizado con éxito."""
    bcv_live_mock = AsyncMock(side_effect=[_bcv_payload(50.0), _bcv_payload(55.0)])
    monkeypatch.setattr(svc, "getCurrenciesByBCV", bcv_live_mock)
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

    assert client.get(f"{V1}/bcv").json()["data"]["currencies"][0]["value"] == 50.0
    assert client.put(f"{V1}/update-currencies", json={"markets": {"bcv": "todas"}}).status_code == 200
    assert client.get(f"{V1}/bcv").json()["data"]["currencies"][0]["value"] == 55.0
    assert bcv_live_mock.await_count == 2


def test_ttl_cache_deepcopies_and_caps_max_entries(monkeypatch):
    """TTLCache aísla mutaciones externas y respeta max_entries."""
    clock = {"now": 10.0}
    monkeypatch.setattr(cache_module.time, "monotonic", lambda: clock["now"])

    cache = cache_module.TTLCache(max_entries=2)
    payload = {"items": [1, 2]}
    cache.set("k1", payload, ttl=60)
    payload["items"].append(999)

    got = cache.get("k1")
    assert got == {"items": [1, 2]}
    got["items"].append(888)
    assert cache.get("k1") == {"items": [1, 2]}

    cache.set("k2", {"v": 2}, ttl=60)
    cache.set("k3", {"v": 3}, ttl=60)
    assert cache.get("k1") is None
    assert cache.get("k2") == {"v": 2}
    assert cache.get("k3") == {"v": 3}
