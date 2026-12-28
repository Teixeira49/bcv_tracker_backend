"""Modelo ORM para configuraciones dinámicas por tópico (``app_settings``)."""
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import Boolean, DateTime, Integer, JSON, String, func, true
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from api.models.bd_currency import Base


class AppSetting(Base):
    """Configuración persistente por tópico (p. ej. ``alerts.email``, ``alerts.telegram``)."""

    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    topic: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)
    enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )
    config: Mapped[Dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
    )
    description: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    createDate: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    updateDate: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<AppSetting(topic={self.topic!r}, enabled={self.enabled})>"

    def to_dict(self) -> Dict[str, Any]:
        """Serializa la fila como diccionario con fechas en formato ISO 8601."""
        return {
            "id": self.id,
            "topic": self.topic,
            "enabled": bool(self.enabled),
            "config": dict(self.config) if self.config is not None else {},
            "description": self.description,
            "createDate": self.createDate.isoformat() if self.createDate else None,
            "updateDate": self.updateDate.isoformat() if self.updateDate else None,
        }
