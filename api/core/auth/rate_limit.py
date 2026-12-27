"""Rate-limit en memoria (ventana deslizante) para endpoints de escritura.

Protege las rutas que disparan scraping o mutaciones en base de datos contra
abuso en ráfaga (DoS) sin añadir dependencias externas ni coste adicional.
"""

from collections import deque
import math
import threading
import time
from typing import Deque, Dict, Tuple

from fastapi import HTTPException, Request

from api.core.logging.logger import get_logger
from api.utils.constants.constants import Constants as c

logger = get_logger("rate_limit")


class SlidingWindowRateLimiter:
    """Limitador de peticiones por clave con ventana deslizante."""

    def __init__(self, max_requests: int, window_seconds: float) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> Tuple[bool, int]:
        """Registra un intento para ``key`` y retorna ``(permitido, retry_after)``."""
        now = time.monotonic()
        cutoff = now - self.window_seconds

        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()

            if len(bucket) >= self.max_requests:
                remaining = self.window_seconds - (now - bucket[0])
                retry_after = max(1, math.ceil(remaining))
                return False, retry_after

            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        """Limpia los contadores en memoria (útil para aislar tests)."""
        with self._lock:
            self._hits.clear()


def _client_key(request: Request) -> str:
    """Obtiene la IP del cliente (primer salto de ``X-Forwarded-For`` si existe)."""
    forwarded_for = request.headers.get("X-Forwarded-For")
    if forwarded_for:
        first_ip = forwarded_for.split(",")[0].strip()
        if first_ip:
            return first_ip
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


write_rate_limiter = SlidingWindowRateLimiter(
    max_requests=c.WRITE_RATE_LIMIT_MAX_REQUESTS,
    window_seconds=c.WRITE_RATE_LIMIT_WINDOW_SECONDS,
)


async def enforce_write_rate_limit(request: Request) -> None:
    """Dependencia FastAPI que aplica rate-limit a los endpoints de escritura."""
    key = _client_key(request)
    allowed, retry_after = write_rate_limiter.check(key)
    if not allowed:
        logger.warning(
            "Rate-limit excedido para %s en %s %s (retry_after=%ss)",
            key,
            request.method,
            request.url.path,
            retry_after,
        )
        raise HTTPException(
            status_code=c.STATUS_TOO_MANY_REQUESTS,
            detail=c.WRITE_RATE_LIMIT_EXCEEDED_MSG,
            headers={"Retry-After": str(retry_after)},
        )
