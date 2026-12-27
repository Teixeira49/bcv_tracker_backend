from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
import asyncio
from typing import List
from api.models.schemas import BaseResponse, CurrencySchema, BcvResponseData, AllCurrenciesResponseData, UpdateCurrenciesResponseData, ErrorResponse
from api.models.market_request import MarketSelection, DB_MODES

from api.core.alerts import AlertEvent, dispatch_alert
from api.core.auth.rate_limit import enforce_write_rate_limit
from api.core.auth.write_auth import verify_write_access
from api.core.cache.ttl_cache import live_rate_cache
from api.core.response.response_wrapper import api_response
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c

# El prefijo de versión (`/api/v1`) lo aporta main.py al incluir el router
# (ver Constants.API_V1_STR). Aquí solo declaramos el segmento de dominio por
# país (`/venezuela`), pensado para escalar a otros países (ej. `/argentina`)
# bajo la misma versión. Resultado final: `/api/v1/venezuela/...`.
router = APIRouter(prefix="/venezuela")

dollar_service = DollarService() # Crea una instancia de DollarService

# ============================================================================================
#  >> Obtener informacion de dolares inmediata de distintos mercados
# --------------------------------------------------------------------------------------------

async def _fetch_binance_serialized(averaged: bool = False):
    currencies = await dollar_service.get_raw_binance_currencies()
    if averaged:
        currencies = dollar_service.average_by_asset(currencies, c.BINANCE_NAME)
    return [dollar_service.serialize_with_image(cur) for cur in currencies]


async def _fetch_bybit_serialized(averaged: bool = False):
    currencies = await dollar_service.get_raw_bybit_currencies()
    if averaged:
        currencies = dollar_service.average_by_asset(currencies, c.BYBIT_NAME)
    return [dollar_service.serialize_with_image(cur) for cur in currencies]


async def _fetch_okx_serialized(averaged: bool = False):
    currencies = await dollar_service.get_raw_okx_currencies()
    if averaged:
        currencies = dollar_service.average_by_asset(currencies, c.OKX_NAME)
    return [dollar_service.serialize_with_image(cur) for cur in currencies]


async def _fetch_bitget_serialized(averaged: bool = False):
    currencies = await dollar_service.get_raw_bitget_currencies()
    if averaged:
        currencies = dollar_service.average_by_asset(currencies, c.BITGET_NAME)
    return [dollar_service.serialize_with_image(cur) for cur in currencies]


async def _fetch_airtm_averaged_serialized():
    currencies = await dollar_service.get_raw_airtm_currencies()
    averaged = dollar_service.average_by_asset(currencies, c.AIRTM_NAME)
    return [dollar_service.serialize_with_image(cur) for cur in averaged]


@router.get(
    '',
    tags=["Venezuela | Multi-Fuente"],
    summary="Obtiene todas las tasas de cambio de múltiples fuentes en tiempo real",
    description="Realiza peticiones concurrentes a las fuentes del Banco Central de Venezuela (BCV), Yadio.io, Binance P2P, Bybit P2P y Exchange Monitor para retornar las tasas de cambio vigentes para diversas monedas (USD, EUR, USDT, USDC). Permite promediar los valores de Binance y Bybit mediante el parámetro `averaged`.",
    response_model=BaseResponse[AllCurrenciesResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de cambio obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[AllCurrenciesResponseData], "description": "Tasas de cambio obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar las fuentes externas"},
        502: {"model": ErrorResponse, "description": "Una de las fuentes externas no está disponible o respondió con un error"},
        500: {"model": ErrorResponse, "description": "Error al consultar las fuentes externas"}
    }
)
async def get_all_currencies(averaged: bool = Query(False)):
    """Devuelve en vivo las tasas de todas las fuentes, consultadas en paralelo.

    Con ``averaged=True`` promedia compra/venta de Binance y Bybit por activo.
    Usa la caché TTL en memoria por fuente para evitar I/O redundante.
    """
    binance_key = "binance:averaged" if averaged else "binance:all"
    bybit_key = "bybit:averaged" if averaged else "bybit:all"

    bcv_res, yadio_res, bybit_data, em_res, binance_data = await asyncio.gather(
        live_rate_cache.get_or_fetch(
            "bcv:all", c.CACHE_TTL_BCV_SECONDS, dollar_service.getCurrenciesByBCV
        ),
        live_rate_cache.get_or_fetch(
            "yadio:all", c.CACHE_TTL_PARALLEL_SECONDS, dollar_service.getCurrenciesByYadio
        ),
        live_rate_cache.get_or_fetch(
            bybit_key, c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_bybit_serialized(averaged)
        ),
        live_rate_cache.get_or_fetch(
            "exchange_monitor:all",
            c.CACHE_TTL_AGGREGATOR_SECONDS,
            dollar_service.getCurrenciesByExchangeMonitor,
        ),
        live_rate_cache.get_or_fetch(
            binance_key, c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_binance_serialized(averaged)
        ),
    )

    return api_response({
        "bcv": bcv_res['currencies'],
        "yadio": yadio_res,
        "binance": binance_data,
        "bybit": bybit_data,
        "exchange_monitor": em_res['currencies']
    })

