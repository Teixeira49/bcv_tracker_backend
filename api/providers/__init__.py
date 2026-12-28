"""Paquete de proveedores independientes por fuente de tasa (issue #146)."""
from typing import Callable, Optional

from api.core.client.http_client import HttpClient
from api.models.bd_currency import Currency
from api.providers.airtm import AirtmProvider
from api.providers.base import (
    CRYPTO_P2P_PAIRS,
    VARIANT_BY_TRADE_TYPE,
    BaseRateProvider,
    ProviderMetadata,
    ProviderRegistry,
    RawDatedRates,
    SerializedDatedRates,
)
from api.providers.bcv import BcvProvider
from api.providers.binance import BinanceProvider
from api.providers.bitget import BitgetProvider
from api.providers.bybit import BybitProvider
from api.providers.dolarapi import DolarApiProvider
from api.providers.exchange_monitor import ExchangeMonitorProvider
from api.providers.okx import OkxProvider
from api.providers.yadio import YadioProvider
from api.utils.helpers.helper import Helper


def build_default_registry(
    client: Optional[HttpClient] = None,
    helper: Optional[Helper] = None,
    currency_factory: Optional[Callable[..., Currency]] = None,
    client_getter: Optional[Callable[[], HttpClient]] = None,
) -> ProviderRegistry:
    """Construye el registro por defecto con las 9 fuentes venezolanas."""
    shared_helper = helper if helper is not None else Helper()
    return ProviderRegistry(
        [
            BcvProvider(
                client=client,
                helper=shared_helper,
                currency_factory=currency_factory,
                client_getter=client_getter,
            ),
            YadioProvider(
                client=client,
                helper=shared_helper,
                currency_factory=currency_factory,
                client_getter=client_getter,
            ),
            BinanceProvider(
                client=client,
                helper=shared_helper,
                currency_factory=currency_factory,
                client_getter=client_getter,
            ),
            BybitProvider(
                client=client,
                helper=shared_helper,
                currency_factory=currency_factory,
                client_getter=client_getter,
            ),
            OkxProvider(
                client=client,
                helper=shared_helper,
                currency_factory=currency_factory,
                client_getter=client_getter,
            ),
            BitgetProvider(
                client=client,
                helper=shared_helper,
                currency_factory=currency_factory,
                client_getter=client_getter,
            ),
            AirtmProvider(
                client=client,
                helper=shared_helper,
                currency_factory=currency_factory,
                client_getter=client_getter,
            ),
            DolarApiProvider(
                client=client,
                helper=shared_helper,
                currency_factory=currency_factory,
                client_getter=client_getter,
            ),
            ExchangeMonitorProvider(
                client=client,
                helper=shared_helper,
                currency_factory=currency_factory,
                client_getter=client_getter,
            ),
        ]
    )


__all__ = [
    "AirtmProvider",
    "BaseRateProvider",
    "BcvProvider",
    "BinanceProvider",
    "BitgetProvider",
    "BybitProvider",
    "CRYPTO_P2P_PAIRS",
    "DolarApiProvider",
    "ExchangeMonitorProvider",
    "OkxProvider",
    "ProviderMetadata",
    "ProviderRegistry",
    "RawDatedRates",
    "SerializedDatedRates",
    "VARIANT_BY_TRADE_TYPE",
    "YadioProvider",
    "build_default_registry",
]
