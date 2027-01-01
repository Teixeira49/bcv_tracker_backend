"""Sub-router de lectura en vivo de tasas de Venezuela (issue #181)."""

from typing import List

from fastapi import APIRouter, Depends, Query, status

from api.controller.venezuela.responses import live_responses
from api.core.dependencies import get_dollar_service
from api.core.response.response_wrapper import api_response
from api.schemas.schemas import (
    AllCurrenciesResponseData,
    BaseResponse,
    BcvResponseData,
    CurrencySchema,
)
from api.services.dollar_services import DollarService

router = APIRouter(prefix="/venezuela")


@router.get(
    "",
    tags=["Venezuela | Multi-Fuente"],
    summary="Obtiene todas las tasas de cambio de múltiples fuentes en tiempo real",
    description="Realiza peticiones concurrentes a las fuentes del Banco Central de Venezuela (BCV), Yadio.io, Binance P2P, Bybit P2P y Exchange Monitor para retornar las tasas de cambio vigentes para diversas monedas (USD, EUR, USDT, USDC). Permite promediar los valores de Binance y Bybit mediante el parámetro `averaged`.",
    response_model=BaseResponse[AllCurrenciesResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Tasas de cambio obtenidas exitosamente",
    responses=live_responses(
        AllCurrenciesResponseData,
        ok="Tasas de cambio obtenidas exitosamente",
        timeout="Tiempo de espera agotado al consultar las fuentes externas",
        unavailable="Una de las fuentes externas no está disponible o respondió con un error",
        error="Error al consultar las fuentes externas",
    ),
)
async def get_all_currencies(
    averaged: bool = Query(False),
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve en vivo las tasas de todas las fuentes, consultadas en paralelo."""
    return api_response(await service.get_cached_all_currencies(averaged=averaged))


@router.get(
    "/bcv",
    tags=["Venezuela | BCV"],
    summary="Obtiene todas las tasas oficiales publicadas por el Banco Central de Venezuela (BCV)",
    description="Realiza un scraping del portal oficial del BCV para obtener las tasas de cambio vigentes para el Dólar, Euro, Yuan, Lira y Rublo. Incluye la fecha de vigencia reportada por la institución.",
    response_model=BaseResponse[BcvResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Tasas oficiales del BCV obtenidas exitosamente",
    responses=live_responses(
        BcvResponseData,
        ok="Tasas oficiales del BCV obtenidas exitosamente",
        timeout="Tiempo de espera agotado al intentar acceder al portal del BCV",
        unavailable="El portal del BCV no está disponible o su respuesta no pudo interpretarse",
        error="Error al realizar scraping del portal del BCV",
    ),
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
    responses=live_responses(
        BcvResponseData,
        ok="Tasas del BCV recuperadas exitosamente",
        timeout="Tiempo de espera agotado al consultar los datos del BCV",
        unavailable="El portal del BCV no está disponible o su respuesta no pudo interpretarse",
        error="Error al recuperar datos de la BD o del portal",
    ),
)
async def get_bcv_with_memory(
    update: bool = Query(False),
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve las tasas del BCV desde la BD, o en vivo si ``update=True``."""
    if update:
        data = await service.get_cached_bcv_currencies()
        return api_response(data)
    return api_response(await service.get_stored_bcv_data())


@router.get(
    "/bcv/dollar",
    tags=["Venezuela | BCV"],
    summary="Obtiene el valor específico del Dólar estadounidense según el BCV",
    description="Filtra y retorna únicamente la tasa de cambio oficial del Dólar (USD) publicada por el Banco Central de Venezuela.",
    response_model=BaseResponse[CurrencySchema],
    status_code=status.HTTP_200_OK,
    response_description="Tasa del dólar BCV obtenida exitosamente",
    responses=live_responses(
        CurrencySchema,
        ok="Tasa del dólar BCV obtenida exitosamente",
        timeout="Tiempo de espera agotado al consultar el valor del dólar BCV",
        unavailable="El portal del BCV no está disponible o su respuesta no pudo interpretarse",
        error="Error al obtener el valor del dólar",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Tasas de Yadio.io obtenidas exitosamente",
        timeout="Tiempo de espera agotado al consultar el API de Yadio.io",
        unavailable="La API de Yadio.io no está disponible o su respuesta no pudo interpretarse",
        error="Error al conectar con la API de Yadio.io",
    ),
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
    responses=live_responses(
        CurrencySchema,
        ok="Tasa del dólar paralelo obtenida exitosamente",
        timeout="Tiempo de espera agotado al consultar el dólar en Yadio.io",
        unavailable="La API de Yadio.io no está disponible o su respuesta no pudo interpretarse",
        error="Error al consultar el dólar en Yadio.io",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Tasas de Binance P2P obtenidas exitosamente",
        timeout="Tiempo de espera agotado al consultar Binance P2P",
        unavailable="La API de Binance P2P no está disponible o su respuesta no pudo interpretarse",
        error="Error al consultar la API de Binance P2P",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Promedios de Binance P2P obtenidos exitosamente",
        timeout="Tiempo de espera agotado al promediar tasas de Binance",
        unavailable="La API de Binance P2P no está disponible o su respuesta no pudo interpretarse",
        error="Error al calcular promedios de Binance",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Tasas de Bybit P2P obtenidas exitosamente",
        timeout="Tiempo de espera agotado al consultar Bybit P2P",
        unavailable="La API de Bybit P2P no está disponible o no devolvió ofertas para ningún par",
        error="Error al consultar la API de Bybit P2P",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Promedios de Bybit P2P obtenidos exitosamente",
        timeout="Tiempo de espera agotado al promediar tasas de Bybit",
        unavailable="La API de Bybit P2P no está disponible o no devolvió ofertas para ningún par",
        error="Error al calcular promedios de Bybit",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Tasas de OKX P2P obtenidas exitosamente",
        timeout="Tiempo de espera agotado al consultar OKX P2P",
        unavailable="La API de OKX P2P no está disponible o no devolvió ofertas para ningún par",
        error="Error al consultar la API de OKX P2P",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Promedios de OKX P2P obtenidos exitosamente",
        timeout="Tiempo de espera agotado al promediar tasas de OKX",
        unavailable="La API de OKX P2P no está disponible o no devolvió ofertas para ningún par",
        error="Error al calcular promedios de OKX",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Tasas de Bitget P2P obtenidas exitosamente",
        timeout="Tiempo de espera agotado al consultar Bitget P2P",
        unavailable="La API de Bitget P2P no está disponible o no devolvió ofertas para ningún par",
        error="Error al consultar la API de Bitget P2P",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Promedios de Bitget P2P obtenidos exitosamente",
        timeout="Tiempo de espera agotado al promediar tasas de Bitget",
        unavailable="La API de Bitget P2P no está disponible o no devolvió ofertas para ningún par",
        error="Error al calcular promedios de Bitget",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Tasas de DolarAPI obtenidas exitosamente",
        timeout="Tiempo de espera agotado al consultar DolarAPI",
        unavailable="La API de DolarAPI no está disponible o no devolvió tasas usables",
        error="Error al consultar la API de DolarAPI",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Tasas de Airtm obtenidas exitosamente",
        timeout="Tiempo de espera agotado al consultar Airtm",
        unavailable="La fuente Airtm no está disponible o no devolvió el par USD/VES",
        error="Error al consultar las tasas de Airtm",
    ),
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
    responses=live_responses(
        List[CurrencySchema],
        ok="Promedio de Airtm obtenido exitosamente",
        timeout="Tiempo de espera agotado al promediar tasas de Airtm",
        unavailable="La fuente Airtm no está disponible o no devolvió el par USD/VES",
        error="Error al calcular el promedio de Airtm",
    ),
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
    responses=live_responses(
        BcvResponseData,
        ok="Tasas de Exchange Monitor obtenidas exitosamente",
        timeout="Tiempo de espera agotado al consultar Exchange Monitor",
        unavailable="Exchange Monitor no está disponible o su respuesta no pudo interpretarse",
        error="Error al realizar scraping de Exchange Monitor",
    ),
)
async def get_exchange_monitor_currencies(
    service: DollarService = Depends(get_dollar_service),
):
    """Devuelve en vivo lo que reporta Exchange Monitor (valor propio, promedio y mercados)."""
    exchange_rate = await service.get_cached_exchange_monitor_currencies()
    return api_response(exchange_rate)
