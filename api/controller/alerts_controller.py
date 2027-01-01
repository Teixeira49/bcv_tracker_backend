"""Controller interno protegido para despacho asíncrono de alertas vía QStash."""

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from api.core.alerts import (
    AlertEvent,
    alert_dispatcher,
    internal_alert_dispatch_var,
)
from api.core.alerts.models import AlertSeverity
from api.core.auth.rate_limit import enforce_write_rate_limit
from api.core.auth.write_auth import verify_write_access
from api.core.response.response_wrapper import api_response
from api.schemas.schemas import BaseResponse, ErrorResponse


class AlertDispatchRequest(BaseModel):
    """Payload de evento de alerta recibido desde Upstash QStash."""

    source: str = Field(..., min_length=1, description="Fuente u origen de la alerta")
    error_type: str = Field(..., min_length=1, description="Clase o código del error")
    message: str = Field(..., description="Descripción del evento de alerta")
    severity: AlertSeverity = Field(
        "error", description="Severidad de la alerta (warning, error, critical)"
    )
    endpoint: Optional[str] = Field(None, description="Endpoint HTTP donde ocurrió el evento")
    details: Optional[Dict[str, Any]] = Field(
        None, description="Contexto adicional estructurado"
    )
    timestamp: Optional[str] = Field(
        None, description="Marca de tiempo ISO-8601 del evento"
    )
    request_id: Optional[str] = Field(
        None, description="Identificador de correlación X-Request-ID"
    )


class AlertDispatchResponseData(BaseModel):
    """Resultado de entrega por tópico de canal de alertas."""

    results: Dict[str, bool] = Field(
        ..., description="Mapa tópico -> resultado booleano de envío"
    )


router = APIRouter(
    prefix="/internal/alerts",
    tags=["Internal | Alerts"],
    dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)],
)

_AUTH_RESPONSE: Dict[int | str, Dict[str, Any]] = {
    401: {
        "model": ErrorResponse,
        "description": "No autorizado (firma QStash o Bearer token inválido o ausente)",
    },
    429: {
        "model": ErrorResponse,
        "description": "Demasiadas peticiones de escritura",
    },
}


@router.post(
    "/dispatch",
    summary="Despacha una alerta hacia los canales habilitados",
    description=(
        "Endpoint interno invocado por Upstash QStash para entregar un `AlertEvent` "
        "en paralelo a los canales configurados (`alerts.email`, `alerts.telegram`, etc.) "
        "sin re-evaluar cooldown ni re-publicar a QStash. Requiere `Upstash-Signature` "
        "o `Authorization: Bearer <UPDATE_API_KEY>`."
    ),
    response_model=BaseResponse[AlertDispatchResponseData],
    status_code=status.HTTP_200_OK,
    responses={**_AUTH_RESPONSE},
)
async def dispatch_internal_alert(body: AlertDispatchRequest):
    """Entrega una alerta recibida vía QStash directamente a los canales en paralelo."""
    event = AlertEvent(
        source=body.source,
        error_type=body.error_type,
        message=body.message,
        severity=body.severity,
        endpoint=body.endpoint,
        details=body.details,
        timestamp=body.timestamp,
        request_id=body.request_id,
    )
    token = internal_alert_dispatch_var.set(True)
    try:
        results = await alert_dispatcher.deliver_now(event)
    finally:
        internal_alert_dispatch_var.reset(token)
    return api_response({"results": results})
