"""Sub-router de sincronización y lectura desde BD de tasas de Venezuela (issue #181)."""

from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, Response, status

from api.controller.venezuela.responses import live_responses, write_responses
from api.core.alerts import AlertEvent, dispatch_alert
from api.core.auth.rate_limit import enforce_write_rate_limit
from api.core.auth.write_auth import verify_write_access
from api.core.dependencies import get_dollar_service
from api.core.response.response_wrapper import api_response
from api.schemas.market_request import (
    ALLOWED_MODES,
    DB_MODES,
    MarketMode,
    MarketName,
    MarketSelection,
)
from api.schemas.schemas import (
    BaseResponse,
    CurrencySchema,
    ErrorResponse,
    UpdateCurrenciesResponseData,
)
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c

router = APIRouter(prefix="/venezuela")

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
    "/update-currencies",
    tags=["Venezuela | Save Data"],
    dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)],
    summary="Actualiza y persiste las tasas según el Body por mercado",
    description="Persiste en la base de datos lo que indique el **Body por mercado** (máquina de estados, ver `MarketSelection`). Requiere autenticación de escritura mediante firma de Upstash QStash (`Upstash-Signature`) o `Authorization: Bearer <UPDATE_API_KEY>`. Solo aplican los modos **en vivo** (`solo-dolar`, `todas`, `average`, `ambas`, `own`, `own+monitor`); los modos de BD (`bd-*`) no son válidos aquí (persiste datos frescos). Un mercado **no mencionado** se trata como `off`. Ejecuta los fetch en paralelo y guarda tasas y fechas de plataforma (BCV/Exchange Monitor).",
    response_model=BaseResponse[UpdateCurrenciesResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Base de datos actualizada correctamente",
    responses=write_responses(
        UpdateCurrenciesResponseData,
        ok="Base de datos actualizada correctamente",
        partial="Actualización parcial: algunas fuentes se actualizaron y otras fallaron",
        invalid="Body inválido (modo no permitido para el mercado, o modo 'bd-*' en update)",
        timeout="Tiempo de espera agotado durante la actualización masiva",
        unavailable="Alguna de las fuentes seleccionadas no está disponible o respondió con un error",
        error="Error durante el proceso de actualización y guardado",
    ),
)
async def update_currencies(
    selection: MarketSelection,
    response: Response,
    service: DollarService = Depends(get_dollar_service),
):
    """Persiste las tasas frescas de las fuentes según el Body por mercado."""
    db_markets = sorted(m.value for m, mode in selection.active().items() if mode in DB_MODES)
    if db_markets:
        raise HTTPException(
            status_code=422,
            detail=(
                "Los modos 'bd-*' no son válidos en update-currencies (persiste datos en vivo). "
                "Mercados afectados: " + ", ".join(db_markets) + "."
            ),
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


@router.put(
    "/update-currencies/{market}",
    tags=["Venezuela | Save Data"],
    dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)],
    summary="Actualiza y persiste las tasas de un único mercado",
    description="Consulta en vivo y persiste en la base de datos únicamente las tasas del mercado indicado en `{market}` (`MarketName`), incluyendo su `source_date` cuando aplica (BCV y Exchange Monitor), e invalida su caché TTL en memoria. Requiere autenticación de escritura mediante firma de Upstash QStash (`Upstash-Signature`) o `Authorization: Bearer <UPDATE_API_KEY>`.",
    response_model=BaseResponse[UpdateCurrenciesResponseData],
    status_code=status.HTTP_200_OK,
    response_description="Tasas del mercado actualizadas correctamente",
    responses=write_responses(
        UpdateCurrenciesResponseData,
        ok="Tasas del mercado actualizadas correctamente",
        invalid="Mercado inválido o no soportado en `MarketName`",
        timeout="Tiempo de espera agotado al consultar el mercado seleccionado",
        unavailable="El mercado seleccionado no está disponible o respondió con un error",
        error="Error durante el proceso de actualización y guardado del mercado",
    ),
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
        **live_responses(
            List[CurrencySchema],
            ok="Tasas recuperadas exitosamente",
            timeout="Tiempo de espera agotado al recuperar datos",
            unavailable="Una fuente en vivo no está disponible o respondió con un error",
            error="Error al recuperar los datos",
        ),
        422: {"model": ErrorResponse, "description": "Body inválido (modo no permitido para el mercado)"},
    },
)
async def get_saved_currencies(
    selection: MarketSelection,
    service: DollarService = Depends(get_dollar_service),
):
    """Retorna las tasas pedidas por mercado (BD y/o en vivo) según el Body."""
    results = await service.read_from_selection(selection)
    return api_response(results)
