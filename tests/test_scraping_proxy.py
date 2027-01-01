"""Tests para Issue #53: proxy HTTP genérico opcional exclusivo para scrapers HTML."""

import logging
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from api.core.client.http_client import HttpClient
from api.core.config.config import Config, get_settings
from api.core.errors.exceptions import SourceEmptyError, SourceParsingError
from api.providers.exchange_monitor import ExchangeMonitorProvider
from api.utils.constants.constants import Constants as c


_SECRET_PROXY = "http://user123:supersecretpass@proxy.webshare.test:80"
_BCV_URL = "http://testserver.local/rates"


def _make_fake_async_client(recorded, *, direct_behavior=None, proxy_behavior=None):
    """Genera un reemplazo de ``httpx.AsyncClient`` que registra ``proxy`` y ``verify``."""

    class _FakeAsyncClient:
        def __init__(self, **kwargs):
            self.proxy = kwargs.get("proxy")
            self.verify = kwargs.get("verify")
            recorded.append({"proxy": self.proxy, "verify": self.verify, "headers": kwargs.get("headers")})

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def request(self, method, url, **kwargs):
            if self.proxy:
                if proxy_behavior is not None:
                    return proxy_behavior(method, url, self.proxy)
                return httpx.Response(
                    200,
                    content=b"<html>proxied</html>",
                    request=httpx.Request(method, url),
                )
            if direct_behavior is not None:
                return direct_behavior(method, url)
            return httpx.Response(
                200,
                content=b"<html>direct</html>",
                request=httpx.Request(method, url),
            )

    return _FakeAsyncClient


def test_proxy_disabled_by_default_and_kill_switch(monkeypatch):
    """Sin SCRAPING_PROXY_ENABLED=true, el kill-switch mantiene el proxy apagado."""
    monkeypatch.delenv("SCRAPING_PROXY_ENABLED", raising=False)
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    assert get_settings().get_scraping_proxy_url() is None

    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "false")
    assert get_settings().get_scraping_proxy_url() is None