@router.get(
    "/bcv",
    tags=["Venezuela | BCV"],
    summary="Obtiene todas las tasas oficiales publicadas por el Banco Central de Venezuela (BCV)",
    description="Realiza un scraping del portal oficial del BCV para obtener las tasas de cambio vigentes para el Dólar, Euro, Yuan, Lira y Rublo. Incluye la fecha de vigencia reportada por la institución.",
    response_model=BaseResponse[BcvResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Tasas oficiales del BCV obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[BcvResponseData], "description": "Tasas oficiales del BCV obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al intentar acceder al portal del BCV"},
        502: {"model": ErrorResponse, "description": "El portal del BCV no está disponible o su respuesta no pudo interpretarse"},
        500: {"model": ErrorResponse, "description": "Error al realizar scraping del portal del BCV"}
    }
)
async def get_bcv_currencies():
    """Devuelve en vivo todas las tasas oficiales del BCV con su fecha de vigencia."""
    exchange_rate = await live_rate_cache.get_or_fetch(
        "bcv:all", c.CACHE_TTL_BCV_SECONDS, dollar_service.getCurrenciesByBCV
    )
    return api_response(exchange_rate)
    
@router.get(
    "/bcv/with-memory",
    tags=["Venezuela | BCV"],
    summary="Obtiene las tasas del BCV con opción de recuperación desde la base de datos",
    description="Permite recuperar las últimas tasas del BCV almacenadas en la base de datos o forzar una actualización en vivo mediante el parámetro `update`. Es útil para reducir el tiempo de respuesta y la carga sobre el portal oficial.",
    response_model=BaseResponse[BcvResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Tasas del BCV recuperadas exitosamente",
    responses={
        200: {"model": BaseResponse[BcvResponseData], "description": "Tasas del BCV recuperadas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar los datos del BCV"},
        502: {"model": ErrorResponse, "description": "El portal del BCV no está disponible o su respuesta no pudo interpretarse"},
        500: {"model": ErrorResponse, "description": "Error al recuperar datos de la BD o del portal"}
    }
)
async def get_bcv_with_memory(update: bool = Query(False)):
    """Devuelve las tasas del BCV desde la BD, o en vivo si ``update=True``."""
    if update:
        data = await live_rate_cache.get_or_fetch(
            "bcv:all", c.CACHE_TTL_BCV_SECONDS, dollar_service.getCurrenciesByBCV
        )
        return api_response(data)
    else:
        return api_response(await dollar_service.get_stored_bcv_data())

@router.get(
    "/bcv/dollar",
    tags=["Venezuela | BCV"],
    summary="Obtiene el valor específico del Dólar estadounidense según el BCV",
    description="Filtra y retorna únicamente la tasa de cambio oficial del Dólar (USD) publicada por el Banco Central de Venezuela.",
    response_model=BaseResponse[CurrencySchema],
    status_code=status.HTTP_200_OK,
    response_description="Tasa del dólar BCV obtenida exitosamente",
    responses={
        200: {"model": BaseResponse[CurrencySchema], "description": "Tasa del dólar BCV obtenida exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar el valor del dólar BCV"},
        502: {"model": ErrorResponse, "description": "El portal del BCV no está disponible o su respuesta no pudo interpretarse"},
        500: {"model": ErrorResponse, "description": "Error al obtener el valor del dólar"}
    }
)
async def get_bcv_dollar():
    """Devuelve únicamente la tasa oficial del dólar (USD) del BCV."""
    exchange_rate = await live_rate_cache.get_or_fetch(
        "bcv:dollar", c.CACHE_TTL_BCV_SECONDS, dollar_service.getDollarValueByBCV
    )
    return api_response(exchange_rate)

@router.get(
    "/yadio",
    tags=["Venezuela | Yadio"],
    summary="Obtiene las tasas de cambio del mercado paralelo a través de Yadio.io",
    description="Consulta la API de Yadio.io para obtener las tasas de cambio del Dólar paralelo, Euro y Bitcoin en Bolívares (VES).",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de Yadio.io obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Tasas de Yadio.io obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar el API de Yadio.io"},
        502: {"model": ErrorResponse, "description": "La API de Yadio.io no está disponible o su respuesta no pudo interpretarse"},
        500: {"model": ErrorResponse, "description": "Error al conectar con la API de Yadio.io"}
    }
)
async def get_yadio_currencies():
    """Devuelve las tasas de Yadio.io (dólar y euro paralelos, y bitcoin)."""
    exchange_rate = await live_rate_cache.get_or_fetch(
        "yadio:all", c.CACHE_TTL_PARALLEL_SECONDS, dollar_service.getCurrenciesByYadio
    )
    return api_response(exchange_rate)
    
