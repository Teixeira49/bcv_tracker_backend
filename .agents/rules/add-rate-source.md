---
description: Checklist obligatorio único para agregar o integrar una nueva fuente/mercado de tasas en DolarTracker (Swagger tag, MarketSelection, persistencia, caché TTL, auth, logging, response_model y tests).
---

# Agregar una Nueva Fuente de Tasas

Al incorporar cualquier nueva fuente/mercado de tasas, completa **todos** los pasos de esta lista en el mismo PR para mantener la coherencia de Swagger, contrato, seguridad y cobertura:

1. **Constantes y variables de entorno** (`constants-centralization.md`, `environment-variables.md`):
   - Declarar nombre de plataforma, URL de logo, TTL de caché y tags de scraping en `api/utils/constants/`.
   - Si usa nueva URL de proveedor, sincronizar `Config`, `.env.example` y `README.md` (solo placeholders).
2. **Tag propia en Swagger / OpenAPI** (issue #69):
   - Agregar la entrada `"Venezuela | <Fuente>"` con descripción en `api/utils/constants/tags_metadata.py`.
   - Asignar `tags=["Venezuela | <Fuente>"]` en cada endpoint nuevo (no volver a usar la tag genérica `"Venezuela"`).
3. **Máquina de estados y persistencia**:
   - Registrar la fuente en `MarketName`, `ALLOWED_MODES` y `PLATFORM_BY_MARKET` (`api/models/market_request.py`).
   - Implementar `get_raw_<fuente>_currencies()` y `getCurrenciesBy<Fuente>()` en `DollarService`, con type hints exactos (`mypy` en verde) y `source_guard(...)`.
   - Registrar el fetcher en `DollarService._raw_fetcher_for()` para que funcione en `update-currencies` y `saved-currencies`.
   - Usar `variant` adecuado (`buy`/`sell`/`average`/`oficial`/`paralelo`/`na`) para evitar colisiones en `(code, platform, variant)`.
4. **Respuesta estándar y caché TTL** (`standard-response.md`):
   - Declarar `response_model=BaseResponse[T]` y retornar `api_response(...)` (dict plano, sin `JSONResponse`).
   - Envolver las lecturas en vivo con `live_rate_cache.get_or_fetch("<market>:...", ttl, ...)` usando un TTL centralizado en `Constants`.
5. **Protección de escritura** (`write-endpoint-protection.md`):
   - Todo endpoint mutante (`PUT`, `PATCH`, `DELETE`, o `POST` persistente) debe declarar `dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)]` y documentar respuestas `401` y `429`.
6. **Logging estructurado** (`logging-convention.md`):
   - Usar `get_logger(...)`; nunca `print()`.
7. **Cobertura de tests** (`test-coverage.md`):
   - Tests unitarios del parseo/fetch (con datos válidos, vacío/error tipado y variantes), integración con `update-currencies`/`saved-currencies`, y mantener verde `tests/test_swagger_market_tags.py`, `tests/test_response_model_contract.py` y `tests/test_write_protection_guardrail.py`.
