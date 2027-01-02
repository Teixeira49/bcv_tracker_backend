"""Controller administrativo protegido para gestionar ``app_settings`` por tópico."""

import asyncio
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError

from api.core.auth.rate_limit import enforce_write_rate_limit
from api.core.auth.write_auth import verify_write_access
from api.core.response.response_wrapper import api_response
from api.schemas.schemas import BaseResponse, ErrorResponse
from api.schemas.setting_schemas import (
    SettingDeleteResponseSchema,
    SettingResponseSchema,
    SettingToggleRequest,
    SettingUpsertRequest,
    validate_topic_config,
    validate_topic_name,
)
from api.services import settings_service

router = APIRouter(
    prefix="/admin/settings",
    tags=["Admin | Settings"],
    dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)],
)

_AUTH_RESPONSE = {
    401: {
        "model": ErrorResponse,
        "description": "No autorizado (firma QStash o Bearer token inválido o ausente)",
    },
    429: {
        "model": ErrorResponse,
        "description": "Demasiadas peticiones de escritura",
    },
}


def _parse_topic_or_422(topic: str) -> str:
    try:
        return validate_topic_name(topic)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "",
    summary="Lista todas las configuraciones internas",
    description="Devuelve todos los tópicos almacenados en `app_settings` ordenados alfabéticamente. Requiere autenticación administrativa (`Upstash-Signature` o `Authorization: Bearer <UPDATE_API_KEY>`).",
    response_model=BaseResponse[List[SettingResponseSchema]],
    status_code=status.HTTP_200_OK,
    responses={**_AUTH_RESPONSE},
)
async def list_all_settings():
    """Devuelve la lista completa de settings configurados por tópico."""
    items = await asyncio.to_thread(settings_service.list_settings)
    return api_response(items)


@router.get(
    "/{topic}",
    summary="Obtiene la configuración de un tópico",
    description="Recupera un setting específico de `app_settings` por su nombre de tópico. Requiere autenticación administrativa.",
    response_model=BaseResponse[SettingResponseSchema],
    status_code=status.HTTP_200_OK,
    responses={
        **_AUTH_RESPONSE,
        404: {"model": ErrorResponse, "description": "Tópico no encontrado"},
        422: {"model": ErrorResponse, "description": "Nombre de tópico inválido"},
    },
)
async def get_setting_by_topic(topic: str):
    """Obtiene el setting correspondiente al ``topic`` indicado."""
    normalized = _parse_topic_or_422(topic)
    item = await asyncio.to_thread(settings_service.get_setting, normalized)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe configuración para el tópico '{normalized}'.",
        )
    return api_response(item)


@router.put(
    "/{topic}",
    summary="Crea o actualiza la configuración de un tópico",
    description="Crea o reemplaza la configuración JSON (`config`), flag `enabled` y `description` de un tópico. Valida el esquema de tópicos conocidos (`alerts.email`, `alerts.telegram`). Requiere autenticación administrativa.",
    response_model=BaseResponse[SettingResponseSchema],
    status_code=status.HTTP_200_OK,
    responses={
        **_AUTH_RESPONSE,
        422: {"model": ErrorResponse, "description": "Tópico o payload de configuración inválido"},
    },
)
async def upsert_setting_by_topic(topic: str, body: SettingUpsertRequest):
    """Crea o actualiza un setting validando tópico y estructura del JSON."""
    normalized = _parse_topic_or_422(topic)
    try:
        validated_config = validate_topic_config(normalized, body.config)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    saved = await asyncio.to_thread(
        settings_service.upsert_setting,
        normalized,
        validated_config,
        body.enabled,
        body.description,
    )
    return api_response(saved)


@router.patch(
    "/{topic}/enabled",
    summary="Enciende o apaga un tópico",
    description="Actualiza únicamente el flag `enabled` de un tópico existente en `app_settings`. Requiere autenticación administrativa.",
    response_model=BaseResponse[SettingResponseSchema],
    status_code=status.HTTP_200_OK,
    responses={
        **_AUTH_RESPONSE,
        404: {"model": ErrorResponse, "description": "Tópico no encontrado"},
        422: {"model": ErrorResponse, "description": "Nombre de tópico inválido"},
    },
)
async def toggle_setting_enabled(topic: str, body: SettingToggleRequest):
    """Activa o desactiva un setting existente sin alterar su payload JSON."""
    normalized = _parse_topic_or_422(topic)
    updated = await asyncio.to_thread(settings_service.set_enabled, normalized, body.enabled)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe configuración para el tópico '{normalized}'.",
        )
    return api_response(updated)


@router.delete(
    "/{topic}",
    summary="Elimina la configuración de un tópico",
    description="Elimina un registro de `app_settings` por nombre de tópico. Requiere autenticación administrativa.",
    response_model=BaseResponse[SettingDeleteResponseSchema],
    status_code=status.HTTP_200_OK,
    responses={
        **_AUTH_RESPONSE,
        404: {"model": ErrorResponse, "description": "Tópico no encontrado"},
        422: {"model": ErrorResponse, "description": "Nombre de tópico inválido"},
    },
)
async def delete_setting_by_topic(topic: str):
    """Elimina el setting asociado al ``topic`` indicado."""
    normalized = _parse_topic_or_422(topic)
    deleted = await asyncio.to_thread(settings_service.delete_setting, normalized)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No existe configuración para el tópico '{normalized}'.",
        )
    return api_response({"topic": normalized, "deleted": True})