@router.get(
    "/yadio/dollar",
    tags=["Venezuela | Yadio"],
    summary="Obtiene el valor específico del Dólar paralelo de Yadio.io",
    description="Consulta y retorna exclusivamente la tasa de cambio del Dólar paralelo (USD/VES) reportada por Yadio.io.",
    response_model=BaseResponse[CurrencySchema],
    status_code=status.HTTP_200_OK,
    response_description="Tasa del dólar paralelo obtenida exitosamente",
    responses={
        200: {"model": BaseResponse[CurrencySchema], "description": "Tasa del dólar paralelo obtenida exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar el dólar en Yadio.io"},
        502: {"model": ErrorResponse, "description": "La API de Yadio.io no está disponible o su respuesta no pudo interpretarse"},
        500: {"model": ErrorResponse, "description": "Error al consultar el dólar en Yadio.io"}
    }
)
async def get_yadio_dollar():
    """Devuelve únicamente la tasa del dólar paralelo (USD/VES) de Yadio.io."""
    exchange_rate = await live_rate_cache.get_or_fetch(
        "yadio:dollar", c.CACHE_TTL_PARALLEL_SECONDS, dollar_service.getDollarByYadio
    )
    return api_response(exchange_rate)

@router.get(
    "/binance",
    tags=["Venezuela | Binance P2P"],
    summary="Obtiene las tasas de USDT y USDC de Binance P2P (Compra/Venta)",
    description="Consulta el mercado P2P de Binance para obtener las tasas de compra y venta de USDT y USDC en Bolívares (VES). Retorna los 4 valores (Compra USDT, Venta USDT, Compra USDC, Venta USDC).",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de Binance P2P obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Tasas de Binance P2P obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar Binance P2P"},
        502: {"model": ErrorResponse, "description": "La API de Binance P2P no está disponible o su respuesta no pudo interpretarse"},
        500: {"model": ErrorResponse, "description": "Error al consultar la API de Binance P2P"}
    }
)
async def get_binance_currencies():
    """Devuelve las 4 tasas de Binance P2P (compra/venta de USDT y USDC)."""
    data = await live_rate_cache.get_or_fetch(
        "binance:all", c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_binance_serialized(False)
    )
    return api_response(data)

@router.get(
    "/binance/averaged",
    tags=["Venezuela | Binance P2P"],
    summary="Obtiene el promedio de compra y venta para USDT y USDC en Binance P2P",
    description="Calcula el precio promedio entre las órdenes de compra y venta para USDT y USDC en el mercado P2P de Binance, proporcionando una visión equilibrada del mercado cripto-fiat.",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Promedios de Binance P2P obtenidos exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Promedios de Binance P2P obtenidos exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al promediar tasas de Binance"},
        502: {"model": ErrorResponse, "description": "La API de Binance P2P no está disponible o su respuesta no pudo interpretarse"},
        500: {"model": ErrorResponse, "description": "Error al calcular promedios de Binance"}
    }
)
async def get_binance_averaged():
    """Devuelve el promedio compra/venta de USDT y USDC en Binance P2P."""
    data = await live_rate_cache.get_or_fetch(
        "binance:averaged", c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_binance_serialized(True)
    )
    return api_response(data)

