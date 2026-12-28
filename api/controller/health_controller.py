import asyncio

from fastapi import APIRouter, Depends, status
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from api.core.auth.rate_limit import enforce_write_rate_limit
from api.core.auth.write_auth import verify_write_access
from api.core.logging.logger import get_logger
from api.core.response.response_wrapper import error_response
from api.models.schemas import ErrorResponse
from api.services import bd_service
from api.utils.constants.constants import Constants as c
from api.utils.html.health_html import health_html

router = APIRouter(tags=["Health"])
logger = get_logger("controller.health")


class HealthCheckResponse(BaseModel):
    status: str
    version: str
    app_name: str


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
        is_ready = await asyncio.to_thread(bd_service.check_db_ready)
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


@router.get("/health/ui", include_in_schema=False)
async def health_check_ui():
    """Sirve la vista HTML del health-check para inspección humana."""
    html_content = health_html(c.APP_NAME, c.VERSION)
    return HTMLResponse(content=html_content, status_code=200)

