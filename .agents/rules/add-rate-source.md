---
description: Checklist obligatorio único para agregar o integrar una nueva fuente/mercado de tasas en DolarTracker (Provider Pattern, catálogo normalizado, Swagger tag, MarketSelection, PUT parametrizado por mercado, caché TTL, auth, logging, response_model y tests).
---

# Agregar una Nueva Fuente de Tasas

Al incorporar cualquier nueva fuente/mercado de tasas, completa **todos** los pasos de esta lista en el mismo PR para mantener la coherencia de Swagger, arquitectura, contrato, seguridad y cobertura:

1. **Constantes y variables de entorno** (`constants-centralization.md`, `environment-variables.md`):
   - Declarar nombre (`<FUENTE>_NAME`), slug (`<FUENTE>_SLUG`), URL pública (`<FUENTE>_PUBLIC_URL`), URL de logo (`<FUENTE>_LOGO_URL`), TTL de caché y tags de scraping en `api/utils/constants/`.
   - Si usa nueva URL de proveedor, agregar el campo tipado en `Settings(BaseSettings)` (`api/core/config/config.py`), resolverla directamente en el proveedor (`api/providers/<fuente>.py`) vía `get_settings()` y sincronizar `.env.example` y `README.md` (solo placeholders, nunca URLs reales). Nunca uses `os.getenv()` fuera de `api/core/config/`.
2. **Proveedor desacoplado (`api/providers/<fuente>.py`)**:
   - Implementar una subclase de `BaseRateProvider` (`api/providers/base.py`) con `ProviderMetadata(market=MarketName.<FUENTE>, platform_name=..., logo_url=..., country_code=..., default_market_type=..., has_source_date=...)`.
   - Envolver llamadas externas con `with self.source_guard():` (usa `self.client` resuelto vía `client_getter` para mantener compatibilidad con cliente compartido y mocks) y parsear HTML pesado con `lxml` + `asyncio.to_thread`.
   - Registrar el proveedor en `build_default_registry(...)` (`api/providers/__init__.py`) y agregar los métodos de compatibilidad / caché en `DollarService` (`api/services/dollar_services.py`), manteniendo `mypy --explicit-package-bases` en verde.
3. **Modelo normalizado, `variant` y `market_type`** (`schema-naming-convention.md`, `database-schema-sync.md`):
   - Registrar la plataforma en `SEED_PLATFORMS` (y cualquier moneda o país nuevo en `SEED_CURRENCY_TYPES` / `SEED_COUNTRIES`) en `api/db/seed.py` + migración Alembic correspondiente, actualizando `docs/schema/SCHEMA.md`.
   - Usar nombres limpios en `CANONICAL_CURRENCY_NAMES` (sin sufijos `-Buy`/`-Sell`) y la clave de dominio `(country_code, currency_id, platform_id, variant, market_type)` con:
     - `variant` ∈ `{'na', 'buy', 'sell', 'average'}`
     - `market_type` ∈ `{'na', 'official', 'parallel'}` (serializado como `null` en JSON cuando es `'na'`)
     - `source_date` directamente en `Currency` cuando la fuente reporte fecha de vigencia (BCV / Exchange Monitor).
   - La persistencia vía `save_currencies_to_db` actualiza `currencies` y registra automáticamente en `currency_history` (consulta en `GET /api/v1/venezuela/history`).
4. **Máquina de estados y endpoint parametrizado de actualización**:
   - Registrar la fuente en `MarketName`, `ALLOWED_MODES` y `PLATFORM_BY_MARKET` (`api/schemas/market_request.py`), y su fetcher en `DollarService._raw_fetcher_for()`.
   - Con `MarketName` + `ALLOWED_MODES` registrados, la fuente queda cubierta automáticamente por:
     - `PUT /api/v1/venezuela/update-currencies/{market}` (persistencia aislada de ese mercado, con `enforce_write_rate_limit` + `verify_write_access` e invalidación de caché). Verifica si `_DEFAULT_LIVE_MODE_BY_MARKET` en `api/controller/venezuela/sync.py` requiere entrada explícita o usa la resolución por `ALLOWED_MODES` (y agrega los endpoints `GET` nuevos en `api/controller/venezuela/live.py`).
     - `PUT /api/v1/venezuela/update-currencies` y `POST /api/v1/venezuela/saved-currencies`.
5. **Tag propia en Swagger / OpenAPI** (`documentation-convention.md`, issue #69):
   - Agregar la entrada `"Venezuela | <Fuente>"` (o el país correspondiente) con descripción en `api/utils/constants/tags_metadata.py`.
   - Asignar `tags=["Venezuela | <Fuente>"]` en cada endpoint de lectura nuevo (nunca la tag genérica `"Venezuela"`) y sincronizar las listas ilustrativas de fuentes (`APP_DESCRIPTION`, `ExternalSourceError`, `tags_metadata.py`).
6. **Respuesta estándar y caché TTL en `DollarService`** (`standard-response.md`):
   - Declarar `response_model=BaseResponse[T]`, inyectar `service: DollarService = Depends(get_dollar_service)` y retornar `api_response(...)` (dict plano, sin `JSONResponse`).
   - Envolver las lecturas en vivo en métodos `get_cached_<fuente>_*()` dentro de `DollarService` usando `self.cache.get_or_fetch("<market>:...", ttl, ...)` (`RateCacheStore` / `TTLCache` con *singleflight*), nunca desde el controller directamente.
7. **Protección de escritura** (`write-endpoint-protection.md`):
   - Todo endpoint mutante (`PUT`, `PATCH`, `DELETE`, o `POST` persistente / interno) debe declarar `dependencies=[Depends(enforce_write_rate_limit), Depends(verify_write_access)]` y documentar respuestas `401` y `429` en OpenAPI.
8. **Logging estructurado** (`logging-convention.md`):
   - Usar `get_logger(...)`; nunca `print()`.
9. **Cobertura de tests** (`test-coverage.md`):
   - Tests unitarios del proveedor (datos válidos, error tipado / vacío, `variant` y `market_type`), cobertura en `update-currencies/{market}`, `update-currencies` y `saved-currencies`, y mantener en verde `tests/test_swagger_market_tags.py`, `tests/test_response_model_contract.py`, `tests/test_write_protection_guardrail.py`, `tests/test_no_raw_getenv_in_api.py` y `tests/test_no_print_in_api.py`.
