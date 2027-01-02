"""Issue #148: DI unificada, caché TTL en DollarService, singleflight y cliente HTTP compartido."""

import ast
import asyncio
import copy
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Optional
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import httpx
import pytest
from starlette.requests import Request

import api.controller.telegram_controller as tg_ctrl
from api.core import dependencies
from api.controller import venezuela as ctrl
from api.core.alerts import (
    AlertDispatcher,
    AlertEvent,
    ResendEmailAlertChannel,
    TelegramAlertChannel,
    alert_dispatcher,
)
from api.core.cache import CacheBackend, RateCacheStore, TTLCache, live_rate_cache
from api.core.cache import ttl_cache as cache_module
from api.core.dependencies import (
    get_dollar_service,
    get_http_client,
    get_telegram_client,
    get_telegram_command_handler,
)
from api.core.errors.exceptions import SourceUnavailableError
from api.core.telegram import TelegramBotClient
import api.main as main
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c


def _make_dummy_request(app) -> Request:
    return Request({"type": "http", "app": app, "headers": []})


def test_ttl_cache_implements_decoupled_store_protocol():
    """TTLCache y live_rate_cache cumplen con el protocolo RateCacheStore / CacheBackend."""
    cache = TTLCache(max_entries=8)
    assert isinstance(cache, RateCacheStore)
    assert isinstance(live_rate_cache, CacheBackend)


@pytest.mark.asyncio
async def test_dollar_service_accepts_custom_cache_backend():
    """DollarService puede usar un store alternativo inyectado sin cambiar consumidores."""

    class FakeStore:
        def __init__(self) -> None:
            self.data: Dict[str, Any] = {}
            self.calls: list[str] = []

        def get(self, key: str) -> Optional[Any]:
            return self.data.get(key)

        def set(self, key: str, value: Any, ttl: float) -> None:
            self.data[key] = value

        async def get_or_fetch(
            self, key: str, ttl: float, fetcher: Callable[[], Awaitable[Any]]
        ) -> Any:
            self.calls.append(key)
            if key in self.data:
                return self.data[key]
            val = await fetcher()
            self.data[key] = val
            return val

        def invalidate_prefix(self, prefix: str) -> int:
            keys = [k for k in self.data if k.startswith(prefix)]
            for k in keys:
                self.data.pop(k, None)
            return len(keys)

        def clear(self) -> None:
            self.data.clear()

    store = FakeStore()
    assert isinstance(store, RateCacheStore)

    svc = DollarService(cache=store)
    bcv_mock = AsyncMock(return_value={"date": "2026-12-28", "currencies": []})
    svc.getCurrenciesByBCV = bcv_mock  # type: ignore[method-assign]

    res1 = await svc.get_cached_bcv_currencies()
    res2 = await svc.get_cached_bcv_currencies()
    assert res1 == res2 == {"date": "2026-12-28", "currencies": []}
    assert bcv_mock.await_count == 1
    assert store.calls == ["bcv:all", "bcv:all"]

    removed = svc.invalidate_market_cache("bcv")
    assert removed == 1
    assert "bcv:all" not in store.data


@pytest.mark.asyncio
async def test_ttl_cache_singleflight_deduplicates_concurrent_miss_and_isolates_mutations():
    """N corrutinas concurrentes sobre un MISS invocan fetcher() una sola vez y aíslan mutaciones."""
    cache = TTLCache(max_entries=16)
    calls = 0
    gate = asyncio.Event()

    async def slow_fetcher():
        nonlocal calls
        calls += 1
        await gate.wait()
        return {"rates": [{"code": "USD", "value": 50.0}]}

    tasks = [asyncio.create_task(cache.get_or_fetch("bcv:all", 60.0, slow_fetcher)) for _ in range(10)]
    await asyncio.sleep(0)
    gate.set()
    results = await asyncio.gather(*tasks)

    assert calls == 1
    assert len(results) == 10
    assert all(r == {"rates": [{"code": "USD", "value": 50.0}]} for r in results)

    # Mutar la respuesta de un caller no contamina a otros ni a la caché
    results[0]["rates"][0]["value"] = 999.0
    results[1]["rates"].append({"code": "EUR", "value": 55.0})
    assert cache.get("bcv:all") == {"rates": [{"code": "USD", "value": 50.0}]}


