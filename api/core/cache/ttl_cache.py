"""Caché en memoria con TTL y cota máxima de entradas para tasas en vivo.

Evita golpear repetidamente las fuentes externas (BCV, Yadio, P2P, Airtm,
DolarAPI, Exchange Monitor) cuando varios clientes consultan en ráfaga:
- Un HIT responde de inmediato sin I/O externo.
- El valor se copia profundamente (``copy.deepcopy``) al leer y al guardar para
  impedir que una mutación accidental del caller corrompa la caché.
- Nunca se cachean excepciones.
- Se purgan entradas expiradas y se respeta ``max_entries`` para acotar memoria.
"""

from collections import OrderedDict
import copy
import threading
import time
from typing import Any, Awaitable, Callable, Optional, Tuple

from api.utils.constants.constants import Constants as c


class TTLCache:
    """Caché TTL en memoria segura para concurrencia básica y memoria acotada."""

    def __init__(self, max_entries: int = c.CACHE_MAX_ENTRIES) -> None:
        self.max_entries = max_entries
        self._store: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()
        self._lock = threading.Lock()

    def _evict_expired(self, now: float) -> None:
        expired = [k for k, (expires_at, _val) in self._store.items() if expires_at <= now]
        for key in expired:
            self._store.pop(key, None)

    def get(self, key: str) -> Optional[Any]:
        """Retorna una copia profunda del valor si existe y no expiró; si no, ``None``."""
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if expires_at <= now:
                self._store.pop(key, None)
                return None
            self._store.move_to_end(key)
            return copy.deepcopy(value)

    def set(self, key: str, value: Any, ttl: float) -> None:
        """Almacena una copia profunda de ``value`` bajo ``key`` durante ``ttl`` segundos."""
        if ttl <= 0:
            return
        now = time.monotonic()
        expires_at = now + ttl
        stored = copy.deepcopy(value)

        with self._lock:
            if key in self._store:
                self._store.pop(key, None)
            elif len(self._store) >= self.max_entries:
                self._evict_expired(now)
                while len(self._store) >= self.max_entries:
                    self._store.popitem(last=False)
            self._store[key] = (expires_at, stored)

    async def get_or_fetch(
        self,
        key: str,
        ttl: float,
        fetcher: Callable[[], Awaitable[Any]],
    ) -> Any:
        """Devuelve el valor cacheado o ejecuta ``fetcher()`` en caso de MISS."""
        cached = self.get(key)
        if cached is not None:
            return cached
        fresh = await fetcher()
        self.set(key, fresh, ttl)
        return copy.deepcopy(fresh)

    def invalidate_prefix(self, prefix: str) -> int:
        """Elimina todas las entradas cuya clave comience con ``prefix``."""
        with self._lock:
            to_delete = [k for k in self._store if k.startswith(prefix)]
            for key in to_delete:
                self._store.pop(key, None)
            return len(to_delete)

    def clear(self) -> None:
        """Vacía por completo la caché (útil para aislar tests)."""
        with self._lock:
            self._store.clear()


live_rate_cache = TTLCache(max_entries=c.CACHE_MAX_ENTRIES)
