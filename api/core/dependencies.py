"""Dependencias FastAPI compartidas y wiring de recursos en ``app.state``.

Centraliza la resolución de singletons de infraestructura y dominio
(``DollarService``, ``TelegramBotClient``, ``TelegramCommandHandler``,
``httpx.AsyncClient``) desde ``app.state``, con fallback seguro a los singletons
de módulo cuando la app se ejecuta sin ``lifespan`` (p. ej. ``TestClient(app)``
a nivel de módulo en tests).
"""

from typing import TYPE_CHECKING, Optional

from fastapi import FastAPI, Request
import httpx

from api.core.alerts.dispatcher import alert_dispatcher
from api.core.logging.logger import get_logger

if TYPE_CHECKING:
    from api.core.telegram.client import TelegramBotClient
    from api.core.telegram.commands import TelegramCommandHandler
    from api.services.dollar_services import DollarService

logger = get_logger("dependencies")


def get_http_client(request: Request) -> Optional[httpx.AsyncClient]:
    """Retorna el ``httpx.AsyncClient`` seguro compartido en ``app.state``, o ``None``."""
    return getattr(request.app.state, "http_client", None)


def get_dollar_service(request: Request) -> "DollarService":
    """Resuelve ``DollarService`` desde ``app.state`` con fallback al singleton de módulo."""
    service = getattr(request.app.state, "dollar_service", None)
    if service is not None:
        return service
    from api.controller import venezuela_controller

    return venezuela_controller.dollar_service


def get_telegram_client(request: Request) -> "TelegramBotClient":
    """Resuelve ``TelegramBotClient`` desde ``app.state`` con fallback al singleton de módulo."""
    client = getattr(request.app.state, "telegram_client", None)
    if client is not None:
        return client
    from api.controller import telegram_controller

    return telegram_controller.telegram_client


def get_telegram_command_handler(request: Request) -> "TelegramCommandHandler":
    """Resuelve ``TelegramCommandHandler`` desde ``app.state`` con fallback al singleton."""
    handler = getattr(request.app.state, "telegram_command_handler", None)
    if handler is not None:
        return handler
    from api.controller import telegram_controller

    return telegram_controller.command_handler


def attach_shared_resources(
    app: FastAPI,
    secure_client: httpx.AsyncClient,
    insecure_client: httpx.AsyncClient,
) -> None:
    """Enlaza los clientes HTTP compartidos y servicios sobre ``app.state`` en el startup."""
    app.state.http_client = secure_client
    app.state.http_client_insecure = insecure_client

    try:
        from api.controller import venezuela_controller

        dollar_svc = venezuela_controller.dollar_service
        dollar_svc.client.set_shared_clients(
            secure=secure_client, insecure=insecure_client
        )
        app.state.dollar_service = dollar_svc
    except Exception:
        dollar_svc = None
        logger.exception("No se pudieron inyectar los clientes HTTP compartidos en DollarService")

    try:
        from api.controller import telegram_controller

        tg_client = telegram_controller.telegram_client
        tg_client.set_shared_client(secure_client)
        app.state.telegram_client = tg_client

        tg_handler = telegram_controller.command_handler
        if dollar_svc is not None:
            tg_handler.set_dollar_service(dollar_svc)
        app.state.telegram_command_handler = tg_handler
    except Exception:
        logger.exception("No se pudieron inyectar los recursos compartidos de Telegram")

    try:
        alert_dispatcher.set_shared_client(secure_client)
    except Exception:
        logger.exception("No se pudo inyectar el cliente HTTP compartido en AlertDispatcher")


def detach_shared_resources(app: FastAPI) -> None:
    """Limpia las referencias a los clientes HTTP compartidos al apagar la app."""
    try:
        from api.controller import venezuela_controller

        venezuela_controller.dollar_service.client.set_shared_clients(
            secure=None, insecure=None
        )
    except Exception:
        logger.exception("No se pudieron limpiar los clientes HTTP compartidos de DollarService")

    try:
        from api.controller import telegram_controller

        telegram_controller.telegram_client.set_shared_client(None)
    except Exception:
        logger.exception("No se pudo limpiar el cliente HTTP compartido de TelegramBotClient")

    try:
        alert_dispatcher.set_shared_client(None)
    except Exception:
        logger.exception("No se pudo limpiar el cliente HTTP compartido de AlertDispatcher")

    for attr in (
        "http_client",
        "http_client_insecure",
        "dollar_service",
        "telegram_client",
        "telegram_command_handler",
    ):
        if hasattr(app.state, attr):
            setattr(app.state, attr, None)
