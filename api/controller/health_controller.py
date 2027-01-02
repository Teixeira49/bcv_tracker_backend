import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from api.core.alerts import dispatch_alert
from api.core.auth.rate_limit import enforce_write_rate_limit
from api.core.auth.write_auth import verify_write_access
from api.core.logging.logger import get_logger
from api.core.response.response_wrapper import error_response
from api.schemas.schemas import ErrorResponse
from api.db import session as db_session
from api.services import provider_health_service
from api.utils.constants.constants import Constants as c
from api.utils.html.health_html import health_html

router = APIRouter(tags=["Health"])
logger = get_logger("controller.health")


class HealthCheckResponse(BaseModel):
    status: str
    version: str
    app_name: str


class ProvidersHealthResponse(BaseModel):
    overall_status: str
    stale: bool
    stale_after_hours: int
    checked_at: str
    last_updated_at: Optional[str] = None
    notified: bool = False
    providers: List[Dict[str, Any]]


@router.get(
    "/health",
    response_model=HealthCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Verificar estado de la API",
    description="Endpoint de monitoreo (health-check) para confirmar que el servidor esté activo y respondiendo. Ideal para validaciones de Load Balancers o contenedores Docker.",
    responses={
        200: {
            "description": "La API está funcionando correctamente.",
            "content": {
                "application/json": {
                    "example": {
                        "status": "ok",
                        "version": "2.1.0",
                        "app_name": "DolarTracker"
                    }
                }
            }
        }
    }
)
async def health_check():
    """Devuelve el estado del servicio con su versión y nombre (health-check)."""
    return HealthCheckResponse(
        status="ok",
        version=c.VERSION,
        app_name=c.APP_NAME
    )


@router.get(
    "/health/ready",
    response_model=HealthCheckResponse,
    status_code=status.HTTP_200_OK,
    summary="Verificar disponibilidad de la API y base de datos (readiness)",
    description=(
        "Readiness probe protegido que valida conectividad real con la base de datos "
        "ejecutando SELECT 1 sin bloquear el event loop. Requiere firma válida de "
        "Upstash QStash (`Upstash-Signature`) o `Authorization: Bearer <UPDATE_API_KEY>`."
    ),
    dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)],
    responses={
        200: {
            "model": HealthCheckResponse,
            "description": "La API y la base de datos están listas para recibir tráfico.",
        },
        401: {
            "model": ErrorResponse,
            "description": "No autorizado: se requiere firma QStash o Bearer token válido.",
        },
        429: {
            "model": ErrorResponse,
            "description": "Demasiadas peticiones. Intenta nuevamente más tarde.",
        },
        503: {
            "model": ErrorResponse,
            "description": "La base de datos no está accesible.",
        },
    },
)
async def readiness_check():
    """Verifica conectividad real con la base de datos sin bloquear el event loop."""
    try:
        is_ready = await asyncio.to_thread(db_session.check_db_ready)
    except Exception:
        logger.exception("Fallo en readiness check al consultar la base de datos")
        return error_response(
            message="Servicio no disponible: la base de datos no responde.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if not is_ready:
        logger.warning("Readiness check reportó base de datos no disponible")
        return error_response(
            message="Servicio no disponible: la base de datos no responde.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    return HealthCheckResponse(
        status="ok",
        version=c.VERSION,
        app_name=c.APP_NAME,
    )


@router.get(
    "/health/providers",
    response_model=ProvidersHealthResponse,
    status_code=status.HTTP_200_OK,
    summary="Consultar estado persistente de salud de los proveedores",
    description=(
        "Endpoint protegido que lee las 9 filas de `provider_health` (sin disparar "
        "peticiones externas) y devuelve `overall_status`, `stale` y el detalle por "
        "proveedor. Con `notify_if_unhealthy=true` dispara una alerta consolidada si "
        "hay incidencias o datos desactualizados (ideal para un chequeo diario en QStash)."
    ),
    dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)],
    responses={
        200: {
            "model": ProvidersHealthResponse,
            "description": "Snapshot de salud por proveedor.",
        },
        401: {
            "model": ErrorResponse,
            "description": "No autorizado: se requiere firma QStash o Bearer token válido.",
        },
        429: {
            "model": ErrorResponse,
            "description": "Demasiadas peticiones. Intenta nuevamente más tarde.",
        },
    },
)
async def providers_health_check(
    notify_if_unhealthy: bool = Query(
        default=False,
        description="Si es true, despacha alerta cuando overall_status != 'ok' o stale == true.",
    ),
    stale_after_hours: int = Query(
        default=provider_health_service.DEFAULT_STALE_AFTER_HOURS,
        ge=1,
        le=168,
        description="Horas máximas sin actualizaciones antes de marcar stale=true.",
    ),
):
    """Lee el estado persistente de los 9 proveedores y alerta opcionalmente si hay problemas."""
    snapshot = await asyncio.to_thread(
        provider_health_service.get_providers_health_snapshot,
        stale_after_hours=stale_after_hours,
    )
    notified = False
    if notify_if_unhealthy and (snapshot["overall_status"] != "ok" or snapshot["stale"]):
        try:
            await dispatch_alert(
                provider_health_service.build_daily_health_alert_event(snapshot)
            )
            notified = True
        except Exception:
            logger.warning(
                "No se pudo despachar la alerta del chequeo diario de proveedores",
                exc_info=True,
                extra={"skip_alert": True},
            )

    return ProvidersHealthResponse(
        overall_status=snapshot["overall_status"],
        stale=snapshot["stale"],
        stale_after_hours=snapshot["stale_after_hours"],
        checked_at=snapshot["checked_at"],
        last_updated_at=snapshot["last_updated_at"],
        notified=notified,
        providers=snapshot["providers"],
    )


@router.get("/health/ui", include_in_schema=False)
async def health_check_ui():
    """Sirve la vista HTML del health-check para inspección humana."""
    html_content = health_html(c.APP_NAME, c.VERSION)
    return HTMLResponse(content=html_content, status_code=200)

