"""Canales de notificación extensibles para alertas de error."""

from abc import ABC, abstractmethod
import os
from typing import Any, Dict, Optional

import httpx

from api.core.alerts.models import AlertEvent
from api.core.logging.logger import get_logger
from api.utils.helpers.helper import Helper
from api.utils.html.alert_email_html import alert_email_html

logger = get_logger("alerts")


class AlertChannel(ABC):
    """Interfaz base para un canal de alertas configurable por tópico en ``app_settings``."""

    topic: str

    @abstractmethod
    async def send(self, event: AlertEvent, config: Dict[str, Any]) -> bool:
        """Envía la alerta usando la configuración del tópico. Devuelve ``True`` si tuvo éxito."""


class ResendEmailAlertChannel(AlertChannel):
    """Canal de correo electrónico usando la API HTTP de Resend."""

    topic = "alerts.email"
    RESEND_API_URL = "https://api.resend.com/emails"
    DEFAULT_FROM = "DolarTracker Alerts <onboarding@resend.dev>"

    def __init__(self, client: Optional[httpx.AsyncClient] = None, timeout: float = 5.0):
        self._client = client
        self._timeout = timeout

    def _build_html_body(self, event: AlertEvent) -> str:
        timestamp = event.timestamp or Helper().getZoneTime().isoformat()
        return alert_email_html(
            severity=event.severity,
            source=event.source,
            error_type=event.error_type,
            message=event.message,
            timestamp=timestamp,
            endpoint=event.endpoint,
            details=event.details,
        )

    async def send(self, event: AlertEvent, config: Dict[str, Any]) -> bool:
        """Envía el correo vía ``POST https://api.resend.com/emails`` sin propagar fallos."""
        api_key = (os.getenv("RESEND_API_KEY") or "").strip()
        if not api_key:
            logger.warning("Alerta por correo omitida: RESEND_API_KEY no está configurada.")
            return False

        recipient = str(config.get("email") or "").strip()
        if not recipient:
            logger.warning("Alerta por correo omitida: falta 'email' en alerts.email.")
            return False

        sender = (
            str(config.get("from_email") or "").strip()
            or (os.getenv("ALERT_EMAIL_FROM") or "").strip()
            or self.DEFAULT_FROM
        )
        subject = f"[DolarTracker][{event.severity.upper()}] {event.source} - {event.error_type}"
        payload = {
            "from": sender,
            "to": [recipient],
            "subject": subject,
            "html": self._build_html_body(event),
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        try:
            if self._client is not None:
                response = await self._client.post(
                    self.RESEND_API_URL, json=payload, headers=headers
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.post(
                        self.RESEND_API_URL, json=payload, headers=headers
                    )

            if 200 <= response.status_code < 300:
                return True

            logger.warning(
                "Resend devolvió HTTP %s al enviar alerta (%s): %s",
                response.status_code,
                event.source,
                response.text[:300],
            )
            return False
        except Exception as exc:
            logger.warning("Error enviando alerta por correo vía Resend: %s", exc)
            return False