@router.get(
    "/bybit",
    tags=["Venezuela | Bybit P2P"],
    summary="Obtiene las tasas de USDT y USDC de Bybit P2P (Compra/Venta)",
    description="Consulta el mercado P2P de Bybit para obtener las tasas de compra y venta de USDT y USDC en Bolívares (VES). Devuelve los pares con ofertas disponibles: si un par no tiene liquidez en ese momento (p. ej. USDC compra), se omite en vez de romper la respuesta; solo si ninguno tiene ofertas se responde 502.",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de Bybit P2P obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Tasas de Bybit P2P obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar Bybit P2P"},
        502: {"model": ErrorResponse, "description": "La API de Bybit P2P no está disponible o no devolvió ofertas para ningún par"},
        500: {"model": ErrorResponse, "description": "Error al consultar la API de Bybit P2P"}
    }
)
async def get_bybit_currencies():
    """Devuelve las tasas de Bybit P2P (USDT/USDC), omitiendo pares sin ofertas."""
    data = await live_rate_cache.get_or_fetch(
        "bybit:all", c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_bybit_serialized(False)
    )
    return api_response(data)

@router.get(
    "/bybit/averaged",
    tags=["Venezuela | Bybit P2P"],
    summary="Obtiene el promedio de compra y venta para USDT y USDC en Bybit P2P",
    description="Calcula el precio promedio entre las órdenes de compra y venta para USDT y USDC en el mercado P2P de Bybit. Si un token solo tiene ofertas de un lado (compra o venta), usa el lado disponible; los tokens sin ofertas se omiten.",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Promedios de Bybit P2P obtenidos exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Promedios de Bybit P2P obtenidos exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al promediar tasas de Bybit"},
        502: {"model": ErrorResponse, "description": "La API de Bybit P2P no está disponible o no devolvió ofertas para ningún par"},
        500: {"model": ErrorResponse, "description": "Error al calcular promedios de Bybit"}
    }
)
async def get_bybit_averaged():
    """Devuelve el promedio compra/venta de USDT y USDC en Bybit P2P."""
    data = await live_rate_cache.get_or_fetch(
        "bybit:averaged", c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_bybit_serialized(True)
    )
    return api_response(data)

@router.get(
    "/okx",
    tags=["Venezuela | OKX P2P"],
    summary="Obtiene las tasas de USDT y USDC de OKX P2P (Compra/Venta)",
    description="Consulta el mercado P2P de OKX para obtener las tasas de compra y venta de USDT y USDC en Bolívares (VES). Devuelve los pares con ofertas disponibles: si un par no tiene liquidez en ese momento (p. ej. USDC compra), se omite en vez de romper la respuesta; solo si ninguno tiene ofertas se responde 502.",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de OKX P2P obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Tasas de OKX P2P obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar OKX P2P"},
        502: {"model": ErrorResponse, "description": "La API de OKX P2P no está disponible o no devolvió ofertas para ningún par"},
        500: {"model": ErrorResponse, "description": "Error al consultar la API de OKX P2P"}
    }
)
async def get_okx_currencies():
    """Devuelve en vivo las tasas de compra/venta de USDT y USDC en OKX P2P."""
    data = await live_rate_cache.get_or_fetch(
        "okx:all", c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_okx_serialized(False)
    )
    return api_response(data)

