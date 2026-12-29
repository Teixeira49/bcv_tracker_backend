"""Modelo ORM para el estado persistente de salud por proveedor (issue #170)."""

from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from api.models.bd_currency import Base


class ProviderHealth(Base):
    """Estado de salud y cooldown persistente de alertas por proveedor (9 filas fijas)."""

    __tablename__ = "provider_health"

    market_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default="ok", default="ok"
    )
    consecutive_failures: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="0", default=0
    )
    last_ok_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error_category: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True
    )
    last_http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    last_alerted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_alerted_category: Mapped[Optional[str]] = mapped_column(
        String(32), nullable=True
    )
    last_latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return (
            f"<ProviderHealth(market_key={self.market_key!r}, "
            f"status={self.status!r}, failures={self.consecutive_failures})>"
        )

    def to_dict(self) -> Dict[str, Any]:
        """Serializa el estado del proveedor con fechas en formato ISO 8601."""
        return {
            "market_key": self.market_key,
            "status": self.status,
            "consecutive_failures": int(self.consecutive_failures or 0),
            "last_ok_at": self.last_ok_at.isoformat() if self.last_ok_at else None,
            "last_error_at": (
                self.last_error_at.isoformat() if self.last_error_at else None
            ),
            "last_error_category": self.last_error_category,
            "last_http_status": self.last_http_status,
            "last_error_message": self.last_error_message,
            "last_alerted_at": (
                self.last_alerted_at.isoformat() if self.last_alerted_at else None
            ),
            "last_alerted_category": self.last_alerted_category,
            "last_latency_ms": self.last_latency_ms,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
