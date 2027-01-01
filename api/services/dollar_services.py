"""Orquestador de tasas cambiarias (issue #146: Provider Pattern).

``DollarService`` coordina el registro de proveedores independientes
(``api/providers/``), la caché TTL, la agregación/promediado, la máquina de
estados de ``MarketSelection``, la persistencia en BD y el cálculo de ROC.
"""
import asyncio
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple, Union, cast

import httpx
from sqlalchemy.orm import contains_eager, joinedload

from api.core.cache.ttl_cache import RateCacheStore, live_rate_cache
from api.core.client.http_client import HttpClient
from api.core.errors.exceptions import (
    ExternalSourceError,
    SourceTimeoutError,
    SourceUnavailableError,
)
from api.core.logging.logger import get_logger
from api.models.bd_currency import Currency, CurrencyType, Platform
from api.schemas.market_request import (
    DB_MODES,
    DOLLAR_ONLY_MODES,
    LIVE_MODES,
    PLATFORM_BY_MARKET,
    MarketMode,
    MarketName,
    MarketSelection,
)
from api.providers import (
    AirtmProvider,
    BcvProvider,
    BinanceProvider,
    BitgetProvider,
    BybitProvider,
    DolarApiProvider,
    ExchangeMonitorProvider,
    OkxProvider,
    ProviderRegistry,
    RawDatedRates,
    SerializedDatedRates,
    YadioProvider,
    build_default_registry,
)
from api.core.alerts import dispatch_alert
from api.services import provider_health_service
from api.services.bd_service import (
    SessionLocal,
    save_currencies_to_db,
)
from api.utils.constants.constants import Constants as c
from api.utils.helpers.helper import Helper

# Código del dólar (USD) usado por los modos "solo-dólar".
_USD_CODE = "USD"

logger = get_logger("services.dollar")


