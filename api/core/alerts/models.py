"""Modelos de eventos y severidades para el sistema de alertas."""

from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Dict, Literal, Mapping, Optional, cast

from api.core.middleware.request_id import get_request_id

AlertSeverity = Literal["warning", "error", "critical"]

SEVERITY_RANK: Dict[str, int] = {
    "warning": 1,
    "error": 2,
    "critical": 3,
}

# ContextVar de guardia anti-recursión: evita que logs o errores emitidos
# durante el despacho interno (/api/v1/internal/alerts/dispatch o fallback
# directo) vuelvan a disparar dispatch_alert recursivamente.
internal_alert_dispatch_var: ContextVar[bool] = ContextVar(
    "internal_alert_dispatch", default=False
)


def is_in_internal_alert_dispatch() -> bool:
    """Indica si el flujo actual se ejecuta dentro del despacho interno de alertas."""
    return bool(internal_alert_dispatch_var.get())


@dataclass(frozen=True)
class AlertEvent:
    """Representa un evento de error o advertencia listo para despachar a canales."""

    source: str
    error_type: str
    message: str
    severity: AlertSeverity = "error"
    endpoint: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
    timestamp: Optional[str] = None
    request_id: Optional[str] = field(default_factory=get_request_id)

    def dedup_key(self) -> str:
        """Clave de deduplicación para la ventana anti-spam (cooldown)."""
        return f"{self.source}:{self.error_type}:{self.severity}"

    def to_payload(self, *, default_timestamp: Optional[str] = None) -> Dict[str, Any]:
        """Serializa el evento a un dict JSON seguro para publicar en QStash."""
        return {
            "source": self.source,
            "error_type": self.error_type,
            "message": self.message,
            "severity": self.severity,
            "endpoint": self.endpoint,
            "details": self.details,
            "timestamp": (
                self.timestamp if self.timestamp is not None else default_timestamp
            ),
            "request_id": self.request_id,
        }

    @classmethod
    def from_payload(cls, data: Mapping[str, Any]) -> "AlertEvent":
        """Construye un ``AlertEvent`` desde un diccionario validado."""
        raw_severity = str(data.get("severity") or "error").lower()
        severity: AlertSeverity = (
            cast(AlertSeverity, raw_severity)
            if raw_severity in SEVERITY_RANK
            else "error"
        )
        raw_details = data.get("details")
        details = dict(raw_details) if isinstance(raw_details, Mapping) else None
        return cls(
            source=str(data["source"]),
            error_type=str(data["error_type"]),
            message=str(data["message"]),
            severity=severity,
            endpoint=str(data["endpoint"]) if data.get("endpoint") is not None else None,
            details=details,
            timestamp=str(data["timestamp"]) if data.get("timestamp") is not None else None,
            request_id=str(data["request_id"]) if data.get("request_id") is not None else None,
        )
