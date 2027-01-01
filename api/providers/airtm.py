"""Proveedor de tasas USD/VES de Airtm (rates.airtm.io)."""
from typing import Any, List

from api.core.errors.exceptions import SourceEmptyError
from api.models.bd_currency import Currency
from api.schemas.market_request import MarketName
from api.core.config.config import get_settings
from api.providers.base import BaseRateProvider, ProviderMetadata
from api.utils.constants.constants import Constants as c


class AirtmProvider(BaseRateProvider):
    """Consulta el endpoint público de Airtm con búsqueda insensible a mayúsculas."""

    metadata = ProviderMetadata(
        market=MarketName.AIRTM,
        platform_name=c.AIRTM_NAME,
        logo_url=c.AIRTM_LOGO_URL,
        country_code=c.DEFAULT_COUNTRY_CODE,
        default_market_type=c.MARKET_TYPE_PARALLEL,
        has_source_date=False,
    )

    def parse_response(self, response: Any) -> List[Currency]:
        """Extrae las tasas Buy (``addValue``) y Sell (``withdrawValue``) del par ``ves/usd``."""
        data = (response or {}).get("data") or {}
        pair = next(
            (val for key, val in data.items() if key.lower() == "ves/usd"),
            None,
        ) or {}
        buy, sell = pair.get("addValue"), pair.get("withdrawValue")
        if buy is None or sell is None:
            raise SourceEmptyError(c.AIRTM_NAME)
        usd_name = c.CANONICAL_CURRENCY_NAMES["USD"]
        return [
            self.create_currency(
                "USD",
                usd_name,
                float(buy),
                variant=c.VARIANT_BUY,
                market_type=c.MARKET_TYPE_PARALLEL,
            ),
            self.create_currency(
                "USD",
                usd_name,
                float(sell),
                variant=c.VARIANT_SELL,
                market_type=c.MARKET_TYPE_PARALLEL,
            ),
        ]

    async def fetch_raw(self) -> List[Currency]:
        """Obtiene las tasas USD/VES de Airtm como lista de ``Currency``."""
        with self.source_guard():
            url = f"{get_settings().MARKET_DATA_PROVIDER_D_URL}/"
            response = await self.client.get(url)
            return self.parse_response(response)