class DollarService:
    """Orquestador ligero de proveedores, caché TTL, persistencia y ROC."""

    # Mapa plataforma -> logo de respaldo para objetos transitorios en vivo (sin
    # sesión de BD). Las filas leídas desde BD resuelven el logo directamente
    # desde la relación ``platform_entity.logo_url``.
    PLATFORM_IMAGES = {
        c.BCV_NAME: c.BCV_LOGO_URL,
        c.YADIO_NAME: c.YADIO_LOGO_URL,
        c.BINANCE_NAME: c.BINANCE_LOGO_URL,
        c.BYBIT_NAME: c.BYBIT_LOGO_URL,
        c.OKX_NAME: c.OKX_LOGO_URL,
        c.AIRTM_NAME: c.AIRTM_LOGO_URL,
        c.BITGET_NAME: c.BITGET_LOGO_URL,
        c.DOLARAPI_NAME: c.DOLARAPI_LOGO_URL,
        c.EXCHANGE_MONITOR_NAME: c.EXCHANGE_MONITOR_LOGO_URL,
    }

    def __init__(
        self,
        cache: Optional[RateCacheStore] = None,
        client: Optional[HttpClient] = None,
        registry: Optional[ProviderRegistry] = None,
    ) -> None:
        self.client = client if client is not None else HttpClient()
        self.cache: RateCacheStore = cache if cache is not None else live_rate_cache
        self.helper = Helper()
        self.registry: ProviderRegistry = (
            registry
            if registry is not None
            else build_default_registry(
                client_getter=lambda: self.client,
                helper=self.helper,
                currency_factory=self.createCurrency,
            )
        )

    # ------------------------------------------------------------------
    #  Caché TTL en memoria
    # ------------------------------------------------------------------
    def invalidate_market_cache(self, market: str) -> int:
        """Invalida todas las entradas de caché pertenecientes a ``market``."""
        return self.cache.invalidate_prefix(f"{market}:")

    async def _fetch_p2p_serialized(
        self,
        raw_fetcher: Callable[[], Awaitable[List[Currency]]],
        platform: str,
        averaged: bool = False,
    ) -> List[Dict[str, Any]]:
        currencies = await raw_fetcher()
        if averaged:
            currencies = self.average_by_asset(currencies, platform)
        return [self.serialize_with_image(cur) for cur in currencies]

    async def get_cached_bcv_currencies(self) -> SerializedDatedRates:
        """Devuelve tasas del BCV desde caché TTL o consulta la fuente en MISS."""
        return cast(
            SerializedDatedRates,
            await self.cache.get_or_fetch(
                "bcv:all", c.CACHE_TTL_BCV_SECONDS, self.getCurrenciesByBCV
            ),
        )

    async def get_cached_bcv_dollar(self) -> Dict[str, Any]:
        """Devuelve dólar del BCV desde caché TTL o consulta la fuente en MISS."""
        return cast(
            Dict[str, Any],
            await self.cache.get_or_fetch(
                "bcv:dollar", c.CACHE_TTL_BCV_SECONDS, self.getDollarValueByBCV
            ),
        )

    async def get_cached_yadio_currencies(self) -> List[Dict[str, Any]]:
        """Devuelve tasas de Yadio desde caché TTL o consulta la fuente en MISS."""
        return cast(
            List[Dict[str, Any]],
            await self.cache.get_or_fetch(
                "yadio:all", c.CACHE_TTL_PARALLEL_SECONDS, self.getCurrenciesByYadio
            ),
        )

    async def get_cached_yadio_dollar(self) -> Dict[str, Any]:
        """Devuelve dólar de Yadio desde caché TTL o consulta la fuente en MISS."""
        return cast(
            Dict[str, Any],
            await self.cache.get_or_fetch(
                "yadio:dollar", c.CACHE_TTL_PARALLEL_SECONDS, self.getDollarByYadio
            ),
        )

    async def get_cached_binance_currencies(
        self, averaged: bool = False
    ) -> List[Dict[str, Any]]:
        """Devuelve tasas de Binance P2P desde caché TTL."""
        key = "binance:averaged" if averaged else "binance:all"
        return cast(
            List[Dict[str, Any]],
            await self.cache.get_or_fetch(
                key,
                c.CACHE_TTL_CRYPTO_SECONDS,
                lambda: self._fetch_p2p_serialized(
                    self.get_raw_binance_currencies, c.BINANCE_NAME, averaged
                ),
            ),
        )

    async def get_cached_bybit_currencies(
        self, averaged: bool = False
    ) -> List[Dict[str, Any]]:
        """Devuelve tasas de Bybit P2P desde caché TTL."""
        key = "bybit:averaged" if averaged else "bybit:all"
        return cast(
            List[Dict[str, Any]],
            await self.cache.get_or_fetch(
                key,
                c.CACHE_TTL_CRYPTO_SECONDS,
                lambda: self._fetch_p2p_serialized(
                    self.get_raw_bybit_currencies, c.BYBIT_NAME, averaged
                ),
            ),
        )

    async def get_cached_okx_currencies(
        self, averaged: bool = False
    ) -> List[Dict[str, Any]]:
        """Devuelve tasas de OKX P2P desde caché TTL."""
        key = "okx:averaged" if averaged else "okx:all"
        return cast(
            List[Dict[str, Any]],
            await self.cache.get_or_fetch(
                key,
                c.CACHE_TTL_CRYPTO_SECONDS,
                lambda: self._fetch_p2p_serialized(
                    self.get_raw_okx_currencies, c.OKX_NAME, averaged
                ),
            ),
        )

    async def get_cached_bitget_currencies(
        self, averaged: bool = False
    ) -> List[Dict[str, Any]]:
        """Devuelve tasas de Bitget P2P desde caché TTL."""
        key = "bitget:averaged" if averaged else "bitget:all"
        return cast(
            List[Dict[str, Any]],
            await self.cache.get_or_fetch(
                key,
                c.CACHE_TTL_CRYPTO_SECONDS,
                lambda: self._fetch_p2p_serialized(
                    self.get_raw_bitget_currencies, c.BITGET_NAME, averaged
                ),
            ),
        )

    async def get_cached_dolarapi_currencies(self) -> List[Dict[str, Any]]:
        """Devuelve tasas de DolarAPI desde caché TTL."""
        return cast(
            List[Dict[str, Any]],
            await self.cache.get_or_fetch(
                "dolarapi:all",
                c.CACHE_TTL_AGGREGATOR_SECONDS,
                self.getCurrenciesByDolarApi,
            ),
        )

    async def get_cached_airtm_currencies(
        self, averaged: bool = False
    ) -> List[Dict[str, Any]]:
        """Devuelve tasas de Airtm desde caché TTL."""
        if averaged:
            return cast(
                List[Dict[str, Any]],
                await self.cache.get_or_fetch(
                    "airtm:averaged",
                    c.CACHE_TTL_PARALLEL_SECONDS,
                    lambda: self._fetch_p2p_serialized(
                        self.get_raw_airtm_currencies, c.AIRTM_NAME, True
                    ),
                ),
            )
        return cast(
            List[Dict[str, Any]],
            await self.cache.get_or_fetch(
                "airtm:all",
                c.CACHE_TTL_PARALLEL_SECONDS,
                self.getCurrenciesByAirtm,
            ),
        )

    async def get_cached_exchange_monitor_currencies(self) -> SerializedDatedRates:
        """Devuelve tasas de Exchange Monitor desde caché TTL."""
        return cast(
            SerializedDatedRates,
            await self.cache.get_or_fetch(
                "exchange_monitor:all",
                c.CACHE_TTL_AGGREGATOR_SECONDS,
                self.getCurrenciesByExchangeMonitor,
            ),
        )

    async def get_cached_all_currencies(
        self, averaged: bool = False
    ) -> Dict[str, Any]:
        """Devuelve en paralelo las tasas cacheadas de las fuentes principales."""
        bcv_res, yadio_res, bybit_data, em_res, binance_data = await asyncio.gather(
            self.get_cached_bcv_currencies(),
            self.get_cached_yadio_currencies(),
            self.get_cached_bybit_currencies(averaged=averaged),
            self.get_cached_exchange_monitor_currencies(),
            self.get_cached_binance_currencies(averaged=averaged),
        )
        return {
            "bcv": bcv_res["currencies"],
            "yadio": yadio_res,
            "binance": binance_data,
            "bybit": bybit_data,
            "exchange_monitor": em_res["currencies"],
        }

    # ------------------------------------------------------------------
    #  Delegación a proveedores registrados (api/providers/)
    # ------------------------------------------------------------------
    async def getDollarValueByBCV(self) -> Dict[str, Any]:
        """Obtiene por scraping el valor oficial del dólar (USD) del BCV."""
        provider = cast(BcvProvider, self.registry.get(MarketName.BCV))
        currency = await provider.fetch_dollar()
        return self.serialize_with_image(currency)

    async def getCurrenciesByBCV(self) -> SerializedDatedRates:
        """Obtiene por scraping todas las tasas oficiales del BCV."""
        raw = await self.get_raw_bcv_currencies()
        return {
            "date": raw["date"],
            "currencies": [self.serialize_with_image(e) for e in raw["currencies"]],
        }

    async def get_raw_bcv_currencies(self) -> RawDatedRates:
        """Obtiene las tasas del BCV y devuelve ``{"date": ..., "currencies": [...]}`` sin serializar."""
        provider = cast(BcvProvider, self.registry.get(MarketName.BCV))
        return await provider.fetch_raw()

    async def getCurrenciesByYadio(self) -> List[Dict[str, Any]]:
        """Obtiene las tasas del mercado paralelo desde la API de Yadio.io."""
        currencies = await self.get_raw_yadio_currencies()
        return [self.serialize_with_image(cur) for cur in currencies]

    async def getDollarByYadio(self) -> Dict[str, Any]:
        """Obtiene solo la tasa del dólar paralelo (USD/VES) desde Yadio.io."""
        provider = cast(YadioProvider, self.registry.get(MarketName.YADIO))
        currency = await provider.fetch_dollar()
        return self.serialize_with_image(currency)

    async def get_raw_yadio_currencies(self) -> List[Currency]:
        """Obtiene las tasas de Yadio y devuelve una lista de objetos Currency sin serializar."""
        provider = cast(YadioProvider, self.registry.get(MarketName.YADIO))
        return await provider.fetch_raw()

    async def getCurrenciesByBinance(
        self,
        client: Optional[httpx.AsyncClient],
        asset: str = "USDT",
        fiat: str = "VES",
        tradeType: str = "Buy",
    ) -> Currency:
        """Obtiene el precio promedio de un par en el mercado P2P de Binance."""
        provider = cast(BinanceProvider, self.registry.get(MarketName.BINANCE))
        return await provider.fetch_pair(client, asset=asset, fiat=fiat, trade_type=tradeType)

    async def get_raw_binance_currencies(self) -> List[Currency]:
        """Obtiene las 4 tasas de Binance (USDT/USDC Buy/Sell) como lista de ``Currency``."""
        provider = cast(BinanceProvider, self.registry.get(MarketName.BINANCE))
        return await provider.fetch_raw(pair_fetcher=self.getCurrenciesByBinance)

    async def getCurrenciesByBybit(
        self,
        client: Optional[httpx.AsyncClient],
        asset: str = "USDT",
        fiat: str = "VES",
        tradeType: str = "Buy",
    ) -> Currency:
        """Obtiene el precio promedio de un par en el mercado P2P de Bybit."""
        provider = cast(BybitProvider, self.registry.get(MarketName.BYBIT))
        return await provider.fetch_pair(client, asset=asset, fiat=fiat, trade_type=tradeType)

    async def get_raw_bybit_currencies(self) -> List[Currency]:
        """Obtiene las tasas de Bybit (USDT/USDC Buy/Sell) con degradación elegante."""
        provider = cast(BybitProvider, self.registry.get(MarketName.BYBIT))
        return await provider.fetch_raw(pair_fetcher=self.getCurrenciesByBybit)

    async def getCurrenciesByOkx(
        self,
        client: Optional[httpx.AsyncClient],
        asset: str = "USDT",
        fiat: str = "VES",
        tradeType: str = "Buy",
    ) -> Currency:
        """Obtiene el precio promedio de un par en el mercado P2P de OKX."""
        provider = cast(OkxProvider, self.registry.get(MarketName.OKX))
        return await provider.fetch_pair(client, asset=asset, fiat=fiat, trade_type=tradeType)

    async def get_raw_okx_currencies(self) -> List[Currency]:
        """Obtiene las tasas de OKX (USDT/USDC Buy/Sell) con degradación elegante."""
        provider = cast(OkxProvider, self.registry.get(MarketName.OKX))
        return await provider.fetch_raw(pair_fetcher=self.getCurrenciesByOkx)

    async def getCurrenciesByBitget(
        self,
        client: Optional[httpx.AsyncClient],
        asset: str = "USDT",
        fiat: str = "VES",
        tradeType: str = "Buy",
    ) -> Currency:
        """Obtiene el precio promedio de un par en el mercado P2P de Bitget."""
        provider = cast(BitgetProvider, self.registry.get(MarketName.BITGET))
        return await provider.fetch_pair(client, asset=asset, fiat=fiat, trade_type=tradeType)

    async def get_raw_bitget_currencies(self) -> List[Currency]:
        """Obtiene las tasas de Bitget (USDT/USDC Buy/Sell) en serie con degradación elegante."""
        provider = cast(BitgetProvider, self.registry.get(MarketName.BITGET))
        return await provider.fetch_raw(pair_fetcher=self.getCurrenciesByBitget)

    def _airtm_currencies_from_response(self, response: Any) -> List[Currency]:
        """Extrae las tasas USD/VES del JSON de Airtm delegando en ``AirtmProvider``."""
        provider = cast(AirtmProvider, self.registry.get(MarketName.AIRTM))
        return provider.parse_response(response)

    async def getCurrenciesByAirtm(self) -> List[Dict[str, Any]]:
        """Tasas de compra/venta del dólar (USD/VES) según Airtm, serializadas."""
        currencies = await self.get_raw_airtm_currencies()
        return [self.serialize_with_image(cur) for cur in currencies]

    async def get_raw_airtm_currencies(self) -> List[Currency]:
        """Obtiene las tasas USD/VES de Airtm como lista de ``Currency`` sin serializar."""
        provider = cast(AirtmProvider, self.registry.get(MarketName.AIRTM))
        return await provider.fetch_raw()

    def _dolarapi_currencies_from_response(self, response: Any) -> List[Currency]:
        """Construye las tasas USD/VES de DolarAPI delegando en ``DolarApiProvider``."""
        provider = cast(DolarApiProvider, self.registry.get(MarketName.DOLARAPI))
        return provider.parse_response(response)

    async def getCurrenciesByDolarApi(self) -> List[Dict[str, Any]]:
        """Tasas del dólar oficial y paralelo (USD/VES) de DolarAPI, serializadas."""
        currencies = await self.get_raw_dolarapi_currencies()
        return [self.serialize_with_image(cur) for cur in currencies]

    async def get_raw_dolarapi_currencies(self) -> List[Currency]:
        """Obtiene las tasas de DolarAPI como lista de ``Currency`` sin serializar."""
        provider = cast(DolarApiProvider, self.registry.get(MarketName.DOLARAPI))
        return await provider.fetch_raw()

    def _build_exchange_monitor_currency(
        self,
        item: Dict[str, Any],
        source_date: Optional[str] = None,
    ) -> Currency:
        """Convierte una entrada de Exchange Monitor delegando en ``ExchangeMonitorProvider``."""
        provider = cast(ExchangeMonitorProvider, self.registry.get(MarketName.EXCHANGE_MONITOR))
        return provider.build_currency(item, source_date=source_date)

    async def getCurrenciesByExchangeMonitor(self) -> SerializedDatedRates:
        """Tasas en vivo de Exchange Monitor: valor propio + promedio + mercados."""
        provider = cast(ExchangeMonitorProvider, self.registry.get(MarketName.EXCHANGE_MONITOR))
        raw = await provider.fetch_all()
        return {
            "date": raw["date"],
            "currencies": [self.serialize_with_image(cur) for cur in raw["currencies"]],
        }

    async def get_raw_exchange_monitor_currencies(self) -> RawDatedRates:
        """Tasas de Exchange Monitor para persistir: solo valor propio + promedio."""
        provider = cast(ExchangeMonitorProvider, self.registry.get(MarketName.EXCHANGE_MONITOR))
        return await provider.fetch_raw()

    # ------------------------------------------------------------------
    #  Agregación y lecturas desde BD
    # ------------------------------------------------------------------
    def average_by_asset(self, currencies: List[Currency], platform: str) -> List[Currency]:
        """Promedia por activo las tasas disponibles de una plataforma cripto/P2P.

        Agrupa por ``(country_code, code, market_type)`` y promedia los valores
        presentes. Con ambos lados (Buy/Sell) equivale a (compra+venta)/2; si
        solo hay un lado (par vacío en Bybit), usa el disponible. Devuelve
        entidades limpias con ``variant='average'``.
        """
        groups: Dict[Tuple[str, str, str], List[float]] = {}
        for cur in currencies:
            country_code = str(cur.country_code or c.DEFAULT_COUNTRY_CODE)
            market_type = str(cur.market_type or c.MARKET_TYPE_NA)
            groups.setdefault((country_code, str(cur.code), market_type), []).append(
                float(cast(Any, cur.value))
            )

        averaged: List[Currency] = []
        for (country_code, code, market_type), values in groups.items():
            name = c.CANONICAL_CURRENCY_NAMES.get(code, code)
            averaged.append(
                self.createCurrency(
                    code,
                    name,
                    sum(values) / len(values),
                    platform,
                    variant=c.VARIANT_AVERAGE,
                    market_type=market_type,
                    country_code=country_code,
                )
            )
        return averaged

    async def getSavedCurrencies(self, platforms: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """Recupera de la base de datos las últimas tasas guardadas."""
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._fetch_saved_currencies, platforms)

    def _fetch_saved_currencies(self, platforms: Optional[List[str]] = None) -> List[Dict[str, Any]]:
        """Lee de forma bloqueante las últimas tasas guardadas (para ``run_in_executor``)."""
        session = SessionLocal()
        try:
            rows = self._query_latest_rows(session, platforms=platforms)
            return self._serialize_rows(rows)
        except Exception:
            logger.exception("Error al obtener las monedas guardadas de la BD")
            return []
        finally:
            session.close()

    def _query_latest_rows(
        self,
        session: Any,
        platforms: Optional[List[str]] = None,
        dollar_only: bool = False,
        country_code: Optional[str] = None,
    ) -> List[Currency]:
        """Consulta las filas vivas en UNA sola query ``INNER JOIN`` (sin N+1)."""
        query = session.query(Currency).options(
            joinedload(Currency.country, innerjoin=True),
        )
        if country_code:
            query = query.filter(Currency.country_code == country_code)
        if platforms:
            query = (
                query.join(Currency.platform_entity)
                .filter(Platform.name.in_(platforms))
                .options(contains_eager(Currency.platform_entity))
            )
        else:
            query = query.options(joinedload(Currency.platform_entity, innerjoin=True))

        if dollar_only:
            query = (
                query.join(Currency.currency_type)
                .filter(CurrencyType.code == _USD_CODE)
                .options(contains_eager(Currency.currency_type))
            )
        else:
            query = query.options(joinedload(Currency.currency_type, innerjoin=True))

        return cast(List[Currency], query.order_by(Currency.id.desc()).all())

    def _serialize_rows(self, rows: List[Currency]) -> List[Dict[str, Any]]:
        """Serializa filas ``Currency`` de BD añadiendo su ``id`` y logo."""
        result = []
        for row in rows:
            serialized_data = self.serialize_with_image(row)
            serialized_data["id"] = row.id
            result.append(serialized_data)
        return result

    def _fetch_saved_for_platform(self, platform: str, dollar_only: bool = False) -> List[Dict[str, Any]]:
        """Lee de BD la última tasa por code de UNA plataforma (filtros en SQL)."""
        session = SessionLocal()
        try:
            rows = self._query_latest_rows(session, platforms=[platform], dollar_only=dollar_only)
            return self._serialize_rows(rows)
        except Exception:
            logger.exception("Error al leer de BD la plataforma %s", platform)
            return []
        finally:
            session.close()

    # ------------------------------------------------------------------
    #  Máquina de estados por mercado (Body de update/saved) — issue #71
    # ------------------------------------------------------------------
    def _raw_fetcher_for(
        self, market: MarketName
    ) -> Callable[[], Awaitable[Union[List[Currency], RawDatedRates]]]:
        """Devuelve la corrutina de fetch en vivo de un mercado."""
        compat_fetchers: Dict[
            MarketName, Callable[[], Awaitable[Union[List[Currency], RawDatedRates]]]
        ] = {
            MarketName.BCV: self.get_raw_bcv_currencies,
            MarketName.YADIO: self.get_raw_yadio_currencies,
            MarketName.BINANCE: self.get_raw_binance_currencies,
            MarketName.BYBIT: self.get_raw_bybit_currencies,
            MarketName.OKX: self.get_raw_okx_currencies,
            MarketName.BITGET: self.get_raw_bitget_currencies,
            MarketName.AIRTM: self.get_raw_airtm_currencies,
            MarketName.DOLARAPI: self.get_raw_dolarapi_currencies,
            MarketName.EXCHANGE_MONITOR: self.get_raw_exchange_monitor_currencies,
        }
        if market in compat_fetchers:
            return compat_fetchers[market]
        return self.registry.get(market).fetch_raw

    async def _live_market(
        self, market: MarketName, mode: MarketMode
    ) -> Tuple[List[Currency], Optional[str]]:
        """Fetch en vivo de un mercado y filtrado según su modo."""
        raw = await self._raw_fetcher_for(market)()
        if isinstance(raw, dict):
            currencies = raw.get("currencies", [])
            date = raw.get("date")
        else:
            currencies = raw
            date = None

        if date:
            for cur in currencies:
                if cur.source_date is None:
                    cur.source_date = date

        platform = PLATFORM_BY_MARKET[market]
        if mode == MarketMode.AVERAGE:
            currencies = self.average_by_asset(currencies, platform)
        elif mode == MarketMode.LIVE_DOLLAR:
            currencies = [cur for cur in currencies if cur.code == _USD_CODE]
        elif mode == MarketMode.EM_OWN:
            currencies = [cur for cur in currencies if cur.variant == c.VARIANT_NA]
        return currencies, date

    async def _live_market_with_retry(
        self,
        market: MarketName,
        mode: MarketMode,
        max_retries: int = c.SOURCE_MAX_RETRIES,
        retry_delay: float = c.SOURCE_RETRY_DELAY,
    ) -> Tuple[List[Currency], Optional[str]]:
        """Consulta un mercado en vivo reintentando ante fallos temporales."""
        attempt = 0
        while True:
            try:
                return await self._live_market(market, mode)
            except SourceTimeoutError:
                raise
            except Exception as exc:
                if attempt >= max_retries:
                    raise
                error_msg = exc.message if isinstance(exc, ExternalSourceError) else str(exc)
                logger.warning(
                    "Reintentando mercado %s (intento %d/%d) tras error: %s",
                    market.value,
                    attempt + 1,
                    max_retries,
                    error_msg,
                )
                attempt += 1
                await asyncio.sleep(retry_delay)

    async def update_from_selection(self, selection: MarketSelection) -> Dict[str, Any]:
        """Persiste en BD lo que indica el Body por mercado (modos en vivo)."""
        live = [(m, mode) for m, mode in selection.active().items() if mode in LIVE_MODES]
        if not live:
            return {
                "message": "No se seleccionó ninguna fuente en vivo para actualizar.",
                "updated_count": 0,
                "succeeded_markets": [],
                "failed_markets": [],
            }

        async def _run_with_timing(
            market: MarketName, mode: MarketMode
        ) -> Tuple[Optional[Tuple[List[Currency], Optional[str]]], Optional[Exception], int]:
            started = time.perf_counter()
            try:
                data = await self._live_market_with_retry(market, mode)
                latency_ms = int((time.perf_counter() - started) * 1000)
                return data, None, latency_ms
            except Exception as exc:
                latency_ms = int((time.perf_counter() - started) * 1000)
                return None, exc, latency_ms

        results = await asyncio.gather(
            *(_run_with_timing(m, mode) for m, mode in live),
        )

        all_currencies: List[Currency] = []
        succeeded_markets: List[str] = []
        failed_markets: List[Dict[str, str]] = []
        health_outcomes: List[provider_health_service.ProviderOutcome] = []
        first_exception: Optional[Exception] = None

        for (market, _mode), (data, exc, latency_ms) in zip(live, results):
            if exc is not None:
                if isinstance(exc, ExternalSourceError):
                    error_msg = exc.message
                else:
                    logger.error(
                        "Error interno no controlado al actualizar mercado %s",
                        market.value,
                        exc_info=exc,
                    )
                    error_msg = c.INTERNAL_ERROR_MSG
                failed_markets.append({"market": market.value, "error": error_msg})
                health_outcomes.append(
                    provider_health_service.ProviderOutcome(
                        market_key=market.value,
                        ok=False,
                        latency_ms=latency_ms,
                        error=exc,
                        error_message=error_msg,
                    )
                )
                if first_exception is None:
                    first_exception = exc
                continue

            assert data is not None
            currencies, date = data
            succeeded_markets.append(market.value)
            health_outcomes.append(
                provider_health_service.ProviderOutcome(
                    market_key=market.value,
                    ok=True,
                    latency_ms=latency_ms,
                )
            )
            if date:
                for cur in currencies:
                    if cur.source_date is None:
                        cur.source_date = date
            all_currencies.extend(currencies)

        health_result: Optional[provider_health_service.HealthRecordResult] = None
        try:
            health_result = await asyncio.to_thread(
                provider_health_service.record_update_outcomes,
                health_outcomes,
            )
        except Exception as exc:
            logger.warning(
                "No se pudo persistir el estado en provider_health: %s",
                exc,
                extra={"skip_alert": True},
            )

        if not succeeded_markets and failed_markets:
            logger.error("update_currencies falló en todas las fuentes | failed=%s", failed_markets)
            if len(failed_markets) == 1 and isinstance(first_exception, ExternalSourceError):
                raise first_exception
            detail = "; ".join(f"{item['market']}: {item['error']}" for item in failed_markets)
            raise SourceUnavailableError("todas las fuentes seleccionadas", detail=detail)

        if not all_currencies:
            save_result: Dict[str, Any] = {
                "message": "No se obtuvieron datos de las fuentes seleccionadas.",
                "updated_count": 0,
            }
        else:
            save_result = await self.save_currencies_to_db_async(all_currencies)

        for market_name in succeeded_markets:
            self.invalidate_market_cache(market_name)

        if health_result is not None:
            if health_result.alert_items:
                try:
                    await dispatch_alert(
                        provider_health_service.build_consolidated_failure_event(
                            health_result.alert_items
                        )
                    )
                except Exception as exc:
                    logger.warning(
                        "No se pudo despachar alerta consolidada de fallo parcial: %s",
                        exc,
                        extra={"skip_alert": True},
                    )
            if health_result.recovered_items:
                try:
                    await dispatch_alert(
                        provider_health_service.build_recovery_event(
                            health_result.recovered_items
                        )
                    )
                except Exception as exc:
                    logger.warning(
                        "No se pudo despachar alerta de recuperación de proveedores: %s",
                        exc,
                        extra={"skip_alert": True},
                    )

        updated_count = save_result.get("updated_count", save_result.get("updated_currencies", 0))
        if failed_markets:
            message = (
                f"Actualización parcial: {len(succeeded_markets)} fuente(s) actualizada(s), "
                f"{len(failed_markets)} con error."
            )
            logger.warning(
                "update_currencies parcial | ok=%s | failed=%s | updated=%d",
                succeeded_markets,
                failed_markets,
                updated_count,
            )
        else:
            message = str(save_result.get("message", "Tasas actualizadas correctamente."))
            logger.info(
                "update_currencies ok | ok=%s | updated=%d",
                succeeded_markets,
                updated_count,
            )

        return {
            "message": message,
            "updated_count": updated_count,
            "succeeded_markets": succeeded_markets,
            "failed_markets": failed_markets,
        }

    async def read_from_selection(self, selection: MarketSelection) -> List[Dict[str, Any]]:
        """Lee/devuelve lo que indica el Body por mercado (BD y/o en vivo)."""
        active = selection.active()
        results: List[Dict[str, Any]] = []

        loop = asyncio.get_running_loop()
        for market, mode in active.items():
            if mode in DB_MODES:
                dollar_only = mode in DOLLAR_ONLY_MODES
                rows = await loop.run_in_executor(
                    None, self._fetch_saved_for_platform, PLATFORM_BY_MARKET[market], dollar_only
                )
                results.extend(rows)

        live = [(m, mode) for m, mode in active.items() if mode in LIVE_MODES]
        if live:
            fetched = await asyncio.gather(*(self._live_market(m, mode) for m, mode in live))
            live_currencies: List[Currency] = []
            for currencies, _date in fetched:
                live_currencies.extend(currencies)
            if live_currencies:
                processed = await self.calculate_live_changes(live_currencies)
                results.extend(self.serialize_with_image(cur) for cur in processed)

        return results

    async def get_stored_bcv_data(self) -> SerializedDatedRates:
        """Retorna las monedas guardadas del BCV junto con su ``source_date``."""
        currencies = await self.getSavedCurrencies(platforms=[c.BCV_NAME])
        date_str = next(
            (str(cur["source_date"]) for cur in currencies if cur.get("source_date")),
            None,
        )
        return {"date": date_str, "currencies": currencies}

    # ------------------------------------------------------------------
    #  Persistencia, ROC y serialización
    # ------------------------------------------------------------------
    async def save_currencies_to_db_async(self, currencies: List[Currency]) -> Dict[str, Any]:
        """Guarda una lista de monedas en la base de datos de forma asíncrona."""
        if not currencies:
            return {"message": "No currencies provided to save.", "updated_count": 0}

        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, save_currencies_to_db, currencies)
        return {
            "message": f"Successfully processed {len(currencies)} currencies for DB update.",
            "updated_count": len(currencies),
        }

    async def calculate_live_changes(self, currencies: List[Currency]) -> List[Currency]:
        """Calcula el ROC para una lista de monedas en vivo comparando con la BD (5-tupla)."""
        if not currencies:
            return []

        loop = asyncio.get_running_loop()

        def _calc() -> List[Currency]:
            session = SessionLocal()
            try:
                country_codes = {
                    (cur.country_code or c.DEFAULT_COUNTRY_CODE).strip().upper()
                    for cur in currencies
                }
                codes = {(cur.code or "").strip().upper() for cur in currencies}
                platforms = {cur.platform for cur in currencies}
                rows = (
                    session.query(
                        Currency.country_code,
                        CurrencyType.code,
                        Platform.name,
                        Currency.variant,
                        Currency.market_type,
                        Currency.value,
                    )
                    .join(Currency.currency_type)
                    .join(Currency.platform_entity)
                    .filter(
                        Currency.country_code.in_(country_codes),
                        CurrencyType.code.in_(codes),
                        Platform.name.in_(platforms),
                    )
                    .order_by(Currency.id.asc())
                    .all()
                )
                previous_by_key: Dict[Tuple[str, str, str, str, str], float] = {
                    (country_code, code, platform, variant, market_type): float(value)
                    for country_code, code, platform, variant, market_type, value in rows
                }

                for cur in currencies:
                    key = (
                        (cur.country_code or c.DEFAULT_COUNTRY_CODE).strip().upper(),
                        (cur.code or "").strip().upper(),
                        cur.platform,
                        str(cur.variant or c.VARIANT_NA),
                        str(cur.market_type or c.MARKET_TYPE_NA),
                    )
                    previous = previous_by_key.get(key)
                    cur.change = self.helper.rate_of_change(previous, cur.value)
                return currencies
            finally:
                session.close()

        return await loop.run_in_executor(None, _calc)

    def createCurrency(
        self,
        code: str = c.EMPTY_STRING,
        name: str = c.EMPTY_STRING,
        value: float = 0.0,
        platform: str = c.BCV_NAME,
        change: float = 0.0,
        variant: str = c.VARIANT_NA,
        market_type: str = c.MARKET_TYPE_NA,
        source_date: Optional[str] = None,
        country_code: str = c.DEFAULT_COUNTRY_CODE,
    ) -> Currency:
        """Construye una entidad ``Currency`` normalizando sus campos de texto."""
        now = self.helper.getZoneTime()
        clean_code = code.strip()
        clean_name = name.strip()
        if clean_code in c.CANONICAL_CURRENCY_NAMES and (
            not clean_name or clean_name.lower() == clean_code.lower()
        ):
            clean_name = c.CANONICAL_CURRENCY_NAMES[clean_code]
        return Currency(
            country_code=country_code.strip().upper() or c.DEFAULT_COUNTRY_CODE,
            code=clean_code,
            name=clean_name,
            platform=platform,
            variant=variant,
            market_type=market_type,
            source_date=source_date,
            value=value,
            change=change,
            createDate=now,
            updateDate=now,
        )

    def serialize_with_image(self, currency: Currency) -> Dict[str, Any]:
        """Serializa el objeto Currency y añade el link del logo de la plataforma."""
        data: Dict[str, Any] = currency.to_dict()
        rel_logo = currency.platform_logo_url
        if currency.__dict__.get("platform_entity") is not None or rel_logo is not None:
            data["platform_img"] = rel_logo or ""
        else:
            data["platform_img"] = self.PLATFORM_IMAGES.get(str(currency.platform), "")
        return data