@router.get(
    "/okx/averaged",
    tags=["Venezuela | OKX P2P"],
    summary="Obtiene el promedio de compra y venta para USDT y USDC en OKX P2P",
    description="Calcula el precio promedio entre las órdenes de compra y venta para USDT y USDC en el mercado P2P de OKX. Si un token solo tiene ofertas de un lado (compra o venta), usa el lado disponible; los tokens sin ofertas se omiten.",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Promedios de OKX P2P obtenidos exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Promedios de OKX P2P obtenidos exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al promediar tasas de OKX"},
        502: {"model": ErrorResponse, "description": "La API de OKX P2P no está disponible o no devolvió ofertas para ningún par"},
        500: {"model": ErrorResponse, "description": "Error al calcular promedios de OKX"}
    }
)
async def get_okx_averaged():
    """Devuelve el promedio compra/venta de USDT y USDC en OKX P2P."""
    data = await live_rate_cache.get_or_fetch(
        "okx:averaged", c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_okx_serialized(True)
    )
    return api_response(data)

@router.get(
    "/bitget",
    tags=["Venezuela | Bitget P2P"],
    summary="Obtiene las tasas de USDT y USDC de Bitget P2P (Compra/Venta)",
    description="Consulta el mercado P2P de Bitget para obtener las tasas de compra y venta de USDT y USDC en Bolívares (VES). Devuelve los pares con ofertas disponibles: si un par no tiene liquidez en ese momento (p. ej. USDC compra), se omite en vez de romper la respuesta; solo si ninguno tiene ofertas se responde 502.",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de Bitget P2P obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Tasas de Bitget P2P obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar Bitget P2P"},
        502: {"model": ErrorResponse, "description": "La API de Bitget P2P no está disponible o no devolvió ofertas para ningún par"},
        500: {"model": ErrorResponse, "description": "Error al consultar la API de Bitget P2P"}
    }
)
async def get_bitget_currencies():
    """Devuelve en vivo las tasas de compra/venta de USDT y USDC en Bitget P2P."""
    data = await live_rate_cache.get_or_fetch(
        "bitget:all", c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_bitget_serialized(False)
    )
    return api_response(data)

@router.get(
    "/bitget/averaged",
    tags=["Venezuela | Bitget P2P"],
    summary="Obtiene el promedio de compra y venta para USDT y USDC en Bitget P2P",
    description="Calcula el precio promedio entre las órdenes de compra y venta para USDT y USDC en el mercado P2P de Bitget. Si un token solo tiene ofertas de un lado (compra o venta), usa el lado disponible; los tokens sin ofertas se omiten.",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Promedios de Bitget P2P obtenidos exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Promedios de Bitget P2P obtenidos exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al promediar tasas de Bitget"},
        502: {"model": ErrorResponse, "description": "La API de Bitget P2P no está disponible o no devolvió ofertas para ningún par"},
        500: {"model": ErrorResponse, "description": "Error al calcular promedios de Bitget"}
    }
)
async def get_bitget_averaged():
    """Devuelve el promedio compra/venta de USDT y USDC en Bitget P2P."""
    data = await live_rate_cache.get_or_fetch(
        "bitget:averaged", c.CACHE_TTL_CRYPTO_SECONDS, lambda: _fetch_bitget_serialized(True)
    )
    return api_response(data)

@router.get(
    "/dolarapi",
    tags=["Venezuela | DolarAPI"],
    summary="Obtiene el dólar oficial y paralelo (USD/VES) según DolarAPI",
    description="Consulta la API pública de DolarAPI (ve.dolarapi.com) para obtener el valor promedio del dólar oficial y paralelo en Bolívares (VES).",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de DolarAPI obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Tasas de DolarAPI obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar DolarAPI"},
        502: {"model": ErrorResponse, "description": "La API de DolarAPI no está disponible o no devolvió tasas usables"},
        500: {"model": ErrorResponse, "description": "Error al consultar la API de DolarAPI"}
    }
)
async def get_dolarapi_currencies():
    """Devuelve el dólar oficial y paralelo (USD/VES) que reporta DolarAPI."""
    exchange_rate = await live_rate_cache.get_or_fetch(
        "dolarapi:all", c.CACHE_TTL_AGGREGATOR_SECONDS, dollar_service.getCurrenciesByDolarApi
    )
    return api_response(exchange_rate)

