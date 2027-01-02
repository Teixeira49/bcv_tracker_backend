"""Resolución de administradores del bot de Telegram desde ``app_settings`` (issue #171)."""

import asyncio
from typing import Any, Callable, FrozenSet, Optional, Set, Tuple

from api.core.cache.ttl_cache import TTLCache
from api.core.logging.logger import get_logger

logger = get_logger("telegram.admin")

SettingsGetter = Callable[[str], Optional[dict]]
_default_settings_getter: Optional[SettingsGetter] = None


def set_default_settings_getter(getter: Optional[SettingsGetter]) -> None:
    """Registra el lector de settings por tópico (cableado desde el Composition Root)."""
    global _default_settings_getter
    _default_settings_getter = getter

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


def _load_admin_chat_ids_sync(
    settings_getter: Optional[SettingsGetter] = None,
) -> Tuple[FrozenSet[str], bool]:
    """Carga ``(chat_ids, cacheable)`` desde el getter inyectado en modo *fail-closed*."""
    getter = settings_getter if settings_getter is not None else _default_settings_getter
    if getter is None:
        return frozenset(), False

    try:
        admins_setting = getter(TELEGRAM_ADMINS_TOPIC)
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
        alerts_setting = getter(TELEGRAM_ALERTS_TOPIC)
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


async def get_admin_chat_ids(
    settings_getter: Optional[SettingsGetter] = None,
) -> FrozenSet[str]:
    """Devuelve el conjunto cacheado (TTL 15m) de ``chat_id`` autorizados."""
    cached = _admin_cache.get(ADMIN_CACHE_KEY)
    if cached is not None:
        return cached

    ids, cacheable = await asyncio.to_thread(_load_admin_chat_ids_sync, settings_getter)
    if cacheable:
        _admin_cache.set(ADMIN_CACHE_KEY, ids, ADMIN_CACHE_TTL_SECONDS)
    return ids


async def is_admin_chat_id(
    chat_id: Any,
    settings_getter: Optional[SettingsGetter] = None,
) -> bool:
    """Indica si ``chat_id`` pertenece a los administradores configurados (*fail-closed*)."""
    normalized = _normalize_chat_id(chat_id)
    if not normalized:
        return False
    admin_ids = await get_admin_chat_ids(settings_getter=settings_getter)
    return normalized in admin_ids