def test_proxy_validation_fail_fast_without_leaking_values(monkeypatch):
    """Con SCRAPING_PROXY_ENABLED=true valida SCRAPING_PROXY_URL sin filtrar credenciales."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.delenv("SCRAPING_PROXY_URL", raising=False)
    with pytest.raises(EnvironmentError) as exc_missing:
        Config.validate()
    assert "SCRAPING_PROXY_URL" in str(exc_missing.value)

    bad_value = "socks5://secretuser:topsecret@bad-proxy:1080"
    monkeypatch.setenv("SCRAPING_PROXY_URL", bad_value)
    with pytest.raises(EnvironmentError) as exc_scheme:
        Config.validate()
    assert "SCRAPING_PROXY_URL" in str(exc_scheme.value)
    assert "topsecret" not in str(exc_scheme.value)
    assert "secretuser" not in str(exc_scheme.value)


def test_proxy_mode_validation(monkeypatch):
    """SCRAPING_PROXY_MODE solo acepta 'fallback' o 'always'."""
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "invalid-mode")
    with pytest.raises(ValueError, match="SCRAPING_PROXY_MODE"):
        get_settings()


@pytest.mark.asyncio
async def test_get_content_fallback_skips_proxy_when_direct_succeeds(monkeypatch):
    """En modo fallback, si la petición directa da 200 nunca se usa el proxy."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "fallback")

    recorded = []
    client = HttpClient()
    with patch("api.core.client.http_client.httpx.AsyncClient", _make_fake_async_client(recorded)):
        body = await client.get_content(_BCV_URL, verify=False, use_proxy=True)

    assert body == b"<html>direct</html>"
    assert len(recorded) == 1
    assert recorded[0]["proxy"] is None
    assert recorded[0]["verify"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("status_code", [403, 429, 503])
async def test_get_content_fallback_retries_via_proxy_on_block_or_error(monkeypatch, caplog, status_code):
    """En modo fallback, ante 403/429/503 reintenta vía proxy sin loguear credenciales."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "fallback")

    def _direct_fail(method, url):
        req = httpx.Request(method, url)
        return httpx.Response(status_code, request=req)

    recorded = []
    client = HttpClient()
    with (
        caplog.at_level(logging.WARNING),
        patch(
            "api.core.client.http_client.httpx.AsyncClient",
            _make_fake_async_client(recorded, direct_behavior=_direct_fail),
        ),
    ):
        body = await client.get_content(_BCV_URL, verify=False, use_proxy=True)

    assert body == b"<html>proxied</html>"
    assert [r["proxy"] for r in recorded] == [None, _SECRET_PROXY]
    assert all(r["verify"] is False for r in recorded)
    assert "supersecretpass" not in caplog.text
    assert "user123" not in caplog.text


@pytest.mark.asyncio
async def test_get_content_always_mode_routes_directly_via_proxy(monkeypatch):
    """En modo always, BCV usa directamente el proxy."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "always")

    recorded = []
    client = HttpClient()
    with patch("api.core.client.http_client.httpx.AsyncClient", _make_fake_async_client(recorded)):
        body = await client.get_content(_BCV_URL, verify=False, use_proxy=True)

    assert body == b"<html>proxied</html>"
    assert len(recorded) == 1
    assert recorded[0]["proxy"] == _SECRET_PROXY


@pytest.mark.asyncio
async def test_non_scraping_json_calls_never_use_proxy(monkeypatch):
    """Las llamadas JSON (use_proxy=False por defecto) jamás usan el proxy."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "always")

    def _json_ok(method, url):
        return httpx.Response(200, json={"ok": True}, request=httpx.Request(method, url))

    recorded = []
    client = HttpClient()
    with patch(
        "api.core.client.http_client.httpx.AsyncClient",
        _make_fake_async_client(recorded, direct_behavior=_json_ok),
    ):
        data = await client.get("https://api.binance.test/rates")

    assert data == {"ok": True}
    assert len(recorded) == 1
    assert recorded[0]["proxy"] is None


@pytest.mark.asyncio
async def test_proxy_connection_error_redacts_credentials(monkeypatch):
    """Si falla la conexión al proxy, las credenciales no se filtran en la excepción."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "always")

    def _proxy_boom(method, url, proxy):
        raise httpx.ConnectError(f"failed connecting via {proxy}")

    recorded = []
    client = HttpClient()
    with patch(
        "api.core.client.http_client.httpx.AsyncClient",
        _make_fake_async_client(recorded, proxy_behavior=_proxy_boom),
    ):
        with pytest.raises(httpx.ConnectError) as exc:
            await client.get_content(_BCV_URL, verify=False, use_proxy=True)

    assert "supersecretpass" not in str(exc.value)
    assert "user123" not in str(exc.value)


@pytest.mark.asyncio
async def test_tls_isolation_still_blocks_non_bcv_verify_false_with_proxy(monkeypatch):
    """Incluso con use_proxy=True, verify=False sigue prohibido fuera del host BCV."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "always")

    client = HttpClient()
    with pytest.raises(ValueError, match="BCV"):
        await client.get_content("https://other-host.example/data", verify=False, use_proxy=True)


@pytest.mark.asyncio
async def test_exchange_monitor_fallback_retries_full_handshake_via_proxy(monkeypatch):
    """Exchange Monitor reintenta el handshake completo vía proxy si directo da 403."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "fallback")

    client = HttpClient()
    provider = ExchangeMonitorProvider(client)
    calls = []

    async def _fake_handshake(proxy_url=None):
        calls.append(proxy_url)
        if proxy_url is None:
            req = httpx.Request("GET", "https://exchangemonitor.test")
            raise httpx.HTTPStatusError("403", request=req, response=httpx.Response(403, request=req))
        return {"success": True, "data": [{"id": "ve-em", "rate": "50,0"}], "settings": {}}

    provider._run_csrf_handshake = AsyncMock(side_effect=_fake_handshake)

    result = await provider.fetch_payload()
    assert result["success"] is True
    assert calls == [None, _SECRET_PROXY]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "direct_exc",
    [
        SourceParsingError(c.EXCHANGE_MONITOR_NAME, detail="token CSRF ausente en el HTML"),
        SourceEmptyError(c.EXCHANGE_MONITOR_NAME),
    ],
)
async def test_exchange_monitor_fallback_retries_on_challenge_or_empty_payload(
    monkeypatch, direct_exc
):
    """En modo fallback, reintenta vía proxy si el HTML viene sin CSRF o el JSON viene vacío."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "fallback")

    client = HttpClient()
    provider = ExchangeMonitorProvider(client)
    calls = []

    async def _fake_handshake(proxy_url=None):
        calls.append(proxy_url)
        if proxy_url is None:
            raise direct_exc
        return {"success": True, "data": [{"id": "ve-em", "rate": "50,0"}], "settings": {}}

    provider._run_csrf_handshake = AsyncMock(side_effect=_fake_handshake)

    result = await provider.fetch_payload()
    assert result["success"] is True
    assert calls == [None, _SECRET_PROXY]


@pytest.mark.asyncio
async def test_exchange_monitor_fallback_skips_proxy_on_non_retryable_error(monkeypatch):
    """En modo fallback, un 404 directo no consume el proxy y se propaga."""
    monkeypatch.setenv("SCRAPING_PROXY_ENABLED", "true")
    monkeypatch.setenv("SCRAPING_PROXY_URL", _SECRET_PROXY)
    monkeypatch.setenv("SCRAPING_PROXY_MODE", "fallback")

    client = HttpClient()
    provider = ExchangeMonitorProvider(client)
    calls = []

    async def _fake_handshake(proxy_url=None):
        calls.append(proxy_url)
        req = httpx.Request("GET", "https://exchangemonitor.test")
        raise httpx.HTTPStatusError("404", request=req, response=httpx.Response(404, request=req))

    provider._run_csrf_handshake = AsyncMock(side_effect=_fake_handshake)

    with pytest.raises(httpx.HTTPStatusError):
        await provider.fetch_payload()

    assert calls == [None]


@pytest.mark.asyncio
async def test_exchange_monitor_sends_browser_headers_on_ephemeral_client(monkeypatch):
    """El cliente efímero de Exchange Monitor envía User-Agent, Accept y Accept-Language."""
    monkeypatch.delenv("SCRAPING_PROXY_ENABLED", raising=False)

    recorded = []
    html_page = b'<html><head><meta name="csrf-token" content="tok123"></head></html>'
    json_payload = {"success": True, "data": [{"id": "ve-em", "rate": "50,0"}], "settings": {}}

    def _direct_behavior(method, url):
        req = httpx.Request(method, url)
        if method == "GET":
            return httpx.Response(200, content=html_page, request=req)
        return httpx.Response(200, json=json_payload, request=req)

    client = HttpClient()
    provider = ExchangeMonitorProvider(client)
    with patch(
        "api.providers.exchange_monitor.httpx.AsyncClient",
        _make_fake_async_client(recorded, direct_behavior=_direct_behavior),
    ):
        payload = await provider.fetch_payload()

    assert payload["success"] is True
    assert len(recorded) == 1
    assert recorded[0]["headers"] == {
        "User-Agent": c.EM_USER_AGENT,
        "Accept": c.EM_PAGE_ACCEPT,
        "Accept-Language": c.EM_ACCEPT_LANGUAGE,
    }
