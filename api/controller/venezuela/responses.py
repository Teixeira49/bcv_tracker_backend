"""Constructores DRY para bloques OpenAPI ``responses={}`` de los sub-routers de Venezuela."""

from typing import Any, Dict

from api.schemas.schemas import BaseResponse, ErrorResponse


def live_responses(
    data_model: Any,
    *,
    ok: str,
    timeout: str,
    unavailable: str,
    error: str,
) -> Dict[int | str, Dict[str, Any]]:
    """Construye el mapa ``responses`` estándar para endpoints GET en vivo."""
    return {
        200: {"model": BaseResponse[data_model], "description": ok},
        408: {"model": ErrorResponse, "description": timeout},
        502: {"model": ErrorResponse, "description": unavailable},
        500: {"model": ErrorResponse, "description": error},
    }


def write_responses(
    data_model: Any,
    *,
    ok: str,
    invalid: str,
    timeout: str,
    unavailable: str,
    error: str,
    partial: str | None = None,
) -> Dict[int | str, Dict[str, Any]]:
    """Construye el mapa ``responses`` estándar para endpoints PUT protegidos."""
    mapping: Dict[int | str, Dict[str, Any]] = {
        200: {"model": BaseResponse[data_model], "description": ok},
        401: {
            "model": ErrorResponse,
            "description": "No autorizado (firma QStash o Bearer token inválido o ausente)",
        },
        429: {"model": ErrorResponse, "description": "Demasiadas peticiones de escritura"},
        422: {"model": ErrorResponse, "description": invalid},
        408: {"model": ErrorResponse, "description": timeout},
        502: {"model": ErrorResponse, "description": unavailable},
        500: {"model": ErrorResponse, "description": error},
    }
    if partial is not None:
        mapping[207] = {"model": BaseResponse[data_model], "description": partial}
    return mapping
