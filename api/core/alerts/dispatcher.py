"""Dispatcher central de alertas con consulta de settings en BD y cooldown anti-spam."""

import asyncio
import time
from typing import Callable, Dict, Optional, Sequence, Tuple

import httpx

from api.core.alerts.channels import (
    AlertChannel,
    ResendEmailAlertChannel,
    TelegramAlertChannel,
)
from api.core.alerts.models import SEVERITY_RANK, AlertEvent
from api.core.logging.logger import get_logger
from api.services import settings_service

logger = get_logger("alerts")


class AlertDispatcher:
    """Evalúa flags/severidad/cooldown por tópico y despacha eventos a cada canal."""

    def __init__(
        self,
        channels: Optional[Sequence[AlertChannel]] = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self._channels: Sequence[AlertChannel] = (
            list(channels)
            if channels is not None
            else [ResendEmailAlertChannel(), TelegramAlertChannel()]
        )
        self._clock = clock
        self._last_sent: Dict[Tuple[str, str], float] = {}

    def reset_cooldowns(self) -> None:
        """Limpia la memoria de envíos recientes (útil en tests)."""
        self._last_sent.clear()

    def set_shared_client(self, client: Optional[httpx.AsyncClient]) -> None:
        """Propaga el ``httpx.AsyncClient`` compartido a los canales que lo soporten."""
        for channel in self._channels:
            setter = getattr(channel, "set_shared_client", None)
            if callable(setter):
                setter(client)

    async def notify(self, event: AlertEvent) -> Dict[str, bool]:
        """Despacha ``event`` a todos los canales habilitados sin propagar excepciones."""
        results: Dict[str, bool] = {}

        for channel in self._channels:
            topic = channel.topic
            try:
                setting = await asyncio.to_thread(settings_service.get_setting, topic)
            except Exception as exc:
                logger.warning("No se pudo leer setting '%s' para alerta: %s", topic, exc)
                results[topic] = False
                continue

            if not setting or not setting.get("enabled"):
                results[topic] = False
                continue

            config = setting.get("config") or {}
            min_severity = str(config.get("min_severity", "error")).lower()
            event_rank = SEVERITY_RANK.get(event.severity, 2)
            min_rank = SEVERITY_RANK.get(min_severity, 2)
            if event_rank < min_rank:
                results[topic] = False
                continue

            try:
                cooldown = int(config.get("cooldown_seconds", 300) or 0)
            except (TypeError, ValueError):
                cooldown = 300

            dedup_tuple = (topic, event.dedup_key())
            now = self._clock()
            last = self._last_sent.get(dedup_tuple)
            if cooldown > 0 and last is not None and (now - last) < cooldown:
                results[topic] = False
                continue

            try:
                sent = await channel.send(event, config)
            except Exception as exc:
                logger.warning("Fallo inesperado en canal de alertas '%s': %s", topic, exc)
                sent = False

            if sent:
                self._last_sent[dedup_tuple] = now
            results[topic] = bool(sent)

        return results


alert_dispatcher = AlertDispatcher()


async def dispatch_alert(event: AlertEvent) -> Dict[str, bool]:
    """Despacha una alerta usando la instancia global ``alert_dispatcher``."""
    try:
        return await alert_dispatcher.notify(event)
    except Exception as exc:
        logger.warning("Error inesperado en dispatch_alert: %s", exc)
        return {}
