"""Proveedor de tasas de Exchange Monitor (scraping híbrido HTML + CSRF + JSON)."""
from typing import Any, Dict, List, Optional

import httpx
from bs4 import BeautifulSoup

from api.core.client.http_client import HttpClient, _scraping_proxy_config
from api.core.errors.exceptions import SourceEmptyError, SourceParsingError
from api.core.logging.logger import get_logger
from api.models.bd_currency import Currency
from api.schemas.market_request import MarketName
from api.core.config.config import get_settings
from api.providers.base import BaseRateProvider, ProviderMetadata, RawDatedRates
from api.utils.constants.constants import Constants as c
from api.utils.constants.scrapping_tags import ScrappingTags as tag

logger = get_logger("providers.exchange_monitor")


class ExchangeMonitorProvider(BaseRateProvider):
    """Scraper híbrido con cliente efímero para aislar la cookie ``PHPSESSID``."""

    metadata = ProviderMetadata(
        market=MarketName.EXCHANGE_MONITOR,
        platform_name=c.EXCHANGE_MONITOR_NAME,
        logo_url=c.EXCHANGE_MONITOR_LOGO_URL,
        country_code=c.DEFAULT_COUNTRY_CODE,
        default_market_type=c.MARKET_TYPE_PARALLEL,
        has_source_date=True,
    )

    @staticmethod
    def _should_retry_via_proxy(exc: BaseException) -> bool:
        """Reintenta vía proxy ante bloqueos HTTP/red y ante challenges o respuestas vacías."""
        if HttpClient.should_retry_via_proxy(exc):
            return True
        return isinstance(exc, (SourceParsingError, SourceEmptyError))

    async def _run_csrf_handshake(self, proxy_url: Optional[str] = None) -> Dict[str, Any]:
        """Ejecuta GET HTML + POST JSON compartiendo ``PHPSESSID`` en un cliente efímero."""
        client_kwargs: Dict[str, Any] = {
            "headers": {
                "User-Agent": c.EM_USER_AGENT,
                "Accept": c.EM_PAGE_ACCEPT,
                "Accept-Language": c.EM_ACCEPT_LANGUAGE,
            },
            "follow_redirects": True,
        }
        if proxy_url:
            client_kwargs["proxy"] = proxy_url
        page_url = f"{get_settings().MARKET_DATA_PROVIDER_F_URL}/dolar-venezuela"
        origin = get_settings().MARKET_DATA_PROVIDER_F_URL or ""
        data_url = f"{get_settings().MARKET_DATA_PROVIDER_F_URL}/data/rates/ve"
        try:
            async with httpx.AsyncClient(**client_kwargs) as ephemeral:
                html = await self.client.get_content(
                    page_url,
                    client=ephemeral,
                )
                soup = BeautifulSoup(html, c.F_HTML)
                meta = soup.find(tag.META_TAG, attrs={tag.KEY_META_NAME: tag.CSRF_META_NAME})
                token = meta.attrs.get(tag.KEY_CONTENT) if meta else None
                if not token:
                    raise SourceParsingError(
                        c.EXCHANGE_MONITOR_NAME,
                        detail="token CSRF ausente en el HTML",
                    )

                headers = {
                    "X-CSRF-Token": str(token),
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": page_url,
                    "Origin": origin,
                    "Accept": c.EM_ACCEPT,
                }
                payload = await self.client.post(
                    data_url,
                    data={c.EM_TIMEZONE_KEY: c.EM_TIMEZONE},
                    headers=headers,
                    client=ephemeral,
                )
        except httpx.RequestError as exc:
            if proxy_url:
                raise httpx.ConnectError(
                    "Fallo de conexión a través del proxy hacia Exchange Monitor"
                ) from exc
            raise

        if not payload.get(c.EM_KEY_SUCCESS) or not payload.get(c.EM_KEY_DATA):
            raise SourceEmptyError(c.EXCHANGE_MONITOR_NAME)
        return payload

    async def fetch_payload(self) -> Dict[str, Any]:
        """Ejecuta el handshake CSRF aplicando proxy opcional solo si está habilitado."""
        # Exchange Monitor usa su propio AsyncClient efímero para aislar la
        # cookie de sesión PHPSESSID entre requests, enrutando igualmente las
        # llamadas a través de ``self.client`` para respetar mocks/timeout/TLS.
        proxy_url, proxy_mode = _scraping_proxy_config()
        if proxy_url and proxy_mode == "always":
            return await self._run_csrf_handshake(proxy_url=proxy_url)

        try:
            return await self._run_csrf_handshake(proxy_url=None)
        except Exception as exc:
            if (
                proxy_url
                and proxy_mode == "fallback"
                and self._should_retry_via_proxy(exc)
            ):
                logger.warning(
                    "Scraping directo de Exchange Monitor falló (%s); reintentando vía proxy configurado.",
                    type(exc).__name__,
                )
                return await self._run_csrf_handshake(proxy_url=proxy_url)
            raise

    def build_currency(
        self,
        item: Dict[str, Any],
        source_date: Optional[str] = None,
    ) -> Currency:
        """Convierte una entrada del JSON de Exchange Monitor en ``Currency`` (Opción A)."""
        raw_id = str(item.get(c.EM_KEY_ID) or c.EMPTY_STRING)
        value = self.helper.formatCuValue(item.get(c.EM_KEY_RATE, "0"))

        if raw_id == c.EM_ID_OWN:
            return self.create_currency(
                "USD",
                c.CANONICAL_CURRENCY_NAMES["USD"],
                value,
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_PARALLEL,
                source_date=source_date,
            )
        if raw_id == c.EM_ID_AVERAGE:
            return self.create_currency(
                "USD",
                c.CANONICAL_CURRENCY_NAMES["USD"],
                value,
                variant=c.VARIANT_AVERAGE,
                market_type=c.MARKET_TYPE_PARALLEL,
                source_date=source_date,
            )

        code = raw_id[len(c.EM_ID_PREFIX) :] if raw_id.startswith(c.EM_ID_PREFIX) else raw_id
        name = str(item.get(c.EM_KEY_NAME_LARGE) or item.get(c.EM_KEY_NAME) or code)
        currency = self.create_currency(
            code,
            name,
            value,
            variant=c.VARIANT_NA,
            market_type=c.MARKET_TYPE_PARALLEL,
            source_date=source_date,
        )
        live_icon = c.EXCHANGE_MONITOR_LIVE_ICON_URLS.get(code.lower())
        if live_icon:
            currency._transient_currency_icon = live_icon
        return currency

    async def fetch_all(self) -> RawDatedRates:
        """Devuelve todas las entradas reportadas en vivo junto con la fecha."""
        with self.source_guard():
            payload = await self.fetch_payload()
            date_str = (payload.get(c.EM_KEY_SETTINGS) or {}).get(c.EM_KEY_DATE)
            currencies: List[Currency] = [
                self.build_currency(item, source_date=date_str)
                for item in payload[c.EM_KEY_DATA]
            ]
            return {"date": date_str, "currencies": currencies}

    async def fetch_raw(self) -> RawDatedRates:
        """Devuelve solo el valor propio (``ve-em``) y el promedio (``ve-average``)."""
        with self.source_guard():
            payload = await self.fetch_payload()
            date_str = (payload.get(c.EM_KEY_SETTINGS) or {}).get(c.EM_KEY_DATE)
            wanted = {c.EM_ID_OWN, c.EM_ID_AVERAGE}
            currencies = [
                self.build_currency(item, source_date=date_str)
                for item in payload[c.EM_KEY_DATA]
                if item.get(c.EM_KEY_ID) in wanted
            ]
            if not currencies:
                raise SourceEmptyError(c.EXCHANGE_MONITOR_NAME)
            return {"date": date_str, "currencies": currencies}
