from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from typing import Dict, List
from api.schemas.schemas import BaseResponse, CurrencySchema, BcvResponseData, AllCurrenciesResponseData, UpdateCurrenciesResponseData, ErrorResponse
from api.schemas.market_request import ALLOWED_MODES, DB_MODES, MarketMode, MarketName, MarketSelection

from api.core.alerts import AlertEvent, dispatch_alert
from api.core.auth.rate_limit import enforce_write_rate_limit
from api.core.auth.write_auth import verify_write_access
from api.core.dependencies import get_dollar_service
from api.core.response.response_wrapper import api_response
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c

# El prefijo de versión (`/api/v1`) lo aporta main.py al incluir el router
# (ver Constants.API_V1_STR). Aquí solo declaramos el segmento de dominio por
# país (`/venezuela`), pensado para escalar a otros países (ej. `/argentina`)
# bajo la misma versión. Resultado final: `/api/v1/venezuela/...`.
router = APIRouter(prefix="/venezuela")

dollar_service = DollarService() # Singleton de compatibilidad enlazado en app.state

# ============================================================================================
#  >> Obtener informacion de dolares inmediata de distintos mercados
# --------------------------------------------------------------------------------------------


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
async def get_all_currencies(
    averaged: bool = Query(False),
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve en vivo las tasas de todas las fuentes, consultadas en paralelo.

    Con ``averaged=True`` promedia compra/venta de Binance y Bybit por activo.
    Usa la caché TTL en memoria por fuente para evitar I/O redundante.
    """
    return api_response(await service.get_cached_all_currencies(averaged=averaged))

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
async def get_bcv_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve en vivo todas las tasas oficiales del BCV con su fecha de vigencia."""
    exchange_rate = await service.get_cached_bcv_currencies()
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
async def get_bcv_with_memory(
    update: bool = Query(False),
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve las tasas del BCV desde la BD, o en vivo si ``update=True``."""
    if update:
        data = await service.get_cached_bcv_currencies()
        return api_response(data)
    else:
        return api_response(await service.get_stored_bcv_data())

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
async def get_bcv_dollar(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve únicamente la tasa oficial del dólar (USD) del BCV."""
    exchange_rate = await service.get_cached_bcv_dollar()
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
async def get_yadio_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve las tasas de Yadio.io (dólar y euro paralelos, y bitcoin)."""
    exchange_rate = await service.get_cached_yadio_currencies()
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
async def get_yadio_dollar(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve únicamente la tasa del dólar paralelo (USD/VES) de Yadio.io."""
    exchange_rate = await service.get_cached_yadio_dollar()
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
async def get_binance_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve las 4 tasas de Binance P2P (compra/venta de USDT y USDC)."""
    data = await service.get_cached_binance_currencies(averaged=False)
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
async def get_binance_averaged(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve el promedio compra/venta de USDT y USDC en Binance P2P."""
    data = await service.get_cached_binance_currencies(averaged=True)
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
async def get_bybit_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve las tasas de Bybit P2P (USDT/USDC), omitiendo pares sin ofertas."""
    data = await service.get_cached_bybit_currencies(averaged=False)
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
async def get_bybit_averaged(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve el promedio compra/venta de USDT y USDC en Bybit P2P."""
    data = await service.get_cached_bybit_currencies(averaged=True)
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
async def get_okx_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve en vivo las tasas de compra/venta de USDT y USDC en OKX P2P."""
    data = await service.get_cached_okx_currencies(averaged=False)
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
async def get_okx_averaged(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve el promedio compra/venta de USDT y USDC en OKX P2P."""
    data = await service.get_cached_okx_currencies(averaged=True)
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
async def get_bitget_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve en vivo las tasas de compra/venta de USDT y USDC en Bitget P2P."""
    data = await service.get_cached_bitget_currencies(averaged=False)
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
async def get_bitget_averaged(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve el promedio compra/venta de USDT y USDC en Bitget P2P."""
    data = await service.get_cached_bitget_currencies(averaged=True)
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
async def get_dolarapi_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve el dólar oficial y paralelo (USD/VES) que reporta DolarAPI."""
    exchange_rate = await service.get_cached_dolarapi_currencies()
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
async def get_airtm_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve las tasas de compra y venta del dólar (USD/VES) de Airtm."""
    exchange_rate = await service.get_cached_airtm_currencies(averaged=False)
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
async def get_airtm_averaged(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve el promedio compra/venta del dólar (USD/VES) en Airtm."""
    data = await service.get_cached_airtm_currencies(averaged=True)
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
async def get_exchange_monitor_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve en vivo lo que reporta Exchange Monitor (valor propio, promedio y mercados)."""
    exchange_rate = await service.get_cached_exchange_monitor_currencies()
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
async def update_currencies(
    selection: MarketSelection,
    response: Response,
    service: DollarService = Depends(get_dollar_service),
):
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
    result = await service.update_from_selection(selection)
    for market in result.get("succeeded_markets", []):
        service.invalidate_market_cache(market)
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


_DEFAULT_LIVE_MODE_BY_MARKET: Dict[MarketName, MarketMode] = {
    MarketName.BCV: MarketMode.LIVE_ALL,
    MarketName.YADIO: MarketMode.LIVE_ALL,
    MarketName.AIRTM: MarketMode.LIVE_ALL,
    MarketName.DOLARAPI: MarketMode.LIVE_ALL,
    MarketName.BINANCE: MarketMode.BOTH,
    MarketName.BYBIT: MarketMode.BOTH,
    MarketName.OKX: MarketMode.BOTH,
    MarketName.BITGET: MarketMode.BOTH,
    MarketName.EXCHANGE_MONITOR: MarketMode.EM_OWN_MONITOR,
}

_LIVE_MODE_FALLBACK_ORDER = (
    MarketMode.LIVE_ALL,
    MarketMode.BOTH,
    MarketMode.EM_OWN_MONITOR,
    MarketMode.LIVE_DOLLAR,
    MarketMode.AVERAGE,
    MarketMode.EM_OWN,
)


def _default_live_mode_for(market: MarketName) -> MarketMode:
    """Resuelve el modo de persistencia en vivo por defecto para ``market``."""
    configured = _DEFAULT_LIVE_MODE_BY_MARKET.get(market)
    if configured is not None:
        return configured
    allowed = ALLOWED_MODES.get(market, frozenset())
    for candidate in _LIVE_MODE_FALLBACK_ORDER:
        if candidate in allowed:
            return candidate
    raise HTTPException(
        status_code=422,
        detail=f"El mercado '{market.value}' no tiene un modo en vivo configurable.",
    )


@router.put(
    "/update-currencies/{market}",
    tags=["Venezuela | Save Data"],
    dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)],
    summary="Actualiza y persiste las tasas de un único mercado",
    description="Consulta en vivo y persiste en la base de datos únicamente las tasas del mercado indicado en `{market}` (`MarketName`), incluyendo su `source_date` cuando aplica (BCV y Exchange Monitor), e invalida su caché TTL en memoria. Requiere autenticación de escritura mediante firma de Upstash QStash (`Upstash-Signature`) o `Authorization: Bearer <UPDATE_API_KEY>`.",
    response_model=BaseResponse[UpdateCurrenciesResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Tasas del mercado actualizadas correctamente",
    responses={
        200: {"model": BaseResponse[UpdateCurrenciesResponseData], "description": "Tasas del mercado actualizadas correctamente"},
        401: {"model": ErrorResponse, "description": "No autorizado (firma QStash o Bearer token inválido o ausente)"},
        429: {"model": ErrorResponse, "description": "Demasiadas peticiones de escritura"},
        422: {"model": ErrorResponse, "description": "Mercado inválido o no soportado en `MarketName`"},
        408: {"model": ErrorResponse, "description": "Tiempo de espera agotado al consultar el mercado seleccionado"},
        502: {"model": ErrorResponse, "description": "El mercado seleccionado no está disponible o respondió con un error"},
        500: {"model": ErrorResponse, "description": "Error durante el proceso de actualización y guardado del mercado"},
    },
)
async def update_currency_by_market(
    market: MarketName,
    service: DollarService = Depends(get_dollar_service),
):
    """Persiste las tasas en vivo únicamente para el mercado especificado en la ruta."""
    default_mode = _default_live_mode_for(market)
    selection = MarketSelection(markets={market: default_mode})
    result = await service.update_from_selection(selection)
    service.invalidate_market_cache(market.value)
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
async def get_saved_currencies(
    selection: MarketSelection,
    service: DollarService = Depends(get_dollar_service),
):
    """Retorna las tasas pedidas por mercado (BD y/o en vivo) según el Body.

    La orquestación (lectura de BD acotada por SQL, fetch en vivo con ROC y
    concatenación) vive en el servicio (`read_from_selection`).
    """
    results = await service.read_from_selection(selection)
    return api_response(results)