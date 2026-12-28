"""Logging central y reutilizable del proyecto.

Este módulo es el **estándar** de logging de DolarTracker: todo el código nuevo
debe registrar eventos con ``get_logger(__name__)`` y los niveles del módulo
``logging`` (``info``/``warning``/``error``/``exception``) en lugar de usar
``print()`` (ver ``.agents/rules/logging-convention.md``).

- Los loggers cuelgan de un único namespace (``Constants.LOGGER_NAMESPACE``),
  de modo que se configuran en un solo punto sin pisar la config de uvicorn.
- El nivel es configurable por entorno con ``LOG_LEVEL`` (``INFO`` por defecto).
- El formato soporta ``LOG_FORMAT=json|text`` (``text`` en debug, ``json`` en
  producción) e incluye ``request_id`` correlacionado vía ``contextvars``.
"""

import json
import logging
from typing import Any, Dict, List, Optional

from api.core.config.config import get_settings
from api.utils.constants.constants import Constants as c

_EXTRA_FIELDS = ("method", "path", "status_code", "duration_ms", "source")


def _resolve_request_id(record: logging.LogRecord) -> Optional[str]:
    explicit = getattr(record, "request_id", None)
    if explicit:
        return str(explicit)
    from api.core.middleware.request_id import get_request_id

    return get_request_id()


class RequestIDLogFilter(logging.Filter):
    """Adjunta ``request_id`` del ``ContextVar`` al ``LogRecord`` en emisión."""

    def filter(self, record: logging.LogRecord) -> bool:
        if getattr(record, "request_id", None) is None:
            from api.core.middleware.request_id import get_request_id

            setattr(record, "request_id", get_request_id())
        return True


_REQUEST_ID_FILTER = RequestIDLogFilter()


class JsonLogFormatter(logging.Formatter):
    """Formateador JSON estructurado de una línea por registro."""

    def __init__(self, datefmt: Optional[str] = c.LOG_DATE_FORMAT) -> None:
        super().__init__(datefmt=datefmt)

    def format(self, record: logging.LogRecord) -> str:
        payload: Dict[str, Any] = {
            "timestamp": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "request_id": _resolve_request_id(record),
            "message": record.getMessage(),
        }
        for key in _EXTRA_FIELDS:
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        if record.stack_info:
            payload["stack_info"] = self.formatStack(record.stack_info)
        return json.dumps(payload, ensure_ascii=False, default=str)


class TextLogFormatter(logging.Formatter):
    """Formateador legible para consola con prefijo ``[req=<id>]`` cuando aplica."""

    def __init__(
        self,
        fmt: str = c.LOG_FORMAT,
        datefmt: Optional[str] = c.LOG_DATE_FORMAT,
    ) -> None:
        super().__init__(fmt=fmt, datefmt=datefmt)

    def format(self, record: logging.LogRecord) -> str:
        req_id = _resolve_request_id(record)
        original_msg = record.msg
        original_args = record.args
        try:
            if req_id:
                rendered = record.getMessage()
                record.msg = f"[req={req_id}] {rendered}"
                record.args = ()
            return super().format(record)
        finally:
            record.msg = original_msg
            record.args = original_args


def build_log_formatter(log_format: str) -> logging.Formatter:
    """Construye el ``logging.Formatter`` para ``json`` o ``text``."""
    if log_format == c.LOG_FORMAT_TEXT:
        return TextLogFormatter(fmt=c.LOG_FORMAT, datefmt=c.LOG_DATE_FORMAT)
    return JsonLogFormatter(datefmt=c.LOG_DATE_FORMAT)


def configure_logging() -> logging.Logger:
    """Configura el logging del proyecto una sola vez (idempotente).

    Aplica el nivel (``LOG_LEVEL`` del entorno, o ``INFO`` por defecto),
    el formato (``LOG_FORMAT=json|text``, o ``text`` en debug / ``json`` en
    producción) y el handler de alertas sobre el logger namespace del proyecto.
    """
    settings = get_settings()
    level_name = (settings.LOG_LEVEL or c.LOG_LEVEL_DEFAULT).strip().upper()
    level = getattr(logging, level_name, logging.INFO)
    log_format = settings.get_log_format()
    formatter = build_log_formatter(log_format)

    root = logging.getLogger(c.LOGGER_NAMESPACE)
    root.setLevel(level)

    stream_handlers: List[logging.Handler] = [
        h for h in root.handlers if getattr(h, "_dolartracker_stream", False)
    ]
    if not stream_handlers:
        new_handler: logging.Handler = logging.StreamHandler()
        setattr(new_handler, "_dolartracker_stream", True)
        new_handler.addFilter(_REQUEST_ID_FILTER)
        new_handler.setFormatter(formatter)
        root.addHandler(new_handler)
    else:
        for existing_handler in stream_handlers:
            if _REQUEST_ID_FILTER not in existing_handler.filters:
                existing_handler.addFilter(_REQUEST_ID_FILTER)
            existing_handler.setFormatter(formatter)

    # Import diferido para evitar ciclo circular (alerts/* usa get_logger).
    from api.core.alerts.logging_handler import AlertLoggingHandler

    if not any(isinstance(h, AlertLoggingHandler) for h in root.handlers):
        root.addHandler(AlertLoggingHandler())

    # No propagar al root de logging para evitar líneas duplicadas cuando
    # uvicorn ya configura su propio handler en la raíz.
    root.propagate = False
    return root


def get_logger(name: str) -> logging.Logger:
    """Devuelve un logger namespaced del proyecto (``dolartracker.<name>``).

    :param name: nombre del módulo/componente (habitualmente ``__name__``).
    """
    lg = logging.getLogger(f"{c.LOGGER_NAMESPACE}.{name}")
    if _REQUEST_ID_FILTER not in lg.filters:
        lg.addFilter(_REQUEST_ID_FILTER)
    return lg
