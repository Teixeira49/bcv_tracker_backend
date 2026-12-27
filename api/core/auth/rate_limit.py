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
    """Limitador de peticiones por clave con ventana deslizante y memoria acotada."""

    def __init__(
        self,
        max_requests: int,
        window_seconds: float,
        max_keys: int = c.WRITE_RATE_LIMIT_MAX_KEYS,
    ) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._hits: Dict[str, Deque[float]] = {}
        self._lock = threading.Lock()

    def _evict_expired(self, cutoff: float) -> None:
        expired_keys = [
            key
            for key, bucket in self._hits.items()
            if not bucket or bucket[-1] <= cutoff
        ]
        for key in expired_keys:
            self._hits.pop(key, None)

    def check(self, key: str) -> Tuple[bool, int]:
        """Registra un intento para ``key`` y retorna ``(permitido, retry_after)``."""
        now = time.monotonic()
        cutoff = now - self.window_seconds

        with self._lock:
            bucket = self._hits.get(key)
            if bucket is not None:
                while bucket and bucket[0] <= cutoff:
                    bucket.popleft()
                if not bucket:
                    self._hits.pop(key, None)
                    bucket = None

            if bucket is None:
                if len(self._hits) >= self.max_keys:
                    self._evict_expired(cutoff)
                if len(self._hits) >= self.max_keys:
                    oldest_key = next(iter(self._hits))
                    self._hits.pop(oldest_key, None)
                bucket = deque()
                self._hits[key] = bucket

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
    """Obtiene la IP del cliente priorizando headers de proxy confiables."""
    vercel_ip = request.headers.get("X-Vercel-Forwarded-For")
    if vercel_ip:
        first_ip = vercel_ip.split(",")[0].strip()
        if first_ip:
            return first_ip

    real_ip = request.headers.get("X-Real-IP")
    if real_ip and real_ip.strip():
        return real_ip.strip()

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
    max_keys=c.WRITE_RATE_LIMIT_MAX_KEYS,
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
