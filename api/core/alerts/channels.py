"""Canales de notificación extensibles para alertas de error."""

from abc import ABC, abstractmethod
import html
import json
from typing import Any, Dict, Optional

import httpx

from api.core.alerts.models import AlertEvent
from api.core.config.config import get_settings
from api.core.logging.logger import get_logger
from api.core.telegram import TelegramBotClient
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
        self._shared_client: Optional[httpx.AsyncClient] = None
        self._timeout = timeout

    def set_shared_client(self, client: Optional[httpx.AsyncClient]) -> None:
        """Registra o limpia el ``httpx.AsyncClient`` compartido a nivel de app."""
        self._shared_client = client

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
            request_id=event.request_id,
        )

    async def send(self, event: AlertEvent, config: Dict[str, Any]) -> bool:
        """Envía el correo vía ``POST https://api.resend.com/emails`` sin propagar fallos."""
        settings = get_settings()
        api_key = (settings.RESEND_API_KEY or "").strip()
        if not api_key:
            logger.warning("Alerta por correo omitida: RESEND_API_KEY no está configurada.")
            return False

        recipient = str(config.get("email") or "").strip()
        if not recipient:
            logger.warning("Alerta por correo omitida: falta 'email' en alerts.email.")
            return False

        sender = (
            str(config.get("from_email") or "").strip()
            or (settings.ALERT_EMAIL_FROM or "").strip()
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
            elif self._shared_client is not None and not getattr(
                self._shared_client, "is_closed", False
            ):
                response = await self._shared_client.post(
                    self.RESEND_API_URL,
                    json=payload,
                    headers=headers,
                    timeout=self._timeout,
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


class TelegramAlertChannel(AlertChannel):
    """Canal de alertas en vivo vía Telegram Bot API (``alerts.telegram``)."""

    topic = "alerts.telegram"
    MAX_MESSAGE_LENGTH = 4000
    _SEVERITY_BADGE = {
        "warning": "⚠️ WARNING",
        "error": "🔴 ERROR",
        "critical": "🚨 CRITICAL",
    }

    def __init__(self, client: Optional[TelegramBotClient] = None):
        self._client = client if client is not None else TelegramBotClient()

    def set_shared_client(self, client: Optional[httpx.AsyncClient]) -> None:
        """Inyecta el ``httpx.AsyncClient`` compartido en el cliente Telegram subyacente."""
        self._client.set_shared_client(client)

    def _format_message(self, event: AlertEvent) -> str:
        """Formatea la alerta en HTML válido y acotado para Telegram."""
        badge = self._SEVERITY_BADGE.get(event.severity, f"🔴 {event.severity.upper()}")
        timestamp = event.timestamp or Helper().getZoneTime().isoformat()
        lines = [
            f"<b>DolarTracker | {html.escape(badge)}</b>",
            f"<b>Fuente:</b> {html.escape(event.source)}",
            f"<b>Tipo:</b> <code>{html.escape(event.error_type)}</code>",
        ]
        if event.endpoint:
            lines.append(f"<b>Endpoint:</b> <code>{html.escape(event.endpoint)}</code>")
        if event.request_id:
            lines.append(
                f"<b>Request ID:</b> <code>{html.escape(event.request_id)}</code>"
            )
        lines.append(f"<b>Fecha:</b> {html.escape(timestamp)}")

        header = "\n".join(lines)
        raw_msg = (event.message or "").strip()
        if len(raw_msg) > 1200:
            raw_msg = raw_msg[:1197] + "..."
        body = f"{header}\n\n<b>Mensaje:</b>\n{html.escape(raw_msg)}"

        if event.details:
            raw_details = json.dumps(event.details, ensure_ascii=False, indent=2, default=str)
            if len(raw_details) > 1500:
                raw_details = raw_details[:1497] + "..."
            candidate = f"{body}\n\n<b>Detalles:</b>\n<pre>{html.escape(raw_details)}</pre>"
            if len(candidate) <= self.MAX_MESSAGE_LENGTH:
                return candidate

        if len(body) <= self.MAX_MESSAGE_LENGTH:
            return body

        # Recorte de respaldo sin etiquetas abiertas para no romper el parse_mode HTML.
        budget = max(100, self.MAX_MESSAGE_LENGTH - len(header) - 40)
        trimmed = html.escape(raw_msg[:budget])
        return f"{header}\n\n<b>Mensaje:</b>\n{trimmed}..."

    async def send(self, event: AlertEvent, config: Dict[str, Any]) -> bool:
        """Envía la alerta al ``chat_id`` configurado sin propagar excepciones."""
        chat_id = str(config.get("chat_id") or "").strip()
        if not chat_id:
            logger.warning("Alerta por Telegram omitida: falta 'chat_id' en alerts.telegram.")
            return False

        try:
            sent = await self._client.send_message(
                chat_id=chat_id,
                text=self._format_message(event),
                parse_mode="HTML",
            )
            return bool(sent)
        except Exception as exc:
            logger.warning("Error enviando alerta por Telegram: %s", type(exc).__name__)
            return False
