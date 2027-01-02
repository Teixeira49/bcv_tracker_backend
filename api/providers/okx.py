"""Proveedor de tasas P2P de OKX con recorte PAGE_LIMIT y degradación por par."""
import asyncio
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


class OkxProvider(BaseRateProvider):
    """Consulta el C2C de OKX tomando las mejores ``PAGE_LIMIT`` ofertas."""

    metadata = ProviderMetadata(
        market=MarketName.OKX,
        platform_name=c.OKX_NAME,
        logo_url=c.OKX_LOGO_URL,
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
        """Obtiene el precio promedio de un par en el mercado P2P de OKX."""
        side = "sell" if trade_type == "Buy" else "buy"
        params = {
            "quoteCurrency": fiat,
            "baseCurrency": asset,
            "side": side,
            "paymentMethod": "all",
            "userType": "all",
            "receivingAds": "false",
        }
        headers = {"User-Agent": "Mozilla/5.0"}
        with self.source_guard():
            response = await self.client.get(
                f"{get_settings().MARKET_DATA_PROVIDER_E_URL}/v3/c2c/tradingOrders/books",
                params=params,
                headers=headers,
                client=client,
            )
            offers = (response.get("data") or {}).get(side) or []
            prices = [float(offer["price"]) for offer in offers[: c.PAGE_LIMIT]]
            if not prices:
                raise SourceEmptyError(c.OKX_NAME)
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
                raise SourceEmptyError(c.OKX_NAME)
            return currencies
