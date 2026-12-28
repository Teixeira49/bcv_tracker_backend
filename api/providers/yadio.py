"""Proveedor de tasas paralelas de Yadio.io."""
from typing import List

from api.models.bd_currency import Currency
from api.models.market_request import MarketName
from api.providers.base import BaseRateProvider, ProviderMetadata
from api.services.dollar_endpoints import DollarEndpoints as endpoints
from api.utils.constants.constants import Constants as c


class YadioProvider(BaseRateProvider):
    """Cliente de la API pública de Yadio.io para USD, EUR y BTC en VES."""

    metadata = ProviderMetadata(
        market=MarketName.YADIO,
        platform_name=c.YADIO_NAME,
        logo_url=c.YADIO_LOGO_URL,
        country_code="VE",
        has_source_date=False,
        supports_dollar_only=True,
    )

    async def fetch_dollar(self) -> Currency:
        """Obtiene solo la tasa del dólar paralelo (USD/VES) desde Yadio.io."""
        with self.source_guard():
            response = await self.client.get(endpoints.getParMktRate("VES", "USD"))
            return self.create_currency("USD", "Dolar", response["rate"])

    async def fetch_raw(self) -> List[Currency]:
        """Obtiene las tasas USD, EUR y BTC en VES desde Yadio.io."""
        with self.source_guard():
            response = await self.client.get(endpoints.getParMktExRate("VES"))
            return [
                self.create_currency("USD", "Dolar", response["VES"]["VES"] / response["VES"]["USD"]),
                self.create_currency("EUR", "Euro", response["VES"]["VES"] / response["VES"]["EUR"]),
                self.create_currency("BTC", "Bitcoin", response["BTC"]),
            ]
