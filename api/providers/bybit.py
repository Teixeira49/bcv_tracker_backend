"""Proveedor de tasas P2P de Bybit con degradación elegante por par."""
import asyncio
import json
from typing import Awaitable, Callable, List, Optional

import httpx

from api.core.errors.exceptions import SourceEmptyError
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


class BybitProvider(BaseRateProvider):
    """Consulta el P2P de Bybit omitiendo pares sin liquidez salvo fallo total."""

    metadata = ProviderMetadata(
        market=MarketName.BYBIT,
        platform_name=c.BYBIT_NAME,
        logo_url=c.BYBIT_LOGO_URL,
        country_code=c.DEFAULT_COUNTRY_CODE,
        default_market_type=c.MARKET_TYPE_PARALLEL,
        has_source_date=False,
    )

    async def fetch_pair(
        self,
        client: Optional[httpx.AsyncClient],
        asset: str = "USDT",
        fiat: str = "VES",
        trade_type: str = "Buy",
    ) -> Currency:
        """Obtiene el precio promedio de un par en el mercado P2P de Bybit."""
        side = "1" if trade_type == "Buy" else "0"
        data_payload = {
            "tokenId": asset,
            "currencyId": fiat,
            "payment": [],
            "side": side,
            "size": str(c.PAGE_LIMIT),
            "page": "1",
            "amount": "",
        }
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Content-Type": "application/json",
        }
        with self.source_guard():
            response = await self.client.post(
                f"{get_settings().MARKET_DATA_PROVIDER_C_URL}/fiat/otc/item/online",
                data=json.dumps(data_payload),
                headers=headers,
                client=client,
            )
            items = (response.get("result") or {}).get("items") or []
            prices = [float(item["price"]) for item in items]
            if not prices:
                raise SourceEmptyError(c.BYBIT_NAME)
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
        """Obtiene USDT/USDC Buy/Sell omitiendo pares vacíos (degradación elegante)."""
        fetcher = pair_fetcher or self.fetch_pair
        with self.source_guard():
            async with self.client.acquire() as client:
                tasks = [
                    fetcher(client, asset, "VES", trade_type)
                    for asset, trade_type in CRYPTO_P2P_PAIRS
                ]
                results = await asyncio.gather(*tasks, return_exceptions=True)

            currencies: List[Currency] = []
            for res in results:
                if isinstance(res, SourceEmptyError):
                    continue
                if isinstance(res, BaseException):
                    raise res
                currencies.append(res)

            if not currencies:
                raise SourceEmptyError(c.BYBIT_NAME)
            return currencies
