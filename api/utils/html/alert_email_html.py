"""Template HTML escapado para correos de alertas de error."""

import html
import json
from typing import Any, Dict, Optional


def alert_email_html(
    *,
    severity: str,
    source: str,
    error_type: str,
    message: str,
    timestamp: str,
    endpoint: Optional[str] = None,
    details: Optional[Dict[str, Any]] = None,
    request_id: Optional[str] = None,
) -> str:
    """Construye el HTML de notificación de error escapando todos los campos dinámicos."""
    endpoint_row = (
        f"<tr><td><strong>Endpoint</strong></td><td><code>{html.escape(endpoint)}</code></td></tr>"
        if endpoint
        else ""
    )
    request_id_row = (
        f"<tr><td><strong>Request ID</strong></td><td><code>{html.escape(request_id)}</code></td></tr>"
        if request_id
        else ""
    )
    details_block = ""
    if details:
        raw_details = json.dumps(details, ensure_ascii=False, indent=2, default=str)
        details_block = (
            "<h3>Detalles</h3>"
            '<pre style="background:#0B1724;color:#FFFFFF;padding:12px;border-radius:6px;">'
            f"{html.escape(raw_details)}</pre>"
        )

    return (
        '<div style="font-family:system-ui,sans-serif;color:#111827;">'
        f"<h2>Alerta de DolarTracker [{html.escape(severity.upper())}]</h2>"
        '<table style="border-collapse:collapse;width:100%;max-width:640px;">'
        f"<tr><td><strong>Fuente</strong></td><td>{html.escape(source)}</td></tr>"
        f"<tr><td><strong>Tipo</strong></td><td><code>{html.escape(error_type)}</code></td></tr>"
        f"{endpoint_row}"
        f"{request_id_row}"
        f"<tr><td><strong>Fecha</strong></td><td>{html.escape(timestamp)}</td></tr>"
        "</table>"
        "<h3>Mensaje</h3>"
        f"<p>{html.escape(message)}</p>"
        f"{details_block}"
        "</div>"
    )