@router.get(
    "/airtm",
    tags=["Venezuela | Airtm"],
    summary="Obtiene las tasas de compra y venta del dólar (USD/VES) según Airtm",
    description="Consulta el JSON público de tasas de Airtm (rates.airtm.io) para obtener el valor de compra (agregar fondos) y venta (retirar) del dólar en Bolívares (VES).",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de Airtm obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Tasas de Airtm obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar Airtm"},
        502: {"model": ErrorResponse, "description": "La fuente Airtm no está disponible o no devolvió el par USD/VES"},
        500: {"model": ErrorResponse, "description": "Error al consultar las tasas de Airtm"}
    }
)
async def get_airtm_currencies():
    """Devuelve las tasas de compra y venta del dólar (USD/VES) de Airtm."""
    exchange_rate = await live_rate_cache.get_or_fetch(
        "airtm:all", c.CACHE_TTL_PARALLEL_SECONDS, dollar_service.getCurrenciesByAirtm
    )
    return api_response(exchange_rate)

@router.get(
    "/airtm/averaged",
    tags=["Venezuela | Airtm"],
    summary="Obtiene el promedio de compra y venta del dólar (USD/VES) según Airtm",
    description="Calcula el precio promedio entre la tasa de compra (agregar fondos) y de venta (retirar) del dólar en Bolívares (VES) que reporta Airtm.",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Promedio de Airtm obtenido exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Promedio de Airtm obtenido exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al promediar tasas de Airtm"},
        502: {"model": ErrorResponse, "description": "La fuente Airtm no está disponible o no devolvió el par USD/VES"},
        500: {"model": ErrorResponse, "description": "Error al calcular el promedio de Airtm"}
    }
)
async def get_airtm_averaged():
    """Devuelve el promedio compra/venta del dólar (USD/VES) en Airtm."""
    data = await live_rate_cache.get_or_fetch(
        "airtm:averaged", c.CACHE_TTL_PARALLEL_SECONDS, _fetch_airtm_averaged_serialized
    )
    return api_response(data)

