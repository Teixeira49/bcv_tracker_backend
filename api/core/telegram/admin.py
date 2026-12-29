"""Resolución de administradores del bot de Telegram desde ``app_settings`` (issue #171)."""

import asyncio
from typing import Any, FrozenSet, Optional, Set, Tuple

from api.core.cache.ttl_cache import TTLCache
from api.core.logging.logger import get_logger
from api.services import settings_service

logger = get_logger("telegram.admin")

TELEGRAM_ADMINS_TOPIC = "telegram.admins"
TELEGRAM_ALERTS_TOPIC = "alerts.telegram"
ADMIN_CACHE_KEY = "telegram:admin_chat_ids"
ADMIN_CACHE_TTL_SECONDS = 900.0  # 15 minutos

_admin_cache = TTLCache(max_entries=4)


def clear_admin_cache() -> None:
    """Limpia la caché TTL de administradores (útil en tests)."""
    _admin_cache.clear()


def _normalize_chat_id(value: Any) -> Optional[str]:
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    return text if text else None


def _extract_ids_from_value(raw: Any) -> Set[str]:
    ids: Set[str] = set()
    if raw is None or isinstance(raw, bool):
        return ids
    if isinstance(raw, str):
        for part in raw.split(","):
            norm = _normalize_chat_id(part)
            if norm:
                ids.add(norm)
        return ids
    if isinstance(raw, (list, tuple, set, frozenset)):
        for item in raw:
            norm = _normalize_chat_id(item)
            if norm:
                ids.add(norm)
        return ids
    norm = _normalize_chat_id(raw)
    if norm:
        ids.add(norm)
    return ids


def _load_admin_chat_ids_sync() -> Tuple[FrozenSet[str], bool]:
    """Carga ``(chat_ids, cacheable)`` desde ``app_settings`` en modo *fail-closed*."""
    try:
        admins_setting = settings_service.get_setting(TELEGRAM_ADMINS_TOPIC)
    except Exception as exc:
        logger.warning(
            "Error leyendo '%s' para validar admin Telegram: %s",
            TELEGRAM_ADMINS_TOPIC,
            exc,
            extra={"skip_alert": True},
        )
        return frozenset(), False

    if admins_setting is not None:
        if not admins_setting.get("enabled"):
            return frozenset(), True
        config = admins_setting.get("config") or {}
        ids = _extract_ids_from_value(config.get("chat_ids"))
        if not ids:
            ids = _extract_ids_from_value(config.get("chat_id"))
        return frozenset(ids), True

    # Fallback: usa alerts.telegram.config.chat_id si aún no se creó telegram.admins.
    try:
        alerts_setting = settings_service.get_setting(TELEGRAM_ALERTS_TOPIC)
    except Exception as exc:
        logger.warning(
            "Error leyendo '%s' como fallback de admin Telegram: %s",
            TELEGRAM_ALERTS_TOPIC,
            exc,
            extra={"skip_alert": True},
        )
        return frozenset(), False

    if not alerts_setting:
        return frozenset(), True

    config = alerts_setting.get("config") or {}
    ids = _extract_ids_from_value(config.get("chat_id"))
    if not ids:
        ids = _extract_ids_from_value(config.get("chat_ids"))
    return frozenset(ids), True


async def get_admin_chat_ids() -> FrozenSet[str]:
    """Devuelve el conjunto cacheado (TTL 15m) de ``chat_id`` autorizados."""
    cached = _admin_cache.get(ADMIN_CACHE_KEY)
    if cached is not None:
        return cached

    ids, cacheable = await asyncio.to_thread(_load_admin_chat_ids_sync)
    if cacheable:
        _admin_cache.set(ADMIN_CACHE_KEY, ids, ADMIN_CACHE_TTL_SECONDS)
    return ids


async def is_admin_chat_id(chat_id: Any) -> bool:
    """Indica si ``chat_id`` pertenece a los administradores configurados (*fail-closed*)."""
    normalized = _normalize_chat_id(chat_id)
    if not normalized:
        return False
    admin_ids = await get_admin_chat_ids()
    return normalized in admin_ids
