"""Proveedor de tasas oficiales del Banco Central de Venezuela (BCV)."""
import asyncio
from typing import List, Optional

from bs4 import BeautifulSoup

from api.core.errors.exceptions import SourceParsingError
from api.models.bd_currency import Currency
from api.schemas.market_request import MarketName
from api.core.config.config import get_settings
from api.providers.base import BaseRateProvider, ProviderMetadata, RawDatedRates
from api.utils.constants.constants import Constants as c
from api.utils.constants.scrapping_tags import ScrappingTags as tag


class BcvProvider(BaseRateProvider):
    """Scraper oficial del portal BCV usando ``lxml`` fuera del event loop."""

    metadata = ProviderMetadata(
        market=MarketName.BCV,
        platform_name=c.BCV_NAME,
        logo_url=c.BCV_LOGO_URL,
        country_code=c.DEFAULT_COUNTRY_CODE,
        default_market_type=c.MARKET_TYPE_OFFICIAL,
        has_source_date=True,
        supports_dollar_only=True,
    )

    @staticmethod
    def _clean_name(code: str, raw_name: object) -> str:
        clean_code = code.strip().upper()
        if clean_code in c.CANONICAL_CURRENCY_NAMES:
            return c.CANONICAL_CURRENCY_NAMES[clean_code]
        return str(raw_name or c.EMPTY_STRING).strip().capitalize()

    @staticmethod
    def _extract_date(soup: BeautifulSoup) -> Optional[str]:
        date_elements = soup.find_all(class_=tag.CLASS_DATE)
        raw_date = date_elements[0].attrs.get(tag.KEY_DATE) if date_elements else None
        return raw_date if isinstance(raw_date, str) else None

    def parse_dollar_html(self, content: bytes) -> Currency:
        """Parsea el bloque USD del HTML del BCV (síncrono; se invoca vía ``to_thread``)."""
        soup = BeautifulSoup(content, c.F_HTML)
        date_str = self._extract_date(soup)
        soup_target = soup.find_all(id=tag.ID_DOLAR)
        item = soup_target[0]
        get_code, get_currency, get_name = (
            item.find(tag.CLASS_CODE),
            item.find(tag.CLASS_NAME),
            item.attrs.get(tag.KEY_NAME),
        )
        if get_code is None or get_currency is None:
            raise SourceParsingError(c.BCV_NAME, detail="estructura del dólar ausente en el HTML")
        code = get_code.text.strip().upper()
        return self.create_currency(
            code,
            self._clean_name(code, get_name),
            self.helper.formatCuValue(get_currency.text),
            variant=c.VARIANT_NA,
            market_type=c.MARKET_TYPE_OFFICIAL,
            source_date=date_str,
        )

    def parse_all_html(self, content: bytes) -> RawDatedRates:
        """Parsea fecha y todas las divisas del HTML del BCV (síncrono; vía ``to_thread``)."""
        soup = BeautifulSoup(content, c.F_HTML)
        date_str = self._extract_date(soup)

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
            code = get_code.text.strip().upper()
            elements.append(
                self.create_currency(
                    code,
                    self._clean_name(code, get_name),
                    self.helper.formatCuValue(get_currency.text),
                    variant=c.VARIANT_NA,
                    market_type=c.MARKET_TYPE_OFFICIAL,
                    source_date=date_str,
                )
            )
        return {"date": date_str, "currencies": elements}

    async def fetch_dollar(self) -> Currency:
        """Obtiene por scraping únicamente la tasa oficial del dólar (USD) del BCV."""
        with self.source_guard():
            content = await self.client.get_content(
                f"{get_settings().OFFICIAL_MARKET_DATA_PROVIDER_URL}/",
                verify=c.BCV_VERIFY_TLS,
                use_proxy=True,
            )
            return await asyncio.to_thread(self.parse_dollar_html, content)

    async def fetch_raw(self) -> RawDatedRates:
        """Obtiene la fecha de vigencia y todas las divisas oficiales del BCV."""
        with self.source_guard():
            content = await self.client.get_content(
                f"{get_settings().OFFICIAL_MARKET_DATA_PROVIDER_URL}/",
                verify=c.BCV_VERIFY_TLS,
                use_proxy=True,
            )
            return await asyncio.to_thread(self.parse_all_html, content)
