"""Middleware ASGI puro para correlación de peticiones vía ``X-Request-ID``."""

from contextvars import ContextVar
import re
import time
from typing import Awaitable, Callable, MutableMapping, Optional, Sequence, Tuple, cast
import uuid

from api.core.logging.logger import get_logger
from api.utils.constants.constants import Constants as c

request_id_var: ContextVar[Optional[str]] = ContextVar("request_id", default=None)

_HEADER_NAME_BYTES = c.REQUEST_ID_HEADER.lower().encode("latin-1")
_UNSAFE_REQUEST_ID_RE = re.compile(r"[\x00-\x20\x7f]+")

Scope = MutableMapping[str, object]
Message = MutableMapping[str, object]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

access_logger = get_logger("access")


def get_request_id() -> Optional[str]:
    """Devuelve el ``request_id`` del contexto actual, o ``None`` fuera de request."""
    return request_id_var.get()


def sanitize_request_id(raw: Optional[str]) -> str:
    """Normaliza un ``X-Request-ID`` entrante o genera un UUID4 seguro."""
    if raw:
        cleaned = _UNSAFE_REQUEST_ID_RE.sub("", raw.strip())[: c.REQUEST_ID_MAX_LENGTH]
        if cleaned:
            return cleaned
    return str(uuid.uuid4())


def _extract_request_id(headers: Sequence[Tuple[bytes, bytes]]) -> Optional[str]:
    for name, value in headers:
        if name.lower() == _HEADER_NAME_BYTES:
            return value.decode("latin-1")
    return None


class RequestIDMiddleware:
    """Middleware ASGI puro que propaga ``X-Request-ID`` y registra latencias HTTP."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        raw_headers = cast(
            Sequence[Tuple[bytes, bytes]], scope.get("headers") or ()
        )
        incoming = _extract_request_id(raw_headers)
        req_id = sanitize_request_id(incoming)
        req_id_bytes = req_id.encode("latin-1")

        token = request_id_var.set(req_id)
        method = str(scope.get("method") or "")
        path = str(scope.get("path") or "")
        status_code: Optional[int] = None
        start = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message.get("type") == "http.response.start":
                raw_status = message.get("status")
                if isinstance(raw_status, int):
                    status_code = raw_status
                existing_headers = list(
                    cast(
                        Sequence[Tuple[bytes, bytes]],
                        message.get("headers") or (),
                    )
                )
                filtered = [
                    (k, v)
                    for k, v in existing_headers
                    if k.lower() != _HEADER_NAME_BYTES
                ]
                filtered.append((_HEADER_NAME_BYTES, req_id_bytes))
                message = {**message, "headers": filtered}
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            effective_status = status_code if status_code is not None else 500
            try:
                access_logger.info(
                    "%s %s -> %s (%.2fms)",
                    method,
                    path,
                    effective_status,
                    duration_ms,
                    extra={
                        "method": method,
                        "path": path,
                        "status_code": effective_status,
                        "duration_ms": duration_ms,
                        "request_id": req_id,
                    },
                )
            finally:
                request_id_var.reset(token)
