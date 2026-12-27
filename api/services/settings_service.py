"""Servicio CRUD y lectura segura para configuraciones por tópico (``app_settings``)."""

from contextlib import contextmanager
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from api.core.logging.logger import get_logger
from api.models.bd_setting import AppSetting
from api.services.bd_service import SessionLocal
from api.utils.helpers.helper import Helper

logger = get_logger("settings")


def normalize_topic(topic: str) -> str:
    """Normaliza un nombre de tópico (``strip().lower()``) y valida que no sea vacío."""
    if not isinstance(topic, str):
        raise ValueError("El tópico debe ser una cadena de texto.")
    cleaned = topic.strip().lower()
    if not cleaned:
        raise ValueError("El tópico no puede estar vacío.")
    return cleaned


@contextmanager
def _session_scope(session: Optional[Session] = None, *, commit: bool = False):
    """Gestiona una sesión SQLAlchemy propia o reutiliza la inyectada por el llamador."""
    owns_session = session is None
    db = session if session is not None else SessionLocal()
    try:
        yield db
        if owns_session and commit:
            db.commit()
    except Exception:
        if owns_session and commit:
            db.rollback()
        raise
    finally:
        if owns_session:
            db.close()


def get_setting(topic: str, session: Optional[Session] = None) -> Optional[dict]:
    """Devuelve la configuración de un tópico como diccionario, o ``None`` si no existe."""
    normalized = normalize_topic(topic)
    with _session_scope(session) as db:
        row = db.query(AppSetting).filter(AppSetting.topic == normalized).first()
        return row.to_dict() if row else None


def list_settings(session: Optional[Session] = None) -> List[dict]:
    """Devuelve todas las configuraciones ordenadas alfabéticamente por ``topic``."""
    with _session_scope(session) as db:
        rows = db.query(AppSetting).order_by(AppSetting.topic.asc()).all()
        return [row.to_dict() for row in rows]


def is_enabled(topic: str, session: Optional[Session] = None) -> bool:
    """Indica si un tópico existe y está encendido (``enabled=True``).

    Comportamiento *fail-safe*: devuelve ``False`` si el tópico no existe,
    está apagado o ocurre un error al consultar la base de datos.
    """
    try:
        normalized = normalize_topic(topic)
    except ValueError as exc:
        logger.warning("Tópico inválido en is_enabled: %s", exc)
        return False

    try:
        with _session_scope(session) as db:
            row = db.query(AppSetting).filter(AppSetting.topic == normalized).first()
            return bool(row and row.enabled)
    except Exception as exc:
        logger.warning("Error consultando setting '%s' en BD: %s", normalized, exc)
        return False


def upsert_setting(
    topic: str,
    config: Dict[str, Any],
    enabled: bool = True,
    description: Optional[str] = None,
    session: Optional[Session] = None,
) -> dict:
    """Crea o actualiza la configuración JSON de un tópico en ``app_settings``."""
    normalized = normalize_topic(topic)
    if not isinstance(config, dict):
        raise ValueError("El campo 'config' debe ser un objeto JSON (dict).")

    now = Helper().getZoneTime()
    with _session_scope(session, commit=True) as db:
        existing = db.query(AppSetting).filter(AppSetting.topic == normalized).first()
        if existing:
            existing.config = dict(config)
            existing.enabled = bool(enabled)
            if description is not None:
                existing.description = description
            existing.updateDate = now
            db.flush()
            db.refresh(existing)
            return existing.to_dict()

        new_setting = AppSetting(
            topic=normalized,
            enabled=bool(enabled),
            config=dict(config),
            description=description,
            createDate=now,
            updateDate=now,
        )
        db.add(new_setting)
        db.flush()
        db.refresh(new_setting)
        return new_setting.to_dict()


def set_enabled(
    topic: str,
    enabled: bool,
    session: Optional[Session] = None,
) -> Optional[dict]:
    """Actualiza únicamente el flag ``enabled`` de un tópico existente."""
    normalized = normalize_topic(topic)
    now = Helper().getZoneTime()
    with _session_scope(session, commit=True) as db:
        row = db.query(AppSetting).filter(AppSetting.topic == normalized).first()
        if not row:
            return None
        row.enabled = bool(enabled)
        row.updateDate = now
        db.flush()
        return row.to_dict()


def delete_setting(topic: str, session: Optional[Session] = None) -> bool:
    """Elimina un tópico por nombre. Devuelve ``True`` si existía, ``False`` si no."""
    normalized = normalize_topic(topic)
    with _session_scope(session, commit=True) as db:
        row = db.query(AppSetting).filter(AppSetting.topic == normalized).first()
        if not row:
            return False
        db.delete(row)
        db.flush()
        return True
