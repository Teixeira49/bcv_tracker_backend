"""Modelos de eventos y severidades para el sistema de alertas."""

from dataclasses import dataclass
from typing import Any, Dict, Literal, Optional

AlertSeverity = Literal["warning", "error", "critical"]

SEVERITY_RANK: Dict[str, int] = {
    "warning": 1,
    "error": 2,
    "critical": 3,
}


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

    def dedup_key(self) -> str:
        """Clave de deduplicación para la ventana anti-spam (cooldown)."""
        return f"{self.source}:{self.error_type}:{self.severity}"
