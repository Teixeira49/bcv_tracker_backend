"""Schemas Pydantic v2 y validación por tópico para ``/api/v1/admin/settings``."""

import json
import re
from typing import Any, Dict, Literal, Optional, Type, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

TOPIC_REGEX = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MAX_CONFIG_BYTES = 16_384


def validate_topic_name(topic: str) -> str:
    """Normaliza y valida el formato del tópico (``^[a-z0-9][a-z0-9._-]{0,63}$``)."""
    if not isinstance(topic, str):
        raise ValueError("El tópico debe ser una cadena de texto.")
    cleaned = topic.strip().lower()
    if not TOPIC_REGEX.fullmatch(cleaned):
        raise ValueError(
            "Tópico inválido: usa 1-64 caracteres [a-z0-9._-] iniciando por letra o dígito."
        )
    return cleaned


class EmailAlertConfigSchema(BaseModel):
    """Configuración esperada para el tópico ``alerts.email``."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., description="Dirección de correo destino para alertas.")
    from_email: Optional[str] = Field(
        default=None,
        max_length=254,
        description="Remitente opcional (ej. 'Alerts <alertas@tudominio.com>'). Si se omite, usa el remitente por defecto.",
    )
    min_severity: Literal["warning", "error", "critical"] = Field(
        default="error",
        description="Severidad mínima para disparar notificación.",
    )
    cooldown_seconds: int = Field(
        default=300,
        ge=0,
        le=86_400,
        description="Ventana anti-spam en segundos entre alertas equivalentes.",
    )

    @field_validator("email")
    @classmethod
    def _validate_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned or len(cleaned) > 254 or not EMAIL_REGEX.fullmatch(cleaned):
            raise ValueError("Dirección de correo inválida.")
        return cleaned

    @field_validator("from_email")
    @classmethod
    def _validate_from_email(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if "\r" in value or "\n" in value:
            raise ValueError("Remitente inválido.")
        cleaned = value.strip()
        if not cleaned:
            return None
        match = re.fullmatch(r"[^<>]+\s*<([^<>]+)>", cleaned)
        addr = match.group(1).strip() if match else cleaned
        if not EMAIL_REGEX.fullmatch(addr):
            raise ValueError("Dirección de remitente inválida.")
        return cleaned


class TelegramAlertConfigSchema(BaseModel):
    """Configuración esperada para el tópico ``alerts.telegram``."""

    model_config = ConfigDict(extra="forbid")

    chat_id: Union[str, int] = Field(..., description="ID del chat o canal destino en Telegram.")
    min_severity: Literal["warning", "error", "critical"] = Field(
        default="error",
        description="Severidad mínima para disparar notificación.",
    )
    cooldown_seconds: int = Field(
        default=300,
        ge=0,
        le=86_400,
        description="Ventana anti-spam en segundos entre alertas equivalentes.",
    )

    @field_validator("chat_id")
    @classmethod
    def _validate_chat_id(cls, value: Union[str, int]) -> str:
        if isinstance(value, bool):
            raise ValueError("chat_id no puede ser booleano.")
        cleaned = str(value).strip()
        if not cleaned:
            raise ValueError("chat_id no puede estar vacío.")
        return cleaned


TOPIC_CONFIG_SCHEMAS: Dict[str, Type[BaseModel]] = {
    "alerts.email": EmailAlertConfigSchema,
    "alerts.telegram": TelegramAlertConfigSchema,
}


def validate_topic_config(topic: str, config: Dict[str, Any]) -> Dict[str, Any]:
    """Valida tamaño JSON (<= 16 KB) y esquema específico si el tópico es conocido."""
    if not isinstance(config, dict):
        raise ValueError("El campo 'config' debe ser un objeto JSON.")

    encoded = json.dumps(config, allow_nan=False).encode("utf-8")
    if len(encoded) > MAX_CONFIG_BYTES:
        raise ValueError(
            f"El payload 'config' excede el máximo permitido ({MAX_CONFIG_BYTES} bytes)."
        )

    schema_cls = TOPIC_CONFIG_SCHEMAS.get(topic)
    if schema_cls is not None:
        return schema_cls.model_validate(config).model_dump()
    return dict(config)


class SettingUpsertRequest(BaseModel):
    """Body para crear o actualizar un setting por tópico."""

    model_config = ConfigDict(extra="forbid")

    config: Dict[str, Any] = Field(..., description="Payload JSON de configuración para el tópico.")
    enabled: bool = Field(default=True, description="Flag de encendido/apagado.")
    description: Optional[str] = Field(
        default=None,
        max_length=255,
        description="Descripción opcional del tópico.",
    )


class SettingToggleRequest(BaseModel):
    """Body para activar o desactivar un tópico existente."""

    model_config = ConfigDict(extra="forbid")

    enabled: bool = Field(..., description="Nuevo estado del flag enabled.")


class SettingResponseSchema(BaseModel):
    """Representación pública (administrativa) de un registro en ``app_settings``."""

    id: int
    topic: str
    enabled: bool
    config: Dict[str, Any]
    description: Optional[str] = None
    createDate: Optional[str] = None
    updateDate: Optional[str] = None


class SettingDeleteResponseSchema(BaseModel):
    """Resultado de eliminar un tópico de ``app_settings``."""

    topic: str
    deleted: bool
