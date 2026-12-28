"""Handler de logging que reenvía errores del proyecto al sistema de alertas."""

import asyncio
import logging
import threading
from typing import Coroutine, Optional

import api.core.alerts.dispatcher as dispatcher_module
from api.core.alerts.models import (
    AlertEvent,
    AlertSeverity,
    is_in_internal_alert_dispatch,
)
from api.utils.constants.constants import Constants as c

_ALERTS_LOGGER_PREFIX = f"{c.LOGGER_NAMESPACE}.alerts"


def _consume_task_exception(task: asyncio.Task) -> None:
    """Consume excepciones de tareas en segundo plano para evitar warnings de asyncio."""
    if not task.cancelled():
        try:
            task.exception()
        except Exception:
            pass


def _run_coro_safely(coro: Coroutine) -> None:
    """Ejecuta una corrutina de alerta en hilo separado sin propagar excepciones."""
    try:
        asyncio.run(coro)
    except Exception:
        pass


class AlertLoggingHandler(logging.Handler):
    """Captura logs ``ERROR``/``CRITICAL`` de ``dolartracker`` y los envía a ``AlertDispatcher``."""

    def __init__(
        self,
        level: int = logging.ERROR,
        dispatcher: Optional[dispatcher_module.AlertDispatcher] = None,
    ):
        super().__init__(level=level)
        self._dispatcher = dispatcher

    def _should_ignore(self, record: logging.LogRecord) -> bool:
        """Evita recursión sobre ``dolartracker.alerts``, despacho interno y ``skip_alert``."""
        if is_in_internal_alert_dispatch():
            return True
        if getattr(record, "skip_alert", False):
            return True
        if record.name == _ALERTS_LOGGER_PREFIX or record.name.startswith(
            f"{_ALERTS_LOGGER_PREFIX}."
        ):
            return True
        return record.levelno < self.level

    def _build_event(self, record: logging.LogRecord) -> AlertEvent:
        severity: AlertSeverity = (
            "critical" if record.levelno >= logging.CRITICAL else "error"
        )
        error_type = (
            record.exc_info[0].__name__
            if (record.exc_info and record.exc_info[0])
            else "LogError"
        )
        return AlertEvent(
            source=record.name,
            error_type=error_type,
            message=record.getMessage(),
            severity=severity,
            details={
                "logger": record.name,
                "level": record.levelname,
                "module": record.module,
                "line": record.lineno,
            },
        )

    def _dispatch(self, event: AlertEvent) -> None:
        coro = (
            self._dispatcher.notify(event)
            if self._dispatcher is not None
            else dispatcher_module.dispatch_alert(event)
        )
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            threading.Thread(
                target=_run_coro_safely,
                args=(coro,),
                daemon=True,
            ).start()
            return

        task = loop.create_task(coro)
        task.add_done_callback(_consume_task_exception)

    def emit(self, record: logging.LogRecord) -> None:
        """Convierte el ``LogRecord`` en ``AlertEvent`` y lo despacha sin bloquear ni fallar."""
        if self._should_ignore(record):
            return
        try:
            event = self._build_event(record)
            self._dispatch(event)
        except Exception:
            pass
