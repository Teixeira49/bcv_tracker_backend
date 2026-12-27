---
description: Exige proteger todo endpoint de escritura y administrativo con autenticación (`verify_write_access`), rate-limit (`enforce_write_rate_limit`) y documentación OpenAPI de `401`/`429`. Aplica cada vez que se cree o modifique un endpoint mutante o de administración.
---

# Protección Obligatoria de Endpoints de Escritura

Todo endpoint de escritura (`PUT`, `PATCH`, `DELETE`, o `POST` que dispare scraping persistente o mutaciones en base de datos) y todo endpoint bajo `/api/v1/admin/` **DEBE** estar protegido por las dependencias compartidas de seguridad. Ningún endpoint de escritura puede nacer desprotegido.

## Dependencias obligatorias

```python
from fastapi import Depends
from api.core.auth.rate_limit import enforce_write_rate_limit
from api.core.auth.write_auth import verify_write_access
```

Aplícalas en el decorador de la ruta o en el `APIRouter`:

```python
dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)]
```

1. **`enforce_write_rate_limit`**: aplica el rate-limit de ventana deslizante (`429 Too Many Requests` con header `Retry-After`) usando las constantes centralizadas en `api/utils/constants/constants.py` (`WRITE_RATE_LIMIT_MAX_REQUESTS`, `WRITE_RATE_LIMIT_WINDOW_SECONDS`).
2. **`verify_write_access`**: exige firma criptográfica válida de Upstash QStash (`Upstash-Signature`, esquema OpenAPI `QStashSignature`) o `Authorization: Bearer <UPDATE_API_KEY>` (esquema OpenAPI `BearerAuth`) en modo *fail-closed* (`401 Unauthorized`).

## Contrato OpenAPI obligatorio

En `responses={...}` del decorador del endpoint (o router), documenta explícitamente:

- `401`: `{"model": ErrorResponse, "description": "No autorizado (firma QStash o Bearer token inválido o ausente)"}`
- `429`: `{"model": ErrorResponse, "description": "Demasiadas peticiones de escritura"}`

No dupliques lógica de validación de headers ni de conteo de peticiones dentro de los controllers.

## Guardrail automatizado

`tests/test_write_protection_guardrail.py` recorre todas las rutas de `main.app.routes` y el esquema `main.app.openapi()`:

- Falla si cualquier ruta `PUT`, `PATCH`, `DELETE` o bajo `/api/v1/admin/` carece de `verify_write_access` o `enforce_write_rate_limit`.
- Falla si faltan `BearerAuth` o `QStashSignature` en `components.securitySchemes`.
- Falla si alguna ruta protegida no documenta `security`, `401` o `429`.

Al agregar o modificar un endpoint de escritura, ejecuta `pytest` y mantén verde ese guardrail.
