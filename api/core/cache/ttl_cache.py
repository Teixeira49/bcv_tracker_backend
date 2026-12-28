"""Caché en memoria con TTL, interfaz de store desacoplada y singleflight.

Evita golpear repetidamente las fuentes externas (BCV, Yadio, P2P, Airtm,
DolarAPI, Exchange Monitor) cuando varios clientes consultan en ráfaga:
- Un HIT responde de inmediato sin I/O externo.
- Singleflight por ``(event_loop, key)``: ``N`` corrutinas concurrentes sobre una
  misma clave expirada/ausente ejecutan ``fetcher()`` una sola vez y comparten
  el resultado (o propagan la excepción sin cachearla).
- El valor se copia profundamente (``copy.deepcopy``) una sola vez al almacenar
  en MISS y al leer en HIT/espera para impedir mutaciones accidentales sin
  duplicar copias innecesarias en el camino de MISS.
- Nunca se cachean excepciones.
- Se purgan entradas expiradas y se respeta ``max_entries`` para acotar memoria.
"""

import asyncio
from collections import OrderedDict
import copy
import threading
import time
from typing import (
    Any,
    Awaitable,
    Callable,
    Dict,
    Optional,
    Protocol,
    Tuple,
    runtime_checkable,
)

from api.utils.constants.constants import Constants as c


@runtime_checkable
class RateCacheStore(Protocol):
    """Interfaz desacoplada de almacenamiento TTL para tasas y contadores.

    Permite enchufar un backend distribuido (p. ej. Upstash Redis) en el futuro
    sin modificar los servicios ni controladores consumidores.
    """

    def get(self, key: str) -> Optional[Any]:
        """Recupera un valor vigente por clave o ``None`` si no existe/expiró."""
        ...

    def set(self, key: str, value: Any, ttl: float) -> None:
        """Almacena ``value`` bajo ``key`` durante ``ttl`` segundos."""
        ...

    async def get_or_fetch(
        self,
        key: str,
        ttl: float,
        fetcher: Callable[[], Awaitable[Any]],
    ) -> Any:
        """Devuelve el valor cacheado o resuelve ``fetcher()`` en MISS."""
        ...

    def invalidate_prefix(self, prefix: str) -> int:
        """Elimina todas las entradas cuya clave comience con ``prefix``."""
        ...

    def clear(self) -> None:
        """Vacía por completo el store."""
        ...


CacheBackend = RateCacheStore


class TTLCache:
    """Caché TTL en memoria segura para concurrencia, con singleflight por clave."""

    def __init__(self, max_entries: int = c.CACHE_MAX_ENTRIES) -> None:
        self.max_entries = max_entries
        self._store: "OrderedDict[str, Tuple[float, Any]]" = OrderedDict()
        self._inflight: Dict[Tuple[asyncio.AbstractEventLoop, str], "asyncio.Future[Any]"] = {}
        self._generation = 0
        self._lock = threading.Lock()

    def _evict_expired(self, now: float) -> None:
        expired = [k for k, (expires_at, _val) in self._store.items() if expires_at <= now]
        for key in expired:
            self._store.pop(key, None)

    def _store_locked(self, key: str, stored: Any, ttl: float) -> None:
        now = time.monotonic()
        expires_at = now + ttl
        if key in self._store:
            self._store.pop(key, None)
        elif len(self._store) >= self.max_entries:
            self._evict_expired(now)
            while len(self._store) >= self.max_entries:
                self._store.popitem(last=False)
        self._store[key] = (expires_at, stored)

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
        stored = copy.deepcopy(value)
        with self._lock:
            self._store_locked(key, stored, ttl)

    async def get_or_fetch(
        self,
        key: str,
        ttl: float,
        fetcher: Callable[[], Awaitable[Any]],
    ) -> Any:
        """Devuelve el valor cacheado o ejecuta ``fetcher()`` una sola vez por clave."""
        cached = self.get(key)
        if cached is not None:
            return cached

        loop = asyncio.get_running_loop()
        inflight_key = (loop, key)
        is_leader = False

        with self._lock:
            now = time.monotonic()
            entry = self._store.get(key)
            if entry is not None:
                expires_at, value = entry
                if expires_at > now:
                    self._store.move_to_end(key)
                    return copy.deepcopy(value)
                self._store.pop(key, None)

            existing = self._inflight.get(inflight_key)
            if existing is None or existing.done():
                future: "asyncio.Future[Any]" = loop.create_future()
                self._inflight[inflight_key] = future
                generation = self._generation
                is_leader = True
            else:
                future = existing
                generation = self._generation

        if not is_leader:
            result = await asyncio.shield(future)
            return copy.deepcopy(result)

        try:
            fresh = await fetcher()
            if ttl > 0:
                stored = copy.deepcopy(fresh)
                with self._lock:
                    if self._generation == generation:
                        self._store_locked(key, stored, ttl)
            else:
                stored = fresh
            if not future.done():
                future.set_result(stored)
            return fresh
        except asyncio.CancelledError:
            if not future.done():
                future.cancel()
            raise
        except BaseException as exc:
            if not future.done():
                future.set_exception(exc)
            raise
        finally:
            with self._lock:
                if self._inflight.get(inflight_key) is future:
                    self._inflight.pop(inflight_key, None)
            if future.done() and not future.cancelled():
                future.exception()

    def invalidate_prefix(self, prefix: str) -> int:
        """Elimina todas las entradas cuya clave comience con ``prefix``."""
        with self._lock:
            to_delete = [k for k in self._store if k.startswith(prefix)]
            for key in to_delete:
                self._store.pop(key, None)
            return len(to_delete)

    def clear(self) -> None:
        """Vacía por completo la caché y limpia el registro de fetches en vuelo."""
        with self._lock:
            self._generation += 1
            self._store.clear()
            self._inflight.clear()


live_rate_cache = TTLCache(max_entries=c.CACHE_MAX_ENTRIES)
