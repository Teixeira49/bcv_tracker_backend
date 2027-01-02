"""Tests unitarios del Provider Pattern y registro de proveedores (issue #146)."""
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from api.core.errors.exceptions import (
    SourceEmptyError,
    SourceParsingError,
    SourceUnavailableError,
)
from api.schemas.market_request import MarketName
from api.providers import (
    AirtmProvider,
    BaseRateProvider,
    BcvProvider,
    BinanceProvider,
    BitgetProvider,
    BybitProvider,
    DolarApiProvider,
    ExchangeMonitorProvider,
    OkxProvider,
    ProviderMetadata,
    ProviderRegistry,
    YadioProvider,
    build_default_registry,
)
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c


BCV_FIXTURE = (Path(__file__).parent / "fixtures" / "bcv_rates.html").read_bytes()


# --------------------------------------------------------------------------- #
#  Registro y metadata
# --------------------------------------------------------------------------- #
def test_default_registry_contains_all_nine_venezuela_providers():
    registry = build_default_registry()

    assert set(registry.markets()) == set(MarketName)
    assert len(registry.all()) == 9
    assert len(registry.by_country("ve")) == 9
    assert registry.platform_images() == DollarService.PLATFORM_IMAGES


def test_registry_metadata_flags_and_country_filtering():
    registry = build_default_registry()

    assert registry[MarketName.BCV].metadata.has_source_date is True
    assert registry[MarketName.BCV].metadata.supports_dollar_only is True
    assert registry[MarketName.EXCHANGE_MONITOR].metadata.has_source_date is True
    assert registry[MarketName.YADIO].metadata.supports_dollar_only is True
    assert registry[MarketName.BINANCE].metadata.has_source_date is False
    assert MarketName.BINANCE in registry

    class DummyColombiaProvider(BaseRateProvider):
        metadata = ProviderMetadata(
            market=MarketName.DOLARAPI,
            platform_name="DolarColombia",
            logo_url="https://example.com/co.png",
            country_code="CO",
        )

        async def fetch_raw(self):
            return []

    custom_registry = ProviderRegistry([DummyColombiaProvider()])
    assert len(custom_registry.by_country("CO")) == 1
    assert custom_registry.by_country("VE") == []
    with pytest.raises(KeyError):
        custom_registry.get(MarketName.BCV)


@pytest.mark.asyncio
async def test_service_client_replacement_is_reflected_by_providers():
    """Reemplazar ``service.client`` tras instanciar redirige las llamadas de los proveedores."""
    service = DollarService()
    mock_client = MagicMock()
    mock_client.get = AsyncMock(return_value={"rate": 512.0})
    service.client = mock_client

    result = await service.getDollarByYadio()
    assert result["value"] == 512.0
    mock_client.get.assert_awaited_once()


@pytest.mark.asyncio
async def test_base_provider_fetch_dollar_raises_not_implemented_by_default():
    provider = BinanceProvider()
    with pytest.raises(NotImplementedError):
        await provider.fetch_dollar()


# --------------------------------------------------------------------------- #
#  Proveedores individuales
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_bcv_provider_standalone_passes_verify_flag_and_parses_html():
    mock_client = MagicMock()
    mock_client.get_content = AsyncMock(return_value=BCV_FIXTURE)
    provider = BcvProvider(client=mock_client)

    raw = await provider.fetch_raw()
    dollar = await provider.fetch_dollar()

    assert raw["date"] == "2026-07-24T00:00:00-04:00"
    assert len(raw["currencies"]) == 5
    assert dollar.code == "USD"
    for call in mock_client.get_content.await_args_list:
        assert call.kwargs["verify"] is c.BCV_VERIFY_TLS


@pytest.mark.asyncio
async def test_bcv_provider_incomplete_html_raises_source_parsing_error():
    mock_client = MagicMock()
    mock_client.get_content = AsyncMock(
        return_value=b'<div id="dolar"><span>USD</span></div>'
    )
    provider = BcvProvider(client=mock_client)

    with pytest.raises(SourceParsingError):
        await provider.fetch_dollar()


