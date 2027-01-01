"""Dispatcher central de alertas con consulta de settings en BD y cooldown anti-spam."""

import asyncio
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import httpx

from api.core.alerts.channels import (
    AlertChannel,
    ResendEmailAlertChannel,
    TelegramAlertChannel,
)
from api.core.alerts.models import (
    SEVERITY_RANK,
    AlertEvent,
    internal_alert_dispatch_var,
    is_in_internal_alert_dispatch,
)
from api.core.config.config import Settings, get_settings
from api.core.logging.logger import get_logger
from api.utils.constants.constants import Constants as c
from api.utils.helpers.helper import Helper

logger = get_logger("alerts")

SettingsLoader = Callable[[Sequence[str]], Dict[str, Optional[Dict[str, Any]]]]
_EligibleChannel = Tuple[AlertChannel, Dict[str, Any], Tuple[str, str], float]
_default_settings_loader: Optional[SettingsLoader] = None


def set_default_settings_loader(loader: Optional[SettingsLoader]) -> None:
    """Registra el loader por defecto de settings (cableado desde el Composition Root)."""
    global _default_settings_loader
    _default_settings_loader = loader


def _load_settings_sync(
    topics: Sequence[str],
    loader: Optional[SettingsLoader] = None,
) -> Dict[str, Optional[Dict[str, Any]]]:
    """Carga los settings de cada tópico usando el loader inyectado sin propagar errores."""
    effective_loader = loader if loader is not None else _default_settings_loader
    if effective_loader is None:
        return {topic: None for topic in topics}
    try:
        return effective_loader(topics)
    except Exception as exc:
        logger.warning(
            "No se pudieron leer settings de alertas: %s",
            exc,
            extra={"skip_alert": True},
        )
        return {topic: None for topic in topics}


def _is_qstash_configured(settings: Settings) -> bool:
    """Indica si QStash y la URL pública del backend están configurados."""
    token = (settings.QSTASH_TOKEN or "").strip()
    base_url = (settings.BACKEND_BASE_URL or "").strip()
    return bool(
        token
        and base_url
        and base_url.lower().startswith(("http://", "https://"))
    )


