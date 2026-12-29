import json
from contextlib import asynccontextmanager
from typing import Optional, Set
from urllib.parse import urlparse

import httpx

from api.core.config.config import get_settings
from api.core.logging.logger import get_logger
from api.utils.constants.constants import Constants as c

logger = get_logger("http_client")

_PROXY_FALLBACK_STATUS_CODES = frozenset({403, 429, 502, 503, 504})


def _scraping_proxy_config() -> tuple[Optional[str], str]:
    """Devuelve ``(proxy_url, mode)`` para scraping HTML según la config actual."""
    settings = get_settings()
    proxy_url = settings.get_scraping_proxy_url()
    mode = settings.SCRAPING_PROXY_MODE
    return proxy_url, mode


def _configured_bcv_host() -> Optional[str]:
    """Extrae el hostname configurado para el BCV (en minúsculas), si existe."""
    raw_url = (get_settings().OFFICIAL_MARKET_DATA_PROVIDER_URL or "").strip()
    if not raw_url:
        return None
    hostname = urlparse(raw_url).hostname
    return hostname.lower() if hostname else None


class HttpClient:
    """Cliente HTTP asíncrono real basado en ``httpx.AsyncClient``.

    Todos los métodos son ``async`` y realizan I/O no bloqueante, de modo que
    los ``asyncio.gather(...)`` de la capa de servicios/controladores se
    resuelven realmente en paralelo (a diferencia de ``requests``, que bloquea
    el event loop).

    Cada método acepta un ``client: httpx.AsyncClient`` opcional para reutilizar
    un único cliente por request. Si no se provee, se usa el **cliente
    compartido a nivel de app** (keep-alive entre requests, ver
    ``set_shared_clients`` y el ``lifespan`` de ``api/main.py``); si tampoco hay
    cliente compartido configurado, se crea uno efímero por llamada.

    Aislamiento de TLS: se mantienen dos clientes compartidos, uno con
    verificación TLS (``verify=True``, el normal) y otro sin ella
    (``verify=False``). El inseguro solo se usa cuando la llamada pide
    explícitamente ``verify=False`` (hoy, únicamente el scraping del BCV), de
    modo que la desactivación de TLS no se filtra al resto de fuentes.
    """

    def __init__(
        self,
        timeout: float = c.HTTP_TIMEOUT,
        insecure_hosts: Optional[Set[str]] = None,
    ):
        self._timeout = httpx.Timeout(timeout)
        # Clientes compartidos a nivel de app (los inyecta el lifespan). None
        # hasta que se configuren; en ese caso se cae a clientes efímeros.
        self._shared_secure = None
        self._shared_insecure = None
        # Hosts explícitos donde se permite verify=False; si es None se usa el
        # host configurado del BCV (OFFICIAL_MARKET_DATA_PROVIDER_URL).
        self._insecure_hosts = (
            {h.lower() for h in insecure_hosts}
            if insecure_hosts is not None
            else None
        )

    def _is_insecure_allowed(self, url: str) -> bool:
        """Indica si ``url`` pertenece al único host donde se permite omitir TLS."""
        hostname = urlparse(str(url)).hostname
        if not hostname:
            return False
        target = hostname.lower()
        if self._insecure_hosts is not None:
            return target in self._insecure_hosts
        bcv_host = _configured_bcv_host()
        return bcv_host is not None and target == bcv_host

    def set_shared_clients(self, secure=None, insecure=None):
        """Registra los ``AsyncClient`` compartidos de la app (keep-alive).

        :param secure: cliente con verificación TLS (``verify=True``).
        :param insecure: cliente sin verificación TLS (``verify=False``), usado
            solo para las llamadas que piden ``verify=False`` (BCV).
        """
        self._shared_secure = secure
        self._shared_insecure = insecure

    def scraping_proxy_config(self) -> tuple[Optional[str], str]:
        """Expone ``(proxy_url, mode)`` para scrapers con sesión efímera propia."""
        return _scraping_proxy_config()

    @staticmethod
    def should_retry_via_proxy(exc: BaseException) -> bool:
        """Indica si un error directo amerita reintentar una vez vía proxy."""
        if isinstance(exc, (httpx.TimeoutException, httpx.RequestError)):
            return True
        if isinstance(exc, httpx.HTTPStatusError):
            return exc.response.status_code in _PROXY_FALLBACK_STATUS_CODES
        return False

    def _shared_for(self, verify_flag):
        """Devuelve el cliente compartido adecuado según el perfil de verify."""
        if verify_flag is False:
            return self._shared_insecure
        return self._shared_secure

    @asynccontextmanager
    async def acquire(self, insecure: bool = False):
        """Cede un ``AsyncClient`` para varias peticiones concurrentes del request.

        Reutiliza el cliente compartido de la app si está configurado (no lo
        cierra: su ciclo de vida lo gobierna el ``lifespan``); si no, crea uno
        efímero y lo cierra al salir del bloque.

        :param insecure: si ``True``, usa el perfil sin verificación TLS.
        """
        shared = self._shared_insecure if insecure else self._shared_secure
        if shared is not None:
            yield shared
        else:
            async with httpx.AsyncClient(verify=(c.BCV_VERIFY_TLS if insecure else True)) as ephemeral:
                yield ephemeral

    async def get(self, url, params=None, headers=None, client=None):
        """GET que devuelve el cuerpo ya parseado como JSON.

        :param url: URL a consultar.
        :param params: query params opcionales.
        :param headers: cabeceras opcionales.
        :param client: ``httpx.AsyncClient`` a reutilizar; si es ``None`` se crea
            uno efímero por llamada.
        :return: el cuerpo de la respuesta deserializado (dict/list).
        """
        response = await self._send("GET", url, client=client, params=params, headers=headers)
        return self._parse_json(response)

    async def get_content(
        self,
        url,
        params=None,
        headers=None,
        verify=None,
        client=None,
        use_proxy: bool = False,
    ):
        """GET que devuelve el cuerpo crudo en bytes (p. ej. HTML para scraping).

        :param verify: verificación TLS (solo se aplica al crear un cliente
            efímero; con ``client`` provisto se usa la del cliente).
        :param client: ``httpx.AsyncClient`` a reutilizar, u ``None`` para uno efímero.
        :param use_proxy: si ``True`` y ``SCRAPING_PROXY_ENABLED=true``, enruta
            la petición por el proxy HTTP configurado (solo scrapers HTML).
        :return: ``response.content`` en bytes.
        """
        response = await self._send(
            "GET",
            url,
            client=client,
            params=params,
            headers=headers,
            verify=verify,
            use_proxy=use_proxy,
        )
        return response.content

    async def post(self, url, data=None, headers=None, client=None):
        """POST que devuelve el cuerpo ya parseado como JSON.

        :param data: form-data (dict) o contenido crudo (str/bytes ya serializados).
        :param client: ``httpx.AsyncClient`` a reutilizar, u ``None`` para uno efímero.
        :return: el cuerpo de la respuesta deserializado.
        """
        response = await self._send("POST", url, client=client, headers=headers, data=data)
        return self._parse_json(response)

    async def put(self, url, data=None, headers=None, client=None):
        """PUT que devuelve el cuerpo ya parseado como JSON (ver :meth:`post`)."""
        response = await self._send("PUT", url, client=client, headers=headers, data=data)
        return self._parse_json(response)

    async def delete(self, url, data=None, headers=None, client=None):
        """DELETE que devuelve el cuerpo ya parseado como JSON (ver :meth:`post`)."""
        response = await self._send("DELETE", url, client=client, headers=headers, data=data)
        return self._parse_json(response)

    async def patch(self, url, data=None, headers=None, client=None):
        """PATCH que devuelve el cuerpo ya parseado como JSON (ver :meth:`post`)."""
        response = await self._send("PATCH", url, client=client, headers=headers, data=data)
        return self._parse_json(response)

    async def _send_via_proxy(
        self,
        method,
        url,
        *,
        verify_flag: bool,
        proxy_url: str,
        request_kwargs: dict,
    ):
        """Ejecuta una única petición vía proxy sin exponer credenciales en logs."""
        try:
            async with httpx.AsyncClient(verify=verify_flag, proxy=proxy_url) as proxied:
                response = await proxied.request(method, url, **request_kwargs)
            response.raise_for_status()
            return response
        except httpx.HTTPStatusError:
            raise
        except httpx.RequestError as exc:
            # Redacta el detalle del error para no filtrar credenciales del proxy.
            target_host = urlparse(str(url)).hostname or "unknown"
            raise httpx.ConnectError(
                f"Fallo de conexión a través del proxy hacia {target_host}"
            ) from exc

    async def _send(
        self,
        method,
        url,
        *,
        client=None,
        params=None,
        headers=None,
        data=None,
        verify=None,
        use_proxy: bool = False,
    ):
        """Ejecuta la petición HTTP y valida el estado de la respuesta.

        Reutiliza el ``client`` provisto (para peticiones concurrentes del mismo
        request) o crea uno efímero aplicando ``verify``. Lanza
        ``raise_for_status`` para que ``source_guard`` traduzca los errores.
        """
        request_kwargs = {
            "params": params,
            "headers": headers,
            "timeout": self._timeout,
        }
        request_kwargs.update(self._body_kwargs(data))

        if client is not None:
            # Reutiliza el AsyncClient explícito del request. `verify` es una
            # opción a nivel de cliente en httpx, ya fijada al construirlo.
            response = await client.request(method, url, **request_kwargs)
            response.raise_for_status()
            return response

        # httpx expone `verify` a nivel de cliente, no por request.
        verify_flag = True if verify is None else verify
        if verify_flag is False and not self._is_insecure_allowed(url):
            rejected_host = urlparse(str(url)).hostname
            raise ValueError(
                "La desactivación de TLS (verify=False) solo está permitida "
                f"para el host del BCV; host rechazado: {rejected_host!r}"
            )

        proxy_url, proxy_mode = _scraping_proxy_config() if use_proxy else (None, "fallback")
        if proxy_url and proxy_mode == "always":
            return await self._send_via_proxy(
                method,
                url,
                verify_flag=verify_flag,
                proxy_url=proxy_url,
                request_kwargs=request_kwargs,
            )

        try:
            shared = self._shared_for(verify_flag)
            if shared is not None:
                # Cliente compartido de la app (keep-alive entre requests). No
                # se cierra aquí: lo gestiona el lifespan.
                response = await shared.request(method, url, **request_kwargs)
            else:
                # Sin cliente compartido configurado: efímero por llamada.
                async with httpx.AsyncClient(verify=verify_flag) as owned_client:
                    response = await owned_client.request(method, url, **request_kwargs)
            response.raise_for_status()
            return response
        except Exception as exc:
            if proxy_url and proxy_mode == "fallback" and self.should_retry_via_proxy(exc):
                target_host = urlparse(str(url)).hostname or "unknown"
                logger.warning(
                    "Scraping directo falló hacia %s (%s); reintentando vía proxy configurado.",
                    target_host,
                    type(exc).__name__,
                )
                return await self._send_via_proxy(
                    method,
                    url,
                    verify_flag=verify_flag,
                    proxy_url=proxy_url,
                    request_kwargs=request_kwargs,
                )
            raise

    @staticmethod
    def _parse_json(response):
        """Parsea el cuerpo como JSON tolerando caracteres de control crudos.

        Algunas fuentes P2P (p. ej. Bybit) devuelven anuncios cuyo texto libre
        incluye saltos de línea/tabs **sin escapar** dentro de las cadenas JSON.
        El parseo estricto de ``response.json()`` (json.loads con ``strict=True``)
        lanzaría ``JSONDecodeError`` ante esos caracteres, tumbando la fuente de
        forma intermitente. Con ``strict=False`` se permiten dentro de strings;
        el JSON bien formado se interpreta de forma idéntica.
        """
        return json.loads(response.text, strict=False)

    @staticmethod
    def _body_kwargs(data):
        """Traduce ``data`` a los kwargs de cuerpo que espera httpx.

        Devuelve ``{"content": ...}`` para str/bytes (JSON ya serializado) o
        ``{"data": ...}`` para form-data (dict); ``{}`` si no hay cuerpo.
        """
        # httpx distingue el form-data (dict) del contenido crudo (str/bytes,
        # p. ej. un JSON ya serializado con su propio Content-Type).
        if data is None:
            return {}
        if isinstance(data, (str, bytes)):
            return {"content": data}
        return {"data": data}
