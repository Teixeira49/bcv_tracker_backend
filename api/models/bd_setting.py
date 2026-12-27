"""Modelo ORM para configuraciones dinámicas por tópico (``app_settings``)."""

from sqlalchemy import Boolean, Column, DateTime, Integer, JSON, String, func, true
from sqlalchemy.dialects.postgresql import JSONB

from api.models.bd_currency import Base


class AppSetting(Base):
    """Configuración persistente por tópico (p. ej. ``alerts.email``, ``alerts.telegram``)."""

    __tablename__ = "app_settings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    topic = Column(String, unique=True, nullable=False, index=True)
    enabled = Column(Boolean, nullable=False, server_default=true(), default=True)
    config = Column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
        default=dict,
    )
    description = Column(String, nullable=True)
    createDate = Column(DateTime, default=func.now(), nullable=False)
    updateDate = Column(DateTime, default=func.now(), onupdate=func.now(), nullable=False)

    def __repr__(self):
        return f"<AppSetting(topic={self.topic!r}, enabled={self.enabled})>"

    def to_dict(self) -> dict:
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