@pytest.mark.asyncio
async def test_yadio_provider_maps_exrates_and_dollar():
    mock_client = MagicMock()
    mock_client.get = AsyncMock(
        side_effect=[
            {"VES": {"VES": 1.0, "USD": 0.002, "EUR": 0.001}, "BTC": 50000000.0},
            {"rate": 505.5},
        ]
    )
    provider = YadioProvider(client=mock_client)

    currencies = await provider.fetch_raw()
    dollar = await provider.fetch_dollar()

    by_code = {cur.code: cur.value for cur in currencies}
    assert by_code == {"USD": 500.0, "EUR": 1000.0, "BTC": 50000000.0}
    assert dollar.value == 505.5


@pytest.mark.asyncio
async def test_binance_provider_empty_offers_raises_source_empty():
    mock_client = MagicMock()
    mock_client.post = AsyncMock(return_value={"data": []})
    provider = BinanceProvider(client=mock_client)

    with pytest.raises(SourceEmptyError):
        await provider.fetch_pair(client=None, asset="USDT", trade_type="Buy")


@pytest.mark.asyncio
async def test_bybit_and_okx_providers_degrade_empty_pairs_gracefully():
    bybit_client = MagicMock()
    bybit_client.acquire.return_value.__aenter__ = AsyncMock(return_value=None)
    bybit_client.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    bybit_client.post = AsyncMock(
        side_effect=[
            {"result": {"items": [{"price": "800.0"}]}},
            {"result": {"items": []}},  # par vacío omitido
            {"result": {"items": [{"price": "810.0"}]}},
            {"result": {"items": []}},  # par vacío omitido
        ]
    )
    bybit_provider = BybitProvider(client=bybit_client)
    bybit_res = await bybit_provider.fetch_raw()
    assert len(bybit_res) == 2

    okx_client = MagicMock()
    okx_client.acquire.return_value.__aenter__ = AsyncMock(return_value=None)
    okx_client.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    okx_client.get = AsyncMock(
        side_effect=[
            {"data": {"sell": [{"price": str(100 + i)} for i in range(20)]}},
            {"data": {"sell": []}},
            {"data": {"buy": [{"price": "99.0"}]}},
            {"data": {"buy": []}},
        ]
    )
    okx_provider = OkxProvider(client=okx_client)
    okx_res = await okx_provider.fetch_raw()
    assert len(okx_res) == 2
    # Respeta el recorte PAGE_LIMIT=10 -> promedio de 100..109 = 104.5
    assert okx_res[0].value == 104.5


@pytest.mark.asyncio
async def test_bitget_provider_retries_429_sequentially():
    req = httpx.Request("POST", "https://www.bitget.com/v1/p2p/pub/adv/queryAdvList")
    resp_429 = httpx.Response(429, request=req, headers={"Retry-After": "0"})
    err_429 = httpx.HTTPStatusError("429 Too Many Requests", request=req, response=resp_429)

    mock_client = MagicMock()
    mock_client.acquire.return_value.__aenter__ = AsyncMock(return_value=None)
    mock_client.acquire.return_value.__aexit__ = AsyncMock(return_value=False)
    mock_client.post = AsyncMock(
        side_effect=[
            err_429,
            {"data": {"dataList": [{"price": "850.0"}]}},
            {"data": {"dataList": []}},
            {"data": {"dataList": [{"price": "840.0"}]}},
            {"data": {"dataList": []}},
        ]
    )
    provider = BitgetProvider(client=mock_client)
    currencies = await provider.fetch_raw()

    assert [cur.value for cur in currencies] == [850.0, 840.0]
    assert mock_client.post.await_count == 5


@pytest.mark.asyncio
async def test_bitget_provider_raises_on_persistent_429():
    req = httpx.Request("POST", "https://www.bitget.com/v1/p2p/pub/adv/queryAdvList")
    resp_429 = httpx.Response(429, request=req, headers={"Retry-After": "0"})
    err_429 = httpx.HTTPStatusError("429 Too Many Requests", request=req, response=resp_429)

    mock_client = MagicMock()
    mock_client.post = AsyncMock(side_effect=err_429)
    provider = BitgetProvider(client=mock_client)

    with pytest.raises(SourceUnavailableError):
        await provider.fetch_pair(client=None, asset="USDT", trade_type="Buy")


