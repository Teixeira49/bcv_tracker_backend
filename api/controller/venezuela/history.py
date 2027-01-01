"""Sub-router de consulta de serie temporal histórica de Venezuela (issues #14, #181)."""

import asyncio
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query, status

from api.core.response.response_wrapper import api_response
from api.db.repositories import currency_repository
from api.schemas.schemas import (
    BaseResponse,
    CurrencyHistorySchema,
    ErrorResponse,
    PaginationMeta,
)
from api.utils.constants.constants import Constants as c

router = APIRouter(prefix="/venezuela")

_VALID_VARIANTS = frozenset(
    {c.VARIANT_NA, c.VARIANT_BUY, c.VARIANT_SELL, c.VARIANT_AVERAGE}
)
_VALID_MARKET_TYPES = frozenset(
    {c.MARKET_TYPE_NA, c.MARKET_TYPE_OFFICIAL, c.MARKET_TYPE_PARALLEL}
)


@router.get(
    "/history",
    tags=["Venezuela | Save Data"],
    summary="Consulta el histórico paginado de tasas cambiarias",
    description=(
        "Retorna la serie temporal append-only almacenada en `currency_history`, "
        "ordenada de más reciente a más antigua (`recorded_at DESC, id DESC`), con "
        "filtros opcionales por moneda, plataforma (slug o nombre), variante, "
        "tipo de mercado y rango de fechas (`start_date`/`end_date`)."
    ),
    response_model=BaseResponse[List[CurrencyHistorySchema]],
    status_code=status.HTTP_200_OK,
    response_description="Histórico de tasas paginado obtenido exitosamente",
    responses={
        200: {
            "model": BaseResponse[List[CurrencyHistorySchema]],
            "description": "Histórico de tasas paginado obtenido exitosamente",
        },
        422: {
            "model": ErrorResponse,
            "description": "Parámetros de filtro o paginación inválidos",
        },
        500: {
            "model": ErrorResponse,
            "description": "Error al consultar el histórico en la base de datos",
        },
    },
)
async def get_currency_history(
    code: Optional[str] = Query(
        None, description="Código ISO o ticker de moneda (ej. USD, EUR, USDT)"
    ),
    platform: Optional[str] = Query(
        None,
        description="Slug (ej. bcv, binance) o nombre de plataforma (case-insensitive)",
    ),
    variant: Optional[str] = Query(
        None, description="Variante de cotización: na, buy, sell o average"
    ),
    market_type: Optional[str] = Query(
        None, description="Tipo de mercado: official, parallel o na"
    ),
    start_date: Optional[datetime] = Query(
        None, description="Fecha/hora inicial inclusiva en formato ISO-8601"
    ),
    end_date: Optional[datetime] = Query(
        None, description="Fecha/hora final inclusiva en formato ISO-8601"
    ),
    page: int = Query(1, ge=1, description="Número de página (1-indexed)"),
    size: int = Query(10, ge=1, le=100, description="Cantidad de registros por página"),
):
    """Consulta la serie temporal paginada de ``currency_history``."""
    normalized_variant: Optional[str] = None
    if variant is not None:
        normalized_variant = variant.strip().lower()
        if normalized_variant not in _VALID_VARIANTS:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Variante inválida '{variant}'. Valores permitidos: "
                    f"{', '.join(sorted(_VALID_VARIANTS))}."
                ),
            )

    normalized_market_type: Optional[str] = None
    if market_type is not None:
        normalized_market_type = market_type.strip().lower()
        if normalized_market_type not in _VALID_MARKET_TYPES:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"market_type inválido '{market_type}'. Valores permitidos: "
                    f"{', '.join(sorted(_VALID_MARKET_TYPES))}."
                ),
            )

    normalized_start = (
        currency_repository.normalize_to_caracas_naive(start_date)
        if start_date is not None
        else None
    )
    normalized_end = (
        currency_repository.normalize_to_caracas_naive(end_date)
        if end_date is not None
        else None
    )
    if (
        normalized_start is not None
        and normalized_end is not None
        and normalized_start > normalized_end
    ):
        raise HTTPException(
            status_code=422,
            detail="start_date no puede ser posterior a end_date.",
        )

    items, total = await asyncio.to_thread(
        currency_repository.get_currency_history,
        code=code,
        platform=platform,
        variant=normalized_variant,
        market_type=normalized_market_type,
        start_date=normalized_start,
        end_date=normalized_end,
        page=page,
        size=size,
    )
    total_pages = (total + size - 1) // size if total > 0 else 0
    meta = PaginationMeta(
        page=page,
        size=size,
        total=total,
        total_pages=total_pages,
    )
    return api_response(items, meta=meta.model_dump())
