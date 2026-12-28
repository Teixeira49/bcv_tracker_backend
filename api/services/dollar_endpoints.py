from typing import Callable

from api.core.config.config import Settings, get_settings


class _DynamicEndpoint:
    """Descriptor que resuelve cada URL dinámicamente desde ``get_settings()``."""

    def __init__(self, resolver: Callable[[Settings], str]) -> None:
        self._resolver = resolver

    def __get__(self, instance: object, owner: object = None) -> str:
        return self._resolver(get_settings())


class DollarEndpoints:

    OFF_MKT = _DynamicEndpoint(lambda s: f"{s.OFFICIAL_MARKET_DATA_PROVIDER_URL}/")

    PAR_MKT_A = _DynamicEndpoint(
        lambda s: f"{s.MARKET_DATA_PROVIDER_A_URL}/bapi/c2c/v2/"
    )

    PAR_MKT_B = _DynamicEndpoint(lambda s: f"{s.MARKET_DATA_PROVIDER_B_URL}/")

    PAR_MKT_C = _DynamicEndpoint(lambda s: f"{s.MARKET_DATA_PROVIDER_C_URL}/")

    PAR_MKT_D = _DynamicEndpoint(lambda s: f"{s.MARKET_DATA_PROVIDER_D_URL}/")

    PAR_MKT_E = _DynamicEndpoint(lambda s: f"{s.MARKET_DATA_PROVIDER_E_URL}/v3/c2c/")

    PAR_MKT_F = _DynamicEndpoint(lambda s: f"{s.MARKET_DATA_PROVIDER_F_URL}/")

    PAR_MKT_G = _DynamicEndpoint(lambda s: f"{s.MARKET_DATA_PROVIDER_G_URL}/v1/p2p/")

    PAR_MKT_H = _DynamicEndpoint(lambda s: f"{s.MARKET_DATA_PROVIDER_H_URL}/v1/")

    # Exchange Monitor renderiza las tasas del lado del cliente: la página HTML
    # solo trae el token CSRF; los valores se piden por separado al endpoint de
    # datos (JSON). Guardamos ambos: la página (para el token + cookie de sesión)
    # y el endpoint de datos de Venezuela.
    EXCHANGE_MONITOR_PAGE = _DynamicEndpoint(
        lambda s: f"{s.MARKET_DATA_PROVIDER_F_URL}/dolar-venezuela"
    )

    EXCHANGE_MONITOR_ORIGIN = _DynamicEndpoint(
        lambda s: s.MARKET_DATA_PROVIDER_F_URL or ""
    )

    @classmethod
    def getParMktRate(cls, target: str, base: str) -> str:
        return cls.PAR_MKT_B + f"rate/{target}/{base}"

    @classmethod
    def getParMktExRate(cls, base: str) -> str:
        return cls.PAR_MKT_B + f"exrates/{base}"

    @classmethod
    def getParMktP2P(cls) -> str:
        return cls.PAR_MKT_A + "friendly/c2c/adv/search"

    @classmethod
    def getParMktBybitP2P(cls) -> str:
        return cls.PAR_MKT_C + "fiat/otc/item/online"

    @classmethod
    def getAirtmRates(cls) -> str:
        # Airtm sirve el JSON de tasas en la raíz del host (rates.airtm.io/).
        return cls.PAR_MKT_D

    @classmethod
    def getExchangeMonitorData(cls) -> str:
        return cls.PAR_MKT_F + "data/rates/ve"

    @classmethod
    def getOkxP2P(cls) -> str:
        return cls.PAR_MKT_E + "tradingOrders/books"

    @classmethod
    def getBitgetP2P(cls) -> str:
        return cls.PAR_MKT_G + "pub/adv/queryAdvList"

    @classmethod
    def getDolarApiRates(cls) -> str:
        return cls.PAR_MKT_H + "dolares"
