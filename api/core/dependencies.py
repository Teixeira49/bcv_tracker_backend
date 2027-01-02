"""Composition Root y dependencias FastAPI compartidas (issue #180).

Centraliza la propiedad de los singletons por defecto (``DollarService``,
``TelegramBotClient``, ``TelegramCommandHandler``), el cableado de callbacks
hacia ``api/core/*`` (evitando imports invertidos ``core -> services`` y
``core -> controller``) y su ciclo de vida sobre ``app.state``.
"""

from typing import Dict, Optional, Sequence

from fastapi import FastAPI, Request
import httpx

from api.core.alerts.dispatcher import alert_dispatcher, set_default_settings_loader
from api.core.logging.logger import get_logger
from api.core.telegram.admin import set_default_settings_getter
from api.core.telegram.client import TelegramBotClient
from api.core.telegram.commands import (
    TelegramCommandHandler,
    set_default_command_dependencies,
)
from api.services import provider_health_service, settings_service
from api.services.dollar_services import DollarService

logger = get_logger("dependencies")


def _load_alert_settings_sync(
    topics: Sequence[str],
) -> Dict[str, Optional[Dict[str, object]]]:
    """Carga settings por tópico desde ``settings_service`` sin propagar excepciones."""
    loaded: Dict[str, Optional[Dict[str, object]]] = {}
    for topic in topics:
        try:
            loaded[topic] = settings_service.get_setting(topic)
        except Exception as exc:
            logger.warning(
                "No se pudo leer setting '%s' para alerta: %s",
                topic,
                exc,
                extra={"skip_alert": True},
            )
            loaded[topic] = None
    return loaded


def _get_setting_dynamic(topic: str) -> Optional[dict]:
    """Delega dinámicamente en ``settings_service.get_setting`` (compatible con mocks)."""
    return settings_service.get_setting(topic)


def _get_health_snapshot_dynamic() -> dict:
    """Delega dinámicamente en ``provider_health_service.get_providers_health_snapshot``."""
    return provider_health_service.get_providers_health_snapshot()


# Wiring inicial de callbacks para que api/core/* no importe api/services/*.
set_default_settings_loader(_load_alert_settings_sync)
set_default_settings_getter(_get_setting_dynamic)

# Singletons por defecto de propiedad exclusiva del Composition Root.
dollar_service = DollarService()
telegram_client = TelegramBotClient()

set_default_command_dependencies(
    rate_reader_factory=DollarService,
    health_snapshot_loader=_get_health_snapshot_dynamic,
)

command_handler = TelegramCommandHandler(
    dollar_service=dollar_service,
    health_snapshot_loader=_get_health_snapshot_dynamic,
)


def get_http_client(request: Request) -> Optional[httpx.AsyncClient]:
    """Retorna el ``httpx.AsyncClient`` seguro compartido en ``app.state``, o ``None``."""
    return getattr(request.app.state, "http_client", None)


def get_dollar_service(request: Request) -> DollarService:
    """Resuelve ``DollarService`` desde ``app.state`` con fallback al singleton del Composition Root."""
    service = getattr(request.app.state, "dollar_service", None)
    if service is not None:
        return service
    return dollar_service


def get_telegram_client(request: Request) -> TelegramBotClient:
    """Resuelve ``TelegramBotClient`` desde ``app.state`` con fallback al singleton del Composition Root."""
    client = getattr(request.app.state, "telegram_client", None)
    if client is not None:
        return client
    return telegram_client


def get_telegram_command_handler(request: Request) -> TelegramCommandHandler:
    """Resuelve ``TelegramCommandHandler`` desde ``app.state`` con fallback al singleton."""
    handler = getattr(request.app.state, "telegram_command_handler", None)
    if handler is not None:
        return handler
    return command_handler


def attach_shared_resources(
    app: FastAPI,
    secure_client: httpx.AsyncClient,
    insecure_client: httpx.AsyncClient,
) -> None:
    """Enlaza los clientes HTTP compartidos y servicios sobre ``app.state`` en el startup."""
    app.state.http_client = secure_client
    app.state.http_client_insecure = insecure_client

    dollar_service.client.set_shared_clients(
        secure=secure_client, insecure=insecure_client
    )
    app.state.dollar_service = dollar_service

    telegram_client.set_shared_client(secure_client)
    app.state.telegram_client = telegram_client

    command_handler.set_dollar_service(dollar_service)
    app.state.telegram_command_handler = command_handler

    alert_dispatcher.set_shared_client(secure_client)


def detach_shared_resources(app: FastAPI) -> None:
    """Limpia las referencias a los clientes HTTP compartidos al apagar la app."""
    dollar_service.client.set_shared_clients(secure=None, insecure=None)
    telegram_client.set_shared_client(None)
    alert_dispatcher.set_shared_client(None)

    for attr in (
        "http_client",
        "http_client_insecure",
        "dollar_service",
        "telegram_client",
        "telegram_command_handler",
    ):
        if hasattr(app.state, attr):
            setattr(app.state, attr, None)
