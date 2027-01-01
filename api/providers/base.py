"""Contrato base y registro declarativo de proveedores de tasas (issue #146).

Define la interfaz común (``BaseRateProvider``), la metadata de plataforma
(``ProviderMetadata``) y el registro por mercado/país (``ProviderRegistry``) para
desacoplar el fetching/parseo de cada fuente externa respecto de ``DollarService``.
"""
from abc import ABC, abstractmethod
from contextlib import contextmanager
from dataclasses import dataclass
from typing import (
    Any,
    Callable,
    Dict,
    Iterable,
    Iterator,
    List,
    Optional,
    Tuple,
    TypedDict,
    Union,
)

from api.core.client.http_client import HttpClient
from api.core.errors.exceptions import source_guard as _source_guard
from api.models.bd_currency import Currency
from api.schemas.market_request import MarketName
from api.utils.constants.constants import Constants as c
from api.utils.helpers.helper import Helper


# Lado del libro P2P (``tradeType`` de Binance/Bybit/OKX/Bitget) -> variante con
# la que se persiste esa serie. El acceso es directo (no ``.get`` con default) a
# propósito: un lado desconocido debe fallar de forma visible, no caer en la
# variante ``na`` y volver a colapsar compra y venta en la misma fila (#73).
VARIANT_BY_TRADE_TYPE: Dict[str, str] = {
    "Buy": c.VARIANT_BUY,
    "Sell": c.VARIANT_SELL,
}

# Pares estándar consultados en fuentes cripto P2P.
CRYPTO_P2P_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("USDT", "Buy"),
    ("USDC", "Buy"),
    ("USDT", "Sell"),
    ("USDC", "Sell"),
)


class RawDatedRates(TypedDict):
    """Resultado crudo con fecha de vigencia (BCV y Exchange Monitor)."""

    date: Optional[str]
    currencies: List[Currency]


class SerializedDatedRates(TypedDict):
    """Resultado serializado con fecha de vigencia (BCV y Exchange Monitor)."""

    date: Optional[str]
    currencies: List[Dict[str, Any]]


@dataclass(frozen=True)
class ProviderMetadata:
    """Metadata descriptiva de un proveedor de tasas cambiarias."""

    market: MarketName
    platform_name: str
    logo_url: str
    country_code: str = c.DEFAULT_COUNTRY_CODE
    default_market_type: str = c.MARKET_TYPE_NA
    has_source_date: bool = False
    supports_dollar_only: bool = False


class BaseRateProvider(ABC):
    """Contrato base para todos los proveedores de tasas externas."""

    metadata: ProviderMetadata

    def __init__(
        self,
        client: Optional[HttpClient] = None,
        helper: Optional[Helper] = None,
        currency_factory: Optional[Callable[..., Currency]] = None,
        client_getter: Optional[Callable[[], HttpClient]] = None,
    ) -> None:
        if client_getter is not None:
            self._client_getter: Callable[[], HttpClient] = client_getter
        else:
            fixed_client = client if client is not None else HttpClient()
            self._client_getter = lambda: fixed_client

        self.helper: Helper = helper if helper is not None else Helper()
        self._currency_factory = currency_factory

    @property
    def client(self) -> HttpClient:
        """Resuelve dinámicamente el ``HttpClient`` activo (permite mocks en caliente)."""
        return self._client_getter()

    @contextmanager
    def source_guard(self) -> Iterator[None]:
        """Envuelve operaciones de red/parseo con el guard tipado de la plataforma."""
        with _source_guard(self.metadata.platform_name):
            yield

    def create_currency(
        self,
        code: str = c.EMPTY_STRING,
        name: str = c.EMPTY_STRING,
        value: float = 0.0,
        platform: Optional[str] = None,
        change: float = 0.0,
        variant: str = c.VARIANT_NA,
        market_type: Optional[str] = None,
        source_date: Optional[str] = None,
        country_code: Optional[str] = None,
    ) -> Currency:
        """Construye un ``Currency`` normalizado delegando en la fábrica compartida si existe."""
        target_platform = platform if platform is not None else self.metadata.platform_name
        target_market_type = (
            market_type if market_type is not None else self.metadata.default_market_type
        )
        target_country_code = (
            country_code if country_code is not None else self.metadata.country_code
        )
        if self._currency_factory is not None:
            return self._currency_factory(
                code,
                name,
                value,
                target_platform,
                change=change,
                variant=variant,
                market_type=target_market_type,
                source_date=source_date,
                country_code=target_country_code,
            )
        now = self.helper.getZoneTime()
        return Currency(
            country_code=target_country_code,
            code=code.strip(),
            name=name.strip(),
            platform=target_platform,
            variant=variant,
            market_type=target_market_type,
            source_date=source_date,
            value=value,
            change=change,
            createDate=now,
            updateDate=now,
        )

    @abstractmethod
    async def fetch_raw(self) -> Union[List[Currency], RawDatedRates]:
        """Obtiene las tasas crudas de la fuente externa."""

    async def fetch_dollar(self) -> Currency:
        """Obtiene únicamente la tasa del dólar en fuentes con endpoint dedicado."""
        raise NotImplementedError(
            f"La fuente '{self.metadata.platform_name}' no soporta fetch_dollar() dedicado."
        )


class ProviderRegistry:
    """Registro declarativo de proveedores indexado por ``MarketName``."""

    def __init__(self, providers: Optional[Iterable[BaseRateProvider]] = None) -> None:
        self._providers: Dict[MarketName, BaseRateProvider] = {}
        if providers is not None:
            for provider in providers:
                self.register(provider)

    def register(self, provider: BaseRateProvider) -> None:
        """Registra (o reemplaza) el proveedor asociado a ``provider.metadata.market``."""
        self._providers[provider.metadata.market] = provider

    def get(self, market: MarketName) -> BaseRateProvider:
        """Devuelve el proveedor registrado para ``market`` o lanza ``KeyError``."""
        if market not in self._providers:
            raise KeyError(f"Proveedor no registrado para el mercado '{market.value}'.")
        return self._providers[market]

    def __getitem__(self, market: MarketName) -> BaseRateProvider:
        return self.get(market)

    def __contains__(self, market: object) -> bool:
        return market in self._providers

    def all(self) -> List[BaseRateProvider]:
        """Lista todos los proveedores registrados en orden de inserción."""
        return list(self._providers.values())

    def by_country(self, country_code: str) -> List[BaseRateProvider]:
        """Filtra los proveedores registrados para un país ISO-3166 (ej. ``VE``)."""
        normalized = country_code.strip().upper()
        return [
            provider
            for provider in self._providers.values()
            if provider.metadata.country_code.upper() == normalized
        ]

    def markets(self) -> List[MarketName]:
        """Devuelve los mercados registrados."""
        return list(self._providers.keys())

    def platform_images(self) -> Dict[str, str]:
        """Devuelve el mapeo ``platform_name -> logo_url`` de los proveedores."""
        return {
            provider.metadata.platform_name: provider.metadata.logo_url
            for provider in self._providers.values()
        }