@router.get(
    "/exchange-monitor",
    tags=["Venezuela | Exchange Monitor"],
    summary="Obtiene las tasas que reporta Exchange Monitor (valor propio, promedio y mercados)",
    description="Obtiene por scraping las tasas de Exchange Monitor para Venezuela: su valor propio, el promedio estimado y los distintos mercados que agrega (BCV, Monitor Dólar, etc.), con la fecha de actualización del sitio. Como el sitio renderiza las tasas por JavaScript, se resuelve mediante un flujo híbrido (token CSRF del HTML + endpoint de datos JSON).",
    response_model=BaseResponse[BcvResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de Exchange Monitor obtenidas exitosamente",
    responses={
        200: {"model": BaseResponse[BcvResponseData], "description": "Tasas de Exchange Monitor obtenidas exitosamente"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar Exchange Monitor"},
        502: {"model": ErrorResponse, "description": "Exchange Monitor no está disponible o su respuesta no pudo interpretarse"},
        500: {"model": ErrorResponse, "description": "Error al realizar scraping de Exchange Monitor"}
    }
)
async def get_exchange_monitor_currencies():
    """Devuelve en vivo lo que reporta Exchange Monitor (valor propio, promedio y mercados)."""
    exchange_rate = await live_rate_cache.get_or_fetch(
        "exchange_monitor:all",
        c.CACHE_TTL_AGGREGATOR_SECONDS,
        dollar_service.getCurrenciesByExchangeMonitor,
    )
    return api_response(exchange_rate)

# ============================================================================================
#  >> Usar informacion de memoria sobre los mercados
# --------------------------------------------------------------------------------------------

@router.put(
    "/update-currencies",
    tags=["Venezuela | Save Data"],
    dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)],
    summary="Actualiza y persiste las tasas según el Body por mercado",
    description="Persiste en la base de datos lo que indique el **Body por mercado** (máquina de estados, ver `MarketSelection`). Requiere autenticación de escritura mediante firma de Upstash QStash (`Upstash-Signature`) o `Authorization: Bearer <UPDATE_API_KEY>`. Solo aplican los modos **en vivo** (`solo-dolar`, `todas`, `average`, `ambas`, `own`, `own+monitor`); los modos de BD (`bd-*`) no son válidos aquí (persiste datos frescos). Un mercado **no mencionado** se trata como `off`. Ejecuta los fetch en paralelo y guarda tasas y fechas de plataforma (BCV/Exchange Monitor).",
    response_model=BaseResponse[UpdateCurrenciesResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Base de datos actualizada correctamente",
    responses={
        200: {"model": BaseResponse[UpdateCurrenciesResponseData], "description": "Base de datos actualizada correctamente"},
        207: {"model": BaseResponse[UpdateCurrenciesResponseData], "description": "Actualización parcial: algunas fuentes se actualizaron y otras fallaron"},
        401: {"model": ErrorResponse, "description": "No autorizado (firma QStash o Bearer token inválido o ausente)"},
        429: {"model": ErrorResponse, "description": "Demasiadas peticiones de escritura"},
        422: {"model": ErrorResponse, "description": "Body inválido (modo no permitido para el mercado, o modo 'bd-*' en update)"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado durante la actualización masiva"},
        502: {"model": ErrorResponse, "description": "Alguna de las fuentes seleccionadas no está disponible o respondió con un error"},
        500: {"model": ErrorResponse, "description": "Error durante el proceso de actualización y guardado"}
    }
)
async def update_currencies(selection: MarketSelection, response: Response):
    """Persiste las tasas frescas de las fuentes según el Body por mercado.

    Los modos de BD (`bd-*`) no tienen sentido al persistir datos en vivo: si el
    Body los incluye, se rechaza con 422. La orquestación (fetch en paralelo,
    filtrado por modo, persistencia) vive en el servicio (`update_from_selection`).
    """
    db_markets = sorted(m.value for m, mode in selection.active().items() if mode in DB_MODES)
    if db_markets:
        raise HTTPException(
            status_code=422,
            detail=("Los modos 'bd-*' no son válidos en update-currencies (persiste datos en vivo). "
                    "Mercados afectados: " + ", ".join(db_markets) + "."),
        )
    result = await dollar_service.update_from_selection(selection)
    for market in result.get("succeeded_markets", []):
        live_rate_cache.invalidate_prefix(f"{market}:")
    if result.get("failed_markets"):
        failed = result["failed_markets"]
        failed_names = sorted(
            str(item.get("market", item)) if isinstance(item, dict) else str(item)
            for item in (failed.keys() if isinstance(failed, dict) else failed)
        )
        await dispatch_alert(
            AlertEvent(
                source=",".join(failed_names),
                error_type="PartialUpdateFailure",
                message="Actualización parcial: fallaron fuentes en update-currencies",
                severity="warning",
                endpoint="PUT /api/v1/venezuela/update-currencies",
                details={"failed_markets": failed},
            )
        )
        response.status_code = status.HTTP_207_MULTI_STATUS
        return api_response(
            result,
            status=c.STATUS_PARTIAL_MSG,
            message=c.STATUS_PARTIAL_DETAILS,
        )
    return api_response(result)
    
@router.post(
    "/saved-currencies",
    tags=["Venezuela | Save Data"],
    summary="Recupera tasas (BD y/o en vivo) según el Body por mercado",
    description="Devuelve, por mercado, lo que indique el **Body** (máquina de estados, ver `MarketSelection`): los modos `bd-*` leen de la **BD** (última fila por code+platform, filtros en SQL) y los modos en vivo hacen **fetch** y calculan el ROC vs BD. Un mercado **no mencionado** se trata como `off`. Es **POST** (no GET) porque acepta un Body estructurado (GET-con-body no es fiable entre clientes).",
    response_model=BaseResponse[List[CurrencySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Tasas recuperadas exitosamente",
    responses={
        200: {"model": BaseResponse[List[CurrencySchema]], "description": "Tasas recuperadas exitosamente"},
        422: {"model": ErrorResponse, "description": "Body inválido (modo no permitido para el mercado)"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al recuperar datos"},
        502: {"model": ErrorResponse, "description": "Una fuente en vivo no está disponible o respondió con un error"},
        500: {"model": ErrorResponse, "description": "Error al recuperar los datos"}
    }
)
async def get_saved_currencies(selection: MarketSelection):
    """Retorna las tasas pedidas por mercado (BD y/o en vivo) según el Body.

    La orquestación (lectura de BD acotada por SQL, fetch en vivo con ROC y
    concatenación) vive en el servicio (`read_from_selection`).
    """
    results = await dollar_service.read_from_selection(selection)
    return api_response(results)