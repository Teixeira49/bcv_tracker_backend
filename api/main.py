from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, FileResponse, Response
import traceback
from dotenv import load_dotenv

# Carga las variables de entorno desde el archivo .env
# Buscamos el archivo .env en la raíz del proyecto (un nivel arriba de /api)
env_path = Path(__file__).resolve().parent.parent / '.env'
load_dotenv(dotenv_path=env_path)

# Configura el logging estructurado del proyecto una sola vez, antes de montar
# la app, para que tanto el lifespan como los handlers registren con formato y
# niveles consistentes (ver api/core/logging/logger.py).
from api.core.logging.logger import configure_logging, get_logger
configure_logging()
logger = get_logger("main")

from api.openapi.redoc_theme import get_custom_redoc_html


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Ciclo de vida de la app: inicializa el esquema de la BD UNA sola vez.

    ``init_db()`` (``create_all``) se ejecuta aquí, en el arranque, y ya no en
    cada operación de escritura (antes se llamaba por request en
    ``save_currencies_to_db`` / ``save_platform_date``). El esquema versionado lo
    gobierna Alembic (``alembic upgrade head``); este ``create_all`` es una
    garantía idempotente de que las tablas existan en entornos efímeros
    (serverless / cold start), sin sustituir a las migraciones.

    Un fallo de inicialización (p. ej. BD momentáneamente inaccesible) se registra
    pero NO aborta el arranque: los endpoints en vivo (scraping) siguen operativos
    y solo los que tocan BD degradarían de forma controlada.

    Además crea los ``httpx.AsyncClient`` **compartidos a nivel de app** (uno con
    verificación TLS y otro sin ella, este último solo para el host del BCV) y
    los inyecta en el ``HttpClient`` del servicio, para reutilizar conexiones
    (keep-alive TCP/TLS) entre requests. En serverless (Fluid Compute) la
    instancia se reutiliza, así que el pool persiste; se cierran limpiamente en
    el shutdown.
    """
    from api.core.config.config import Config, get_settings

    settings = get_settings()
    db_url = (settings.DATABASE_URL or "").strip()
    if (
        Config.is_debug()
        or db_url.startswith("sqlite")
        or settings.RUN_INIT_DB_ON_STARTUP
    ):
        try:
            from api.services.bd_service import init_db
            init_db()
        except Exception:
            logger.exception("Fallo al inicializar el esquema de la BD en el arranque")

    import httpx
    from api.core.dependencies import attach_shared_resources, detach_shared_resources
    from api.utils.constants.constants import Constants as c
    secure_client = httpx.AsyncClient(verify=True)
    # `verify=c.BCV_VERIFY_TLS` (False): cliente sin TLS reservado al host del
    # BCV; HttpClient solo lo usa cuando verify=False y el host coincide con BCV.
    insecure_client = httpx.AsyncClient(verify=c.BCV_VERIFY_TLS)
    attach_shared_resources(app, secure_client, insecure_client)

    try:
        yield
    finally:
        detach_shared_resources(app)
        await secure_client.aclose()
        await insecure_client.aclose()


# Configuramos la app desactivando las docs por defecto para personalizarlas
app = FastAPI(
    title="DolarTracker",
    redoc_url=None, # Desactivamos el ReDoc nativo para usar nuestra versión premium
    docs_url=None,  # Desactivamos el Swagger nativo para inyectar nuestro CSS oscuro
    lifespan=lifespan,
)

def custom_openapi():
    if app.openapi_schema:
        return app.openapi_schema
    
    from fastapi.openapi.utils import get_openapi
    
    openapi_schema = get_openapi(
        title=app.title,
        version=app.version,
        summary=app.summary,
        description=app.description,
        routes=app.routes,
        tags=app.openapi_tags,
        contact=app.contact,
        license_info=app.license_info,
    )
    
    # Añadimos el logo de la marca para ReDoc
    openapi_schema["info"]["x-logo"] = {
        "url": "/logo_center.svg",
        "altText": "DolarTracker Logo"
    }

    # FastAPI agrupa dos Security() dentro de una misma dependencia como un solo
    # objeto (AND en OpenAPI 3). En runtime aceptamos QStashSignature O
    # BearerAuth, así que normalizamos a entradas separadas (OR en OpenAPI 3).
    for path_item in openapi_schema.get("paths", {}).values():
        if not isinstance(path_item, dict):
            continue
        for operation in path_item.values():
            if not isinstance(operation, dict) or "security" not in operation:
                continue
            normalized = []
            for req in operation["security"]:
                if isinstance(req, dict) and "QStashSignature" in req and "BearerAuth" in req:
                    normalized.append({"QStashSignature": req["QStashSignature"]})
                    normalized.append({"BearerAuth": req["BearerAuth"]})
                    for key, value in req.items():
                        if key not in ("QStashSignature", "BearerAuth"):
                            normalized.append({key: value})
                else:
                    normalized.append(req)
            operation["security"] = normalized

    app.openapi_schema = openapi_schema
    return app.openapi_schema

setattr(app, "openapi", custom_openapi)

try:
    # Fail-fast: valida las variables de entorno requeridas antes de montar la
    # app, para abortar con un mensaje que nombre la variable faltante en lugar
    # del error críptico de httpx en cada request.
    from api.core.config.config import Config
    Config.validate()

    # Intenta importar tus módulos normalmente
    from api.utils.html.root_html import root_html
    from api.utils.constants.constants import Constants as c
    # El router de negocio lo POSEE la versión (ver api/router/v1.py y
    # docs/architecture/api-versioning.md): v1 ensambla los controllers por país.
    from api.router.v1 import router as v1_router
    from api.utils.constants.tags_metadata import tags_metadata
    from api.controller.docs_controller import router as docs_router
    from api.controller.health_controller import router as health_router
    from api.controller.telegram_controller import router as telegram_router

    app.title = c.APP_NAME
    app.summary = c.APP_SUMMARY
    app.description = c.APP_DESCRIPTION
    app.version = c.VERSION
    app.license_info = c.APP_LICENSE
    app.contact = c.APP_CONTACT
    app.openapi_tags = tags_metadata

    from api.core.middleware import RequestIDMiddleware

    app.add_middleware(
        CORSMiddleware,
        allow_origins=Config.get_cors_origins(),
        allow_credentials=False,
        allow_methods=list(c.CORS_ALLOW_METHODS),
        allow_headers=list(c.CORS_ALLOW_HEADERS),
        expose_headers=list(c.CORS_EXPOSE_HEADERS),
    )
    # Middleware ASGI más externo: envuelve incluso ServerErrorMiddleware para
    # garantizar X-Request-ID y request_id en errores 500 no controlados.
    _orig_build_middleware_stack = app.build_middleware_stack

    def _build_middleware_stack_with_request_id():
        return RequestIDMiddleware(_orig_build_middleware_stack())

    setattr(app, "build_middleware_stack", _build_middleware_stack_with_request_id)
    
    # Endpoints de negocio: el router de versión v1 se monta bajo `/api/v1`
    # (Constants.API_V1_STR). v1 ya ensambla los controllers por país, que
    # aportan su segmento (`/venezuela`) → resultado `/api/v1/venezuela/...`.
    # Un futuro v2 se montaría análogamente con API_V2_STR sin tocar v1.
    app.include_router(v1_router, prefix=c.API_V1_STR)
    # Infraestructura sin versionar: la documentación y el health/monitoreo
    # exponen URLs estables e independientes de la versión del contrato.
    app.include_router(docs_router)  # Inyectamos el router de documentación
    app.include_router(health_router) # Inyectamos el router de monitoreo
    app.include_router(telegram_router)  # Webhook del bot de Telegram

    from fastapi import Request
    from starlette.exceptions import HTTPException as StarletteHTTPException
    from api.core.alerts import AlertEvent, dispatch_alert
    from api.core.errors.exceptions import ExternalSourceError
    from api.core.response.response_wrapper import error_response

    @app.exception_handler(ExternalSourceError)
    async def external_source_error_handler(request: Request, exc: ExternalSourceError):
        # Traduce el fallo de una fuente externa (BCV, Yadio, Binance, Bybit,
        # Airtm, Exchange Monitor) al código
        # HTTP semántico (408 timeout / 502 fuente caída) usando el envelope de
        # error estándar, en lugar de un 200 con datos vacíos o un 500 confuso.
        await dispatch_alert(
            AlertEvent(
                source=exc.source,
                error_type=type(exc).__name__,
                message=exc.message,
                severity="error",
                endpoint=f"{request.method} {request.url.path}",
            )
        )
        return error_response(message=exc.message, status_code=exc.status_code)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        # Renderiza CUALQUIER HTTPException (400, 404, el 500 de los controllers,
        # etc.) con el mismo envelope `ErrorResponse` {status, message} que el
        # resto de la API, en lugar del `{"detail": ...}` por defecto de FastAPI.
        # Así el shape documentado en `responses={}` coincide con el real y el
        # frontend consume errores y éxitos con el mismo esquema.
        if exc.status_code >= 500:
            await dispatch_alert(
                AlertEvent(
                    source="api",
                    error_type=f"HTTP{exc.status_code}",
                    message=str(exc.detail),
                    severity="error",
                    endpoint=f"{request.method} {request.url.path}",
                )
            )
        return error_response(
            message=str(exc.detail),
            status_code=exc.status_code,
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception):
        # Red de seguridad: cualquier excepción no controlada colapsa a un 500
        # uniforme. Se registra el traceback en el servidor (no se pierde la
        # información) pero al cliente solo se le devuelve un mensaje genérico,
        # sin filtrar detalles internos.
        logger.exception(
            "Excepción no controlada en %s %s",
            request.method,
            request.url.path,
            extra={"skip_alert": True},
        )
        await dispatch_alert(
            AlertEvent(
                source="api",
                error_type=type(exc).__name__,
                message=str(exc),
                severity="critical",
                endpoint=f"{request.method} {request.url.path}",
            )
        )
        return error_response(
            message=c.INTERNAL_ERROR_MSG,
            status_code=c.STATUS_INTERNAL_SERVER_ERROR,
        )

    @app.get("/", response_class=HTMLResponse, tags=["Root"], summary="Página de bienvenida", include_in_schema=False)
    def root():
        """Sirve la página de bienvenida (HTML) con el nombre y versión de la app."""
        # Pasamos dinámicamente el nombre y la versión desde las constantes
        html_content = root_html(c.APP_NAME, c.VERSION)
        return HTMLResponse(content=html_content, status_code=200)

except Exception as e:
    # Fallback en caso de error de inicialización (completamente autocontenido:
    # no asume que Config, error_response ni los templates hayan importado).
    from fastapi.responses import JSONResponse

    tb = traceback.format_exc()
    error_message = str(e)
    logger.exception("Error crítico durante la inicialización de la app")
    app.title = "DolarTracker - Import Error"

    def _fallback_is_debug() -> bool:
        try:
            from api.core.config.config import Config

            return Config.is_debug()
        except Exception:
            import os

            raw_debug = os.environ.get("APP_DEBUG")
            if raw_debug is not None and raw_debug.strip() != "":
                norm = raw_debug.strip().lower()
                if norm in ("true", "1", "yes", "on"):
                    return True
                if norm in ("false", "0", "no", "off"):
                    return False
            return os.environ.get("ENV", "").strip().lower() in (
                "development",
                "dev",
                "local",
            )

    def _render_fallback_error_html(is_debug: bool) -> str:
        title = "Error de inicialización" if is_debug else "Servicio temporalmente no disponible"
        message = (
            error_message
            if is_debug
            else "El servicio no está disponible en este momento. Intenta nuevamente más tarde."
        )
        detail_hint = "Modo debug activo: revisa el detalle técnico del fallo." if is_debug else None
        debug_url = "/__import_error" if is_debug else None
        try:
            from api.utils.html.error_html import error_html
            return error_html(
                title=title,
                message=message,
                status_code=503,
                detail_hint=detail_hint,
                debug_url=debug_url,
            )
        except Exception:
            import html as _html
            safe_title = _html.escape(title, quote=True)
            safe_message = _html.escape(message, quote=True)
            return (
                "<!DOCTYPE html><html lang='es'><head><meta charset='UTF-8'>"
                f"<title>DolarTracker - {safe_title}</title></head>"
                "<body style='background:#040A10;color:#fff;font-family:system-ui,sans-serif;"
                "display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;'>"
                "<main style='background:#0A243A;padding:32px;border-radius:16px;max-width:520px;text-align:center;'>"
                f"<h1>{safe_title}</h1><p>{safe_message}</p></main></body></html>"
            )

    @app.get("/", response_class=HTMLResponse, tags=["API - Error Handling"], include_in_schema=False)
    async def root_error():
        """Root de respaldo: informa de forma segura que la app falló al inicializar."""
        html_content = _render_fallback_error_html(_fallback_is_debug())
        return HTMLResponse(content=html_content, status_code=503)

    @app.get("/__import_error", tags=["API - Error Handling"], include_in_schema=False)
    async def import_error():
        """Expone el traceback del fallo de importación solo cuando debug está activo."""
        if not _fallback_is_debug():
            return JSONResponse(
                status_code=404,
                content={"status": "Error", "message": "Not Found"},
            )
        return JSONResponse(
            status_code=200,
            content={"traceback": tb.splitlines(), "message": error_message},
        )