"""Proveedor de tasas oficiales del Banco Central de Venezuela (BCV)."""
import asyncio
from typing import List, Optional

from bs4 import BeautifulSoup

from api.core.errors.exceptions import SourceParsingError
from api.models.bd_currency import Currency
from api.models.market_request import MarketName
from api.providers.base import BaseRateProvider, ProviderMetadata, RawDatedRates
from api.services.dollar_endpoints import DollarEndpoints as endpoints
from api.utils.constants.constants import Constants as c
from api.utils.constants.scrapping_tags import ScrappingTags as tag


class BcvProvider(BaseRateProvider):
    """Scraper oficial del portal BCV usando ``lxml`` fuera del event loop."""

    metadata = ProviderMetadata(
        market=MarketName.BCV,
        platform_name=c.BCV_NAME,
        logo_url=c.BCV_LOGO_URL,
        country_code="VE",
        has_source_date=True,
        supports_dollar_only=True,
    )

    def parse_dollar_html(self, content: bytes) -> Currency:
        """Parsea el bloque USD del HTML del BCV (síncrono; se invoca vía ``to_thread``)."""
        soup = BeautifulSoup(content, c.F_HTML)
        soup_target = soup.find_all(id=tag.ID_DOLAR)
        item = soup_target[0]
        get_code, get_currency, get_name = (
            item.find(tag.CLASS_CODE),
            item.find(tag.CLASS_NAME),
            item.attrs.get(tag.KEY_NAME),
        )
        if get_code is None or get_currency is None:
            raise SourceParsingError(c.BCV_NAME, detail="estructura del dólar ausente en el HTML")
        return self.create_currency(
            get_code.text,
            str(get_name or c.EMPTY_STRING),
            self.helper.formatCuValue(get_currency.text),
        )

    def parse_all_html(self, content: bytes) -> RawDatedRates:
        """Parsea fecha y todas las divisas del HTML del BCV (síncrono; vía ``to_thread``)."""
        soup = BeautifulSoup(content, c.F_HTML)
        date_elements = soup.find_all(class_=tag.CLASS_DATE)
        raw_date = date_elements[0].attrs.get(tag.KEY_DATE) if date_elements else None
        date_str: Optional[str] = raw_date if isinstance(raw_date, str) else None

        elements: List[Currency] = []
        currencies_soup = soup.find_all(class_=tag.CLASS_CURRENCY)
        for item in currencies_soup:
            get_code, get_currency, get_name = (
                item.find(tag.CLASS_CODE),
                item.find(tag.CLASS_NAME),
                item.attrs.get(tag.KEY_NAME),
            )
            if get_code is None or get_currency is None:
                raise SourceParsingError(c.BCV_NAME, detail="estructura de divisa incompleta en el HTML")
            elements.append(
                self.create_currency(
                    get_code.text,
                    str(get_name or c.EMPTY_STRING),
                    self.helper.formatCuValue(get_currency.text),
                )
            )
        return {"date": date_str, "currencies": elements}

    async def fetch_dollar(self) -> Currency:
        """Obtiene por scraping únicamente la tasa oficial del dólar (USD) del BCV."""
        with self.source_guard():
            content = await self.client.get_content(endpoints.OFF_MKT, verify=c.BCV_VERIFY_TLS)
            return await asyncio.to_thread(self.parse_dollar_html, content)

    async def fetch_raw(self) -> RawDatedRates:
        """Obtiene la fecha de vigencia y todas las divisas oficiales del BCV."""
        with self.source_guard():
            content = await self.client.get_content(endpoints.OFF_MKT, verify=c.BCV_VERIFY_TLS)
            return await asyncio.to_thread(self.parse_all_html, content)