@pytest.mark.asyncio
async def test_ttl_cache_miss_uses_single_deepcopy(monkeypatch):
    """Un MISS sin waiters concurrentes realiza una sola copia deepcopy (elimina la doble copia)."""
    cache = TTLCache(max_entries=16)
    deepcopy_calls = 0
    real_deepcopy = copy.deepcopy

    def counting_deepcopy(obj, memo=None):
        nonlocal deepcopy_calls
        deepcopy_calls += 1
        return real_deepcopy(obj, memo)

    monkeypatch.setattr(cache_module.copy, "deepcopy", counting_deepcopy)

    payload = {"items": [1, 2, 3]}
    got = await cache.get_or_fetch("k:single", 60.0, AsyncMock(return_value=payload))
    assert got == {"items": [1, 2, 3]}
    assert deepcopy_calls == 1

    # Mutar el resultado retornado no altera el valor guardado en caché
    got["items"].append(4)
    assert cache.get("k:single") == {"items": [1, 2, 3]}


@pytest.mark.asyncio
async def test_ttl_cache_singleflight_propagates_error_without_caching_and_cleans_inflight():
    """Una excepción en fetcher() se propaga a todos los waiters, no se cachea y limpia _inflight."""
    cache = TTLCache(max_entries=16)
    attempts = 0
    gate = asyncio.Event()

    async def flaky_fetcher():
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            await gate.wait()
            raise SourceUnavailableError(c.BCV_NAME, "503")
        return {"ok": True}

    waiters = [
        asyncio.create_task(cache.get_or_fetch("bcv:all", 60.0, flaky_fetcher))
        for _ in range(4)
    ]
    await asyncio.sleep(0)
    gate.set()
    outcomes = await asyncio.gather(*waiters, return_exceptions=True)

    assert attempts == 1
    assert all(isinstance(exc, SourceUnavailableError) for exc in outcomes)
    assert cache.get("bcv:all") is None
    assert cache._inflight == {}

    # El siguiente request reintenta normalmente
    recovered = await cache.get_or_fetch("bcv:all", 60.0, flaky_fetcher)
    assert recovered == {"ok": True}
    assert attempts == 2


@pytest.mark.asyncio
async def test_ttl_cache_singleflight_handles_cancellation_and_clear():
    """Cancelar al líder o a un waiter limpia _inflight; clear() vacía _inflight."""
    cache = TTLCache(max_entries=16)
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocking_fetcher():
        started.set()
        await release.wait()
        return {"value": 1}

    leader = asyncio.create_task(cache.get_or_fetch("k:cancel", 60.0, blocking_fetcher))
    await started.wait()
    waiter = asyncio.create_task(cache.get_or_fetch("k:cancel", 60.0, blocking_fetcher))
    await asyncio.sleep(0)

    # Cancelar solo al waiter no cancela al líder
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert not leader.done()

    # Cancelar al líder limpia _inflight
    leader.cancel()
    with pytest.raises(asyncio.CancelledError):
        await leader
    assert cache._inflight == {}

    # clear() limpia entradas e _inflight incluso si había algo en vuelo
    started2 = asyncio.Event()

    async def blocking_fetcher_2():
        started2.set()
        await asyncio.sleep(5)
        return {"value": 2}

    t = asyncio.create_task(cache.get_or_fetch("k:clear", 60.0, blocking_fetcher_2))
    await started2.wait()
    assert len(cache._inflight) == 1
    cache.clear()
    assert cache._inflight == {}
    t.cancel()
    with pytest.raises(asyncio.CancelledError):
        await t


def test_ttl_cache_singleflight_isolates_event_loops():
    """Distintos event loops tienen entradas _inflight separadas sin errores cross-loop."""
    cache = TTLCache(max_entries=16)
    calls = 0

    async def fetch_val():
        nonlocal calls
        calls += 1
        return {"loop": calls}

    res1 = asyncio.run(cache.get_or_fetch("k:loop", 60.0, fetch_val))
    cache.clear()
    res2 = asyncio.run(cache.get_or_fetch("k:loop", 60.0, fetch_val))

    assert res1 == {"loop": 1}
    assert res2 == {"loop": 2}
    assert cache._inflight == {}


def test_venezuela_controller_has_no_direct_live_rate_cache_usage():
    """Ningún sub-router en api/controller/venezuela/ importa ni usa live_rate_cache."""
    controller_dir = (
        Path(__file__).resolve().parent.parent
        / "api"
        / "controller"
        / "venezuela"
    )
    py_files = sorted(controller_dir.glob("*.py"))
    assert py_files
    source = "\n".join(p.read_text(encoding="utf-8") for p in py_files)
    tree = ast.parse(source)
    names = {
        node.id for node in ast.walk(tree) if isinstance(node, ast.Name)
    }
    imported = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
    }
    assert "live_rate_cache" not in names
    assert "live_rate_cache" not in imported