@pytest.mark.asyncio
async def test_airtm_and_dolarapi_providers_standalone():
    airtm_client = MagicMock()
    airtm_client.get = AsyncMock(
        return_value={"data": {"VeS/UsD": {"addValue": 910.0, "withdrawValue": 890.0}}}
    )
    airtm_res = await AirtmProvider(client=airtm_client).fetch_raw()
    assert [(cur.variant, cur.value) for cur in airtm_res] == [
        (c.VARIANT_BUY, 910.0),
        (c.VARIANT_SELL, 890.0),
    ]

    dolarapi_client = MagicMock()
    dolarapi_client.get = AsyncMock(
        return_value=[
            {"moneda": "USD", "fuente": "oficial", "compra": 700.0, "venta": 720.0, "promedio": None},
            {"moneda": "USD", "fuente": "paralelo", "promedio": 860.0},
        ]
    )
    dolarapi_res = await DolarApiProvider(client=dolarapi_client).fetch_raw()
    assert [(cur.variant, cur.market_type, cur.value) for cur in dolarapi_res] == [
        (c.VARIANT_NA, c.MARKET_TYPE_OFFICIAL, 710.0),
        (c.VARIANT_NA, c.MARKET_TYPE_PARALLEL, 860.0),
    ]


@pytest.mark.asyncio
async def test_exchange_monitor_provider_uses_ephemeral_httpx_client_through_self_client():
    html = b'<html><head><meta name="csrf-token" content="tok-123"></head></html>'
    payload = {
        "success": True,
        "settings": {"date": "2026-12-28 00:00:00"},
        "data": [
            {"id": "ve-em", "name": "EM", "name_large": "Exchange Monitor", "rate": "800,50"},
            {"id": "ve-md", "name": "MD", "name_large": None, "rate": "820,00"},
            {"id": "ve-average", "name": "Prom", "name_large": None, "rate": "810,25"},
        ],
    }
    captured_clients = []

    async def fake_get_content(url, **kwargs):
        captured_clients.append(("get", kwargs.get("client")))
        return html

    async def fake_post(url, data=None, headers=None, client=None):
        captured_clients.append(("post", client, headers))
        return payload

    mock_client = MagicMock()
    mock_client.get_content = fake_get_content
    mock_client.post = fake_post

    provider = ExchangeMonitorProvider(client=mock_client)
    raw = await provider.fetch_raw()
    all_rates = await provider.fetch_all()

    assert [(cur.code, cur.variant) for cur in raw["currencies"]] == [
        ("USD", c.VARIANT_NA),
        ("USD", c.VARIANT_AVERAGE),
    ]
    assert [(cur.code, cur.variant) for cur in all_rates["currencies"]] == [
        ("USD", c.VARIANT_NA),
        ("md", c.VARIANT_NA),
        ("USD", c.VARIANT_AVERAGE),
    ]
    assert isinstance(captured_clients[0][1], httpx.AsyncClient)
    assert captured_clients[0][1] is captured_clients[1][1]
    assert captured_clients[1][2]["X-CSRF-Token"] == "tok-123"
    # El cliente efímero debe quedar cerrado al salir de fetch_payload().
    assert captured_clients[0][1].is_closed is True


@pytest.mark.asyncio
async def test_dollar_service_uses_injected_registry_for_extensibility():
    class CustomBcvProvider(BcvProvider):
        async def fetch_raw(self):
            return {"date": "2026-12-28", "currencies": [self.create_currency("USD", "Dolar", 999.0)]}

    custom_registry = build_default_registry()
    custom_registry.register(CustomBcvProvider())
    service = DollarService(registry=custom_registry)

    raw = await service._raw_fetcher_for(MarketName.BCV)()
    assert raw["date"] == "2026-12-28"
    assert raw["currencies"][0].value == 999.0
    assert json.dumps([service.serialize_with_image(raw["currencies"][0])])
