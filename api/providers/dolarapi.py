"""Proveedor de tasas agregadas del dólar desde DolarAPI (ve.dolarapi.com)."""
from typing import Any, List

from api.core.errors.exceptions import SourceEmptyError
from api.models.bd_currency import Currency
from api.models.market_request import MarketName
from api.providers.base import BaseRateProvider, ProviderMetadata
from api.services.dollar_endpoints import DollarEndpoints as endpoints
from api.utils.constants.constants import Constants as c


class DolarApiProvider(BaseRateProvider):
    """Consulta DolarAPI con fallback a ``compra``/``venta`` y variante dinámica."""

    metadata = ProviderMetadata(
        market=MarketName.DOLARAPI,
        platform_name=c.DOLARAPI_NAME,
        logo_url=c.DOLARAPI_LOGO_URL,
        country_code="VE",
        has_source_date=False,
    )

    def parse_response(self, response: Any) -> List[Currency]:
        """Construye las tasas USD/VES desde la lista de fuentes de DolarAPI."""
        currencies: List[Currency] = []
        for entry in (response or []):
            value = entry.get("promedio")
            if value is None:
                sides = [v for v in (entry.get("compra"), entry.get("venta")) if v is not None]
                value = sum(sides) / len(sides) if sides else None
            if value is None:
                continue
            name = entry.get("fuente") or entry.get("nombre") or "USD"
            variant = (entry.get("fuente") or c.EMPTY_STRING).strip().lower() or c.VARIANT_NA
            currencies.append(
                self.create_currency(
                    entry.get("moneda") or "USD",
                    name,
                    float(value),
                    variant=variant,
                )
            )
        if not currencies:
            raise SourceEmptyError(c.DOLARAPI_NAME)
        return currencies

    async def fetch_raw(self) -> List[Currency]:
        """Obtiene las tasas oficial/paralelo de DolarAPI como lista de ``Currency``."""
        with self.source_guard():
            response = await self.client.get(endpoints.getDolarApiRates())
            return self.parse_response(response)
