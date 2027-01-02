"""Proveedor de tasas agregadas del dólar desde DolarAPI (ve.dolarapi.com)."""
from typing import Any, Dict, List

from api.core.errors.exceptions import SourceEmptyError
from api.models.bd_currency import Currency
from api.schemas.market_request import MarketName
from api.core.config.config import get_settings
from api.providers.base import BaseRateProvider, ProviderMetadata
from api.utils.constants.constants import Constants as c

_MARKET_TYPE_BY_FUENTE: Dict[str, str] = {
    "oficial": c.MARKET_TYPE_OFFICIAL,
    "paralelo": c.MARKET_TYPE_PARALLEL,
}


class DolarApiProvider(BaseRateProvider):
    """Consulta DolarAPI con fallback a ``compra``/``venta`` y ``market_type`` explícito."""

    metadata = ProviderMetadata(
        market=MarketName.DOLARAPI,
        platform_name=c.DOLARAPI_NAME,
        logo_url=c.DOLARAPI_LOGO_URL,
        country_code=c.DEFAULT_COUNTRY_CODE,
        default_market_type=c.MARKET_TYPE_NA,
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
            code = str(entry.get("moneda") or "USD").strip().upper() or "USD"
            clean_name = c.CANONICAL_CURRENCY_NAMES.get(
                code, str(entry.get("nombre") or code).strip()
            )
            fuente = str(entry.get("fuente") or c.EMPTY_STRING).strip().lower()
            market_type = _MARKET_TYPE_BY_FUENTE.get(fuente, c.MARKET_TYPE_NA)
            currencies.append(
                self.create_currency(
                    code,
                    clean_name,
                    float(value),
                    variant=c.VARIANT_NA,
                    market_type=market_type,
                )
            )
        if not currencies:
            raise SourceEmptyError(c.DOLARAPI_NAME)
        return currencies

    async def fetch_raw(self) -> List[Currency]:
        """Obtiene las tasas oficial/paralelo de DolarAPI como lista de ``Currency``."""
        with self.source_guard():
            url = f"{get_settings().MARKET_DATA_PROVIDER_H_URL}/v1/dolares"
            response = await self.client.get(url)
            return self.parse_response(response)