class AlertDispatcher:
    """Evalúa flags/severidad/cooldown por tópico y despacha eventos a cada canal."""

    def __init__(
        self,
        channels: Optional[Sequence[AlertChannel]] = None,
        clock: Callable[[], float] = time.monotonic,
        publish_client: Optional[httpx.AsyncClient] = None,
        delivery_timeout: Optional[float] = None,
        publish_timeout: Optional[float] = None,
        settings_loader: Optional[SettingsLoader] = None,
    ):
        self._channels: List[AlertChannel] = (
            list(channels)
            if channels is not None
            else [ResendEmailAlertChannel(), TelegramAlertChannel()]
        )
        self._clock = clock
        self._last_sent: Dict[Tuple[str, str], float] = {}
        self._shared_client: Optional[httpx.AsyncClient] = None
        self._publish_client: Optional[httpx.AsyncClient] = publish_client
        self._delivery_timeout = delivery_timeout
        self._publish_timeout = publish_timeout
        self._settings_loader = settings_loader

    def set_settings_loader(self, loader: Optional[SettingsLoader]) -> None:
        """Configura el callback de lectura de settings en esta instancia."""
        self._settings_loader = loader

    def reset_cooldowns(self) -> None:
        """Limpia la memoria de envíos recientes (útil en tests)."""
        self._last_sent.clear()

    def set_shared_client(self, client: Optional[httpx.AsyncClient]) -> None:
        """Propaga el ``httpx.AsyncClient`` compartido al dispatcher y sus canales."""
        self._shared_client = client
        for channel in self._channels:
            setter = getattr(channel, "set_shared_client", None)
            if callable(setter):
                setter(client)

    def _get_delivery_timeout(self) -> float:
        if self._delivery_timeout is not None:
            return self._delivery_timeout
        return get_settings().ALERT_DELIVERY_TIMEOUT_SECONDS

    def _get_publish_timeout(self, settings: Settings) -> float:
        if self._publish_timeout is not None:
            return self._publish_timeout
        return settings.QSTASH_PUBLISH_TIMEOUT_SECONDS

    def _evaluate_channels(
        self,
        event: AlertEvent,
        settings_map: Dict[str, Optional[Dict[str, Any]]],
        *,
        check_cooldown: bool,
    ) -> Tuple[Dict[str, bool], List[_EligibleChannel]]:
        results: Dict[str, bool] = {}
        eligible: List[_EligibleChannel] = []
        now = self._clock()

        for channel in self._channels:
            topic = channel.topic
            setting = settings_map.get(topic)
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

            dedup_tuple = (topic, event.dedup_key())
            if check_cooldown:
                try:
                    cooldown = int(config.get("cooldown_seconds", 300) or 0)
                except (TypeError, ValueError):
                    cooldown = 300

                last = self._last_sent.get(dedup_tuple)
                if cooldown > 0 and last is not None and (now - last) < cooldown:
                    results[topic] = False
                    continue

            results[topic] = False
            eligible.append((channel, config, dedup_tuple, now))

        return results, eligible

    async def _send_channels_parallel(
        self,
        eligible: List[_EligibleChannel],
        event: AlertEvent,
    ) -> Dict[str, bool]:
        """Ejecuta ``channel.send`` en paralelo con timeout acotado por canal."""
        if not eligible:
            return {}

        timeout = self._get_delivery_timeout()

        async def _send_one(channel: AlertChannel, config: Dict[str, Any]) -> bool:
            return bool(await asyncio.wait_for(channel.send(event, config), timeout=timeout))

        outcomes = await asyncio.gather(
            *(_send_one(channel, config) for channel, config, _, _ in eligible),
            return_exceptions=True,
        )

        delivered: Dict[str, bool] = {}
        for (channel, _, _, _), outcome in zip(eligible, outcomes):
            topic = channel.topic
            if isinstance(outcome, asyncio.TimeoutError):
                logger.warning(
                    "Timeout enviando alerta por canal '%s' tras %.2fs",
                    topic,
                    timeout,
                    extra={"skip_alert": True},
                )
                delivered[topic] = False
            elif isinstance(outcome, Exception):
                logger.warning(
                    "Fallo inesperado en canal de alertas '%s': %s",
                    topic,
                    outcome,
                    extra={"skip_alert": True},
                )
                delivered[topic] = False
            elif isinstance(outcome, BaseException):
                raise outcome
            else:
                delivered[topic] = bool(outcome)

        return delivered

    async def notify(self, event: AlertEvent) -> Dict[str, bool]:
        """Despacha ``event`` directamente a canales habilitados aplicando cooldown."""
        topics = [channel.topic for channel in self._channels]
        settings_map = await asyncio.to_thread(
            _load_settings_sync, topics, self._settings_loader
        )
        results, eligible = self._evaluate_channels(
            event, settings_map, check_cooldown=True
        )
        if not eligible:
            return results

        delivered = await self._send_channels_parallel(eligible, event)
        for channel, _, dedup_tuple, now in eligible:
            sent = delivered.get(channel.topic, False)
            if sent:
                self._last_sent[dedup_tuple] = now
            results[channel.topic] = sent

        return results

    async def deliver_now(self, event: AlertEvent) -> Dict[str, bool]:
        """Envía ``event`` en paralelo sin verificar cooldown (invocado por QStash/fallback)."""
        token = internal_alert_dispatch_var.set(True)
        try:
            topics = [channel.topic for channel in self._channels]
            settings_map = await asyncio.to_thread(
            _load_settings_sync, topics, self._settings_loader
        )
            results, eligible = self._evaluate_channels(
                event, settings_map, check_cooldown=False
            )
            if not eligible:
                return results

            delivered = await self._send_channels_parallel(eligible, event)
            for channel, _, _, _ in eligible:
                results[channel.topic] = delivered.get(channel.topic, False)
            return results
        finally:
            internal_alert_dispatch_var.reset(token)

    async def _publish_to_qstash(self, event: AlertEvent, settings: Settings) -> bool:
        """Publica el evento de forma asíncrona a Upstash QStash (timeout acotado)."""
        qstash_token = (settings.QSTASH_TOKEN or "").strip()
        backend_base_url = (settings.BACKEND_BASE_URL or "").strip().rstrip("/")
        destination = f"{backend_base_url}{c.API_V1_STR}/internal/alerts/dispatch"
        publish_url = f"{settings.get_qstash_url()}/v2/publish/{destination}"
        timeout = self._get_publish_timeout(settings)
        payload = event.to_payload(default_timestamp=Helper().getZoneTime().isoformat())
        headers = {
            "Authorization": f"Bearer {qstash_token}",
            "Content-Type": "application/json",
            "Upstash-Method": "POST",
        }

        try:
            if self._publish_client is not None:
                response = await asyncio.wait_for(
                    self._publish_client.post(
                        publish_url,
                        json=payload,
                        headers=headers,
                        timeout=timeout,
                    ),
                    timeout=timeout,
                )
            elif self._shared_client is not None and not getattr(
                self._shared_client, "is_closed", False
            ):
                response = await asyncio.wait_for(
                    self._shared_client.post(
                        publish_url,
                        json=payload,
                        headers=headers,
                        timeout=timeout,
                    ),
                    timeout=timeout,
                )
            else:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    response = await asyncio.wait_for(
                        client.post(
                            publish_url,
                            json=payload,
                            headers=headers,
                        ),
                        timeout=timeout,
                    )

            if 200 <= response.status_code < 300:
                return True

            logger.warning(
                "QStash devolvió HTTP %s al encolar alerta (%s); usando fallback directo.",
                response.status_code,
                event.source,
                extra={"skip_alert": True},
            )
            return False
        except Exception as exc:
            logger.warning(
                "No se pudo publicar alerta en QStash (%s); usando fallback directo.",
                type(exc).__name__,
                extra={"skip_alert": True},
            )
            return False

    async def dispatch(self, event: AlertEvent) -> Dict[str, bool]:
        """Publica en QStash cuando está configurado (con pre-cooldown) o usa fallback directo."""
        if is_in_internal_alert_dispatch():
            return {}

        settings = get_settings()
        if not _is_qstash_configured(settings):
            return await self.notify(event)

        topics = [channel.topic for channel in self._channels]
        settings_map = await asyncio.to_thread(
            _load_settings_sync, topics, self._settings_loader
        )
        results, eligible = self._evaluate_channels(
            event, settings_map, check_cooldown=True
        )
        if not eligible:
            return results

        if await self._publish_to_qstash(event, settings):
            for channel, _, dedup_tuple, now in eligible:
                self._last_sent[dedup_tuple] = now
                results[channel.topic] = True
            return results

        token = internal_alert_dispatch_var.set(True)
        try:
            fallback_results = await self.deliver_now(event)
        finally:
            internal_alert_dispatch_var.reset(token)

        stamp_now = eligible[0][3]
        for channel, _, dedup_tuple, _ in eligible:
            if fallback_results.get(channel.topic):
                self._last_sent[dedup_tuple] = stamp_now

        return fallback_results


alert_dispatcher = AlertDispatcher()


async def dispatch_alert(event: AlertEvent) -> Dict[str, bool]:
    """Despacha una alerta usando la instancia global ``alert_dispatcher``."""
    if is_in_internal_alert_dispatch():
        return {}
    try:
        return await alert_dispatcher.dispatch(event)
    except Exception as exc:
        logger.warning(
            "Error inesperado en dispatch_alert: %s",
            exc,
            extra={"skip_alert": True},
        )
        return {}
