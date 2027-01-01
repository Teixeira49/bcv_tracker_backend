"""Proveedor de tasas paralelas de Yadio.io."""
from typing import List

from api.models.bd_currency import Currency
from api.schemas.market_request import MarketName
from api.core.config.config import get_settings
from api.providers.base import BaseRateProvider, ProviderMetadata
from api.utils.constants.constants import Constants as c


class YadioProvider(BaseRateProvider):
    """Cliente de la API pública de Yadio.io para USD, EUR y BTC en VES."""

    metadata = ProviderMetadata(
        market=MarketName.YADIO,
        platform_name=c.YADIO_NAME,
        logo_url=c.YADIO_LOGO_URL,
        country_code=c.DEFAULT_COUNTRY_CODE,
        default_market_type=c.MARKET_TYPE_PARALLEL,
        has_source_date=False,
        supports_dollar_only=True,
    )

    async def fetch_dollar(self) -> Currency:
        """Obtiene solo la tasa del dólar paralelo (USD/VES) desde Yadio.io."""
        with self.source_guard():
            response = await self.client.get(
                f"{get_settings().MARKET_DATA_PROVIDER_B_URL}/rate/VES/USD"
            )
            return self.create_currency(
                "USD",
                c.CANONICAL_CURRENCY_NAMES["USD"],
                response["rate"],
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_PARALLEL,
            )

    async def fetch_raw(self) -> List[Currency]:
        """Obtiene las tasas USD, EUR y BTC en VES desde Yadio.io."""
        with self.source_guard():
            response = await self.client.get(
                f"{get_settings().MARKET_DATA_PROVIDER_B_URL}/exrates/VES"
            )
            return [
                self.create_currency(
                    "USD",
                    c.CANONICAL_CURRENCY_NAMES["USD"],
                    response["VES"]["VES"] / response["VES"]["USD"],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_PARALLEL,
                ),
                self.create_currency(
                    "EUR",
                    c.CANONICAL_CURRENCY_NAMES["EUR"],
                    response["VES"]["VES"] / response["VES"]["EUR"],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_PARALLEL,
                ),
                self.create_currency(
                    "BTC",
                    c.CANONICAL_CURRENCY_NAMES["BTC"],
                    response["BTC"],
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_PARALLEL,
                ),
            ]
