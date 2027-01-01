"""Proveedor de tasas P2P de Bitget con peticiones secuenciales y reintento ante 429."""
import asyncio
import json
from typing import Any, Awaitable, Callable, Dict, List, Optional

import httpx

from api.core.errors.exceptions import SourceEmptyError, SourceUnavailableError
from api.models.bd_currency import Currency
from api.schemas.market_request import MarketName
from api.providers.base import (
    CRYPTO_P2P_PAIRS,
    VARIANT_BY_TRADE_TYPE,
    BaseRateProvider,
    ProviderMetadata,
)
from api.core.config.config import get_settings
from api.utils.constants.constants import Constants as c


class BitgetProvider(BaseRateProvider):
    """Consulta el P2P de Bitget en serie con backoff exponencial ante HTTP 429."""

    metadata = ProviderMetadata(
        market=MarketName.BITGET,
        platform_name=c.BITGET_NAME,
        logo_url=c.BITGET_LOGO_URL,
        country_code=c.DEFAULT_COUNTRY_CODE,
        default_market_type=c.MARKET_TYPE_PARALLEL,
        has_source_date=False,
    )

    async def post_with_retry(
        self,
        data_payload: Dict[str, Any],
        headers: Dict[str, str],
        client: Optional[httpx.AsyncClient],
    ) -> Dict[str, Any]:
        """POST al P2P de Bitget reintentando ante HTTP 429 respetando ``Retry-After``."""
        for attempt in range(c.BITGET_MAX_RETRIES + 1):
            try:
                return await self.client.post(
                    f"{get_settings().MARKET_DATA_PROVIDER_G_URL}/v1/p2p/pub/adv/queryAdvList",
                    data=json.dumps(data_payload),
                    headers=headers,
                    client=client,
                )
            except httpx.HTTPStatusError as exc:
                is_429 = exc.response.status_code == c.HTTP_TOO_MANY_REQUESTS
                if not is_429 or attempt == c.BITGET_MAX_RETRIES:
                    raise
                retry_after = exc.response.headers.get("Retry-After")
                try:
                    delay = (
                        float(retry_after)
                        if retry_after
                        else c.BITGET_RETRY_BACKOFF * (2 ** attempt)
                    )
                except (TypeError, ValueError):
                    delay = c.BITGET_RETRY_BACKOFF * (2 ** attempt)
                await asyncio.sleep(delay)
        raise SourceUnavailableError(c.BITGET_NAME, detail="reintentos agotados")

    async def fetch_pair(
        self,
        client: Optional[httpx.AsyncClient],
        asset: str = "USDT",
        fiat: str = "VES",
        trade_type: str = "Buy",
    ) -> Currency:
        """Obtiene el precio promedio de un par en el mercado P2P de Bitget."""
        side = 1 if trade_type == "Buy" else 2
        data_payload = {
            "side": side,
            "pageNo": 1,
            "pageSize": c.PAGE_LIMIT,
            "coinCode": asset,
            "fiatCode": fiat,
        }
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Content-Type": "application/json",
        }
        with self.source_guard():
            response = await self.post_with_retry(data_payload, headers, client)
            items = (response.get("data") or {}).get("dataList") or []
            prices = [float(item["price"]) for item in items]
            if not prices:
                raise SourceEmptyError(c.BITGET_NAME)
            average = sum(prices) / len(prices)

            clean_asset = asset.strip().upper()
            clean_name = c.CANONICAL_CURRENCY_NAMES.get(clean_asset, clean_asset)
            return self.create_currency(
                clean_asset,
                clean_name,
                average,
                variant=VARIANT_BY_TRADE_TYPE[trade_type],
                market_type=c.MARKET_TYPE_PARALLEL,
            )

    async def fetch_raw(
        self,
        pair_fetcher: Optional[Callable[..., Awaitable[Currency]]] = None,
    ) -> List[Currency]:
        """Obtiene USDT/USDC Buy/Sell en serie omitiendo pares sin ofertas."""
        fetcher = pair_fetcher or self.fetch_pair
        with self.source_guard():
            currencies: List[Currency] = []
            async with self.client.acquire() as client:
                for asset, trade_type in CRYPTO_P2P_PAIRS:
                    try:
                        currencies.append(await fetcher(client, asset, "VES", trade_type))
                    except SourceEmptyError:
                        continue

            if not currencies:
                raise SourceEmptyError(c.BITGET_NAME)
            return currencies