def test_lifespan_wires_shared_resources_and_detaches_on_shutdown():
    """El lifespan enlaza DollarService, Telegram y AlertDispatcher sobre app.state y los limpia."""
    with TestClient(main.app) as client:
        req = _make_dummy_request(main.app)
        secure = main.app.state.http_client

        assert get_http_client(req) is secure
        assert get_dollar_service(req) is dependencies.dollar_service
        assert get_telegram_client(req) is dependencies.telegram_client
        assert get_telegram_command_handler(req) is dependencies.command_handler
        assert dependencies.command_handler._dollar_service is dependencies.dollar_service
        assert dependencies.telegram_client._shared_client is secure

        for channel in alert_dispatcher._channels:
            if isinstance(channel, ResendEmailAlertChannel):
                assert channel._shared_client is secure
            elif isinstance(channel, TelegramAlertChannel):
                assert channel._client._shared_client is secure

        assert client.get("/health").status_code == 200

    # Al salir del lifespan todo queda limpiado sin fugar referencias cerradas
    assert dependencies.telegram_client._shared_client is None
    for channel in alert_dispatcher._channels:
        if isinstance(channel, ResendEmailAlertChannel):
            assert channel._shared_client is None
        elif isinstance(channel, TelegramAlertChannel):
            assert channel._client._shared_client is None

    # Fallback sin lifespan vuelve a los singletons de módulo
    req_after = _make_dummy_request(main.app)
    assert get_http_client(req_after) is None
    assert get_dollar_service(req_after) is dependencies.dollar_service
    assert get_telegram_client(req_after) is dependencies.telegram_client
    assert get_telegram_command_handler(req_after) is dependencies.command_handler


def test_telegram_and_http_share_dollar_service_and_cache(monkeypatch):
    """El handler de Telegram y los endpoints HTTP comparten DollarService y TTLCache."""
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "tg-secret")
    bcv_mock = AsyncMock(
        return_value={
            "date": "2026-12-28",
            "currencies": [
                {
                    "id": None,
                    "code": "USD",
                    "name": "Dolar",
                    "platform": c.BCV_NAME,
                    "variant": c.VARIANT_NA,
                    "value": 54.0,
                    "change": 0.0,
                    "createDate": None,
                    "updateDate": None,
                    "platform_img": c.BCV_LOGO_URL,
                }
            ],
        }
    )
    read_mock = AsyncMock(return_value=[])
    send_mock = AsyncMock(return_value=True)

    monkeypatch.setattr(dependencies.dollar_service, "getCurrenciesByBCV", bcv_mock)
    monkeypatch.setattr(dependencies.dollar_service, "read_from_selection", read_mock)
    monkeypatch.setattr(dependencies.telegram_client, "send_message", send_mock)

    with TestClient(main.app) as client:
        r_http = client.get(f"{c.API_V1_STR}/venezuela/bcv")
        assert r_http.status_code == 200
        assert bcv_mock.await_count == 1

        r_tg = client.post(
            "/telegram/webhook",
            json={"update_id": 1, "message": {"chat": {"id": 123}, "text": "/tasas"}},
            headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret"},
        )
        assert r_tg.status_code == 200
        assert read_mock.await_count == 1
        assert dependencies.command_handler._dollar_service is dependencies.dollar_service


@pytest.mark.asyncio
async def test_telegram_client_and_resend_channel_use_shared_client_and_fallback(monkeypatch):
    """TelegramBotClient y ResendEmailAlertChannel usan _shared_client si existe y efímero si es None."""
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setenv("RESEND_API_KEY", "re_test_123")

    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        if "resend.com" in str(request.url):
            return httpx.Response(200, json={"id": "email_1"})
        return httpx.Response(200, json={"ok": True, "result": True})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as shared:
        tg = TelegramBotClient()
        tg.set_shared_client(shared)

        email_ch = ResendEmailAlertChannel()
        email_ch.set_shared_client(shared)

        tg_ch = TelegramAlertChannel(client=tg)
        dispatcher = AlertDispatcher(channels=[email_ch, tg_ch])

        event = AlertEvent(
            source="BCV",
            error_type="SourceUnavailableError",
            message="down",
            severity="error",
        )
        assert await tg.send_message(111, "hola") is True
        assert await email_ch.send(event, {"email": "ops@example.com"}) is True
        assert await tg_ch.send(event, {"chat_id": "111"}) is True
        assert len(calls) == 3

        dispatcher.set_shared_client(None)
        assert tg._shared_client is None
        assert email_ch._shared_client is None
