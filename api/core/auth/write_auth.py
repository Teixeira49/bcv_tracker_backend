"""Dependencia FastAPI de autenticación para endpoints de escritura.

Autoriza peticiones mediante:
1. Firma criptográfica de Upstash QStash (header ``Upstash-Signature``)
   verificada con ``qstash.Receiver`` sobre el cuerpo crudo de la petición.
2. Token Bearer manual (header ``Authorization: Bearer <UPDATE_API_KEY>``)
   comparado en tiempo constante con ``hmac.compare_digest``.

Comportamiento *fail-closed*: si no se presentan credenciales válidas (o si las
variables de entorno requeridas para verificarlas no están configuradas), la
petición se rechaza con ``401 Unauthorized``.
"""

import hmac
from typing import Optional

from fastapi import HTTPException, Request, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from qstash import Receiver

from api.core.config.config import get_settings
from api.core.logging.logger import get_logger

logger = get_logger("auth")

# Esquemas de seguridad declarados en OpenAPI con auto_error=False para
# conservar la semántica fail-closed personalizada (401 con ErrorResponse) y
# permitir autenticación alternativa (QStashSignature O BearerAuth).
_qstash_signature_scheme = APIKeyHeader(
    name="Upstash-Signature",
    scheme_name="QStashSignature",
    description="Firma criptográfica de Upstash QStash.",
    auto_error=False,
)
_bearer_scheme = HTTPBearer(
    scheme_name="BearerAuth",
    description="Token Bearer manual (`UPDATE_API_KEY`).",
    auto_error=False,
)


async def verify_write_access(
    request: Request,
    qstash_signature: Optional[str] = Security(_qstash_signature_scheme),
    bearer_credentials: Optional[HTTPAuthorizationCredentials] = Security(_bearer_scheme),
) -> None:
    """Verifica que la petición provenga de QStash o de un cliente con API key."""
    settings = get_settings()
    signature = (
        qstash_signature
        if isinstance(qstash_signature, str)
        else request.headers.get("Upstash-Signature")
    )
    if signature:
        current_key = (settings.QSTASH_CURRENT_SIGNING_KEY or "").strip()
        next_key = (settings.QSTASH_NEXT_SIGNING_KEY or "").strip()
        if not current_key or not next_key:
            logger.warning(
                "Rechazada petición con Upstash-Signature: signing keys no configuradas."
            )
            raise HTTPException(
                status_code=401,
                detail="Firma de QStash no verificable: signing keys no configuradas.",
            )

        raw_body = (await request.body()).decode("utf-8")
        receiver = Receiver(
            current_signing_key=current_key,
            next_signing_key=next_key,
        )
        try:
            receiver.verify(signature=signature, body=raw_body)
        except Exception as exc:
            logger.warning("Firma de QStash inválida: %s", exc)
            raise HTTPException(
                status_code=401,
                detail="Firma de QStash inválida.",
            ) from exc
        return None

    auth_header: Optional[str]
    if isinstance(bearer_credentials, HTTPAuthorizationCredentials):
        auth_header = f"{bearer_credentials.scheme} {bearer_credentials.credentials}"
    else:
        auth_header = request.headers.get("Authorization")

    if auth_header:
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() == "bearer":
            api_key = (settings.UPDATE_API_KEY or "").strip()
            clean_token = token.strip()
            if api_key and clean_token and hmac.compare_digest(clean_token, api_key):
                return None
            logger.warning(
                "Rechazada petición con Bearer token inválido o UPDATE_API_KEY no configurada."
            )
            raise HTTPException(
                status_code=401,
                detail="API key inválida.",
            )

    logger.warning(
        "Rechazada petición sin credenciales válidas en %s %s",
        request.method,
        request.url.path,
    )
    raise HTTPException(
        status_code=401,
        detail=(
            "No autorizado: se requiere firma válida de QStash "
            "(Upstash-Signature) o Authorization Bearer token."
        ),
    )
