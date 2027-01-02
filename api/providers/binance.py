"""Proveedor de tasas P2P de Binance (USDT/USDC Buy/Sell)."""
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


class BinanceProvider(BaseRateProvider):
    """Consulta el libro P2P de Binance en paralelo para USDT y USDC."""

    metadata = ProviderMetadata(
        market=MarketName.BINANCE,
        platform_name=c.BINANCE_NAME,
        logo_url=c.BINANCE_LOGO_URL,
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
        """Obtiene el precio promedio de un par en el mercado P2P de Binance."""
        data_payload = {
            "asset": asset,
            "fiat": fiat,
            "page": 1,
            "rows": c.PAGE_LIMIT,
            "payTypes": [],
            "tradeType": trade_type,
            "publisherType": None,
        }
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Content-Type": "application/json",
        }
        with self.source_guard():
            response = await self.client.post(
                f"{get_settings().MARKET_DATA_PROVIDER_A_URL}/bapi/c2c/v2/friendly/c2c/adv/search",
                data=json.dumps(data_payload),
                headers=headers,
                client=client,
            )
            advisors = response.get("data") or []
            prices = [float(advisor["adv"]["price"]) for advisor in advisors]
            if not prices:
                raise SourceEmptyError(c.BINANCE_NAME)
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
        """Obtiene las 4 tasas de Binance (USDT/USDC Buy/Sell) en paralelo."""
        fetcher = pair_fetcher or self.fetch_pair
        with self.source_guard():
            async with self.client.acquire() as client:
                tasks = [
                    fetcher(client, asset, "VES", trade_type)
                    for asset, trade_type in CRYPTO_P2P_PAIRS
                ]
                results = await asyncio.gather(*tasks)
                return list(results)
