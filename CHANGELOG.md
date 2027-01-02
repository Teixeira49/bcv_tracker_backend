# Changelog

Todos los cambios notables de este proyecto se documentan en este archivo.

El formato está basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/),
y el proyecto sigue [Semantic Versioning](https://semver.org/lang/es/).

## [4.2.3] - 2027-01-01

_The Python 3.12 CI & Docker Modernization Patch. Detalle completo en [`docs/release/RELEASE_v4.2.3.md`](docs/release/RELEASE_v4.2.3.md)._

### Changed
- **Alineación de Python en CI y Dockerfile**: actualizado `.github/workflows/tests.yml` de Python `3.10` a `3.12` (preservando el nombre exacto del check obligatorio `pytest` del Ruleset `Protect main (Production)`) y actualizada la sección `Requisitos Previos` en `README.md` (#200, PR #203 / #206).
- **Modernización de `Dockerfile` y `.dockerignore`**: añadido `tzdata` con `DEBIAN_FRONTEND=noninteractive` para resolver `ZoneInfo("America/Caracas")` sin caer a UTC, usuario no-root `appuser` (UID 1000) antes de `COPY --chown=appuser:appuser . .`, `HEALTHCHECK` con stdlib de Python (`urllib.request`) tolerante a `PORT=""` (`os.environ.get("PORT") or "8000"`), `CMD` con `exec uvicorn ... --port "${PORT:-8000}" --proxy-headers` (1 worker) y `.dockerignore` recortado con patrones recursivos (`**/__pycache__/`, `**/*.pyc`, `**/*.pyo`, `**/*.pyd`, `**/.DS_Store`) (#201, PR #204 / #206).
- **Migraciones automáticas y healthcheck en `docker-compose.yml`**: añadido servicio one-shot `migrate` (`alembic upgrade head`) antes de `app`, `ENV: ${ENV:-development}` por defecto, `${PORT:-8000}:${PORT:-8000}`, `healthcheck` en `app` con stdlib de Python, `image: dolartracker:local` compartido y actualizada la sección `Despliegue con Docker` en `README.md` (#202, PR #205 / #206).
- `Constants.VERSION` actualizado a `4.2.3`.

## [4.2.2] - 2027-01-01

_The Layered Architecture Follow-up & Visual Stack Patch. Detalle completo en [`docs/release/RELEASE_v4.2.2.md`](docs/release/RELEASE_v4.2.2.md)._

### Added
- **Diagrama vectorial del stack tecnológico**: creado `docs/assets/tech-stack.svg` (SVG autocontenido con paleta oscura de DolarTracker y las 22 tecnologías y servicios implementados en 6 bloques conectados) e integrado en `README.md` bajo `### Diagrama del Stack Tecnológico` (#196, PR #197 / #198).
- **Tests de inyección de dependencias en `DollarService`**: añadido `tests/test_currency_repository_di.py` validando que `save_currencies_to_db_async`, `getSavedCurrencies` y `calculate_live_changes` operan exclusivamente sobre el `CurrencyRepository` inyectado sin tocar `SessionLocal` (#191, PR #193 / #195).

### Changed
- **Delegación completa al repositorio inyectado**: `DollarService.save_currencies_to_db_async` delega ahora en `self.currency_repository.save_currencies` en lugar de la función global `save_currencies_to_db`, eliminando el import huérfano en `api/services/dollar_services.py` (conservando la función pública de módulo en `api/db/repositories/currency_repository.py` por compatibilidad) (#191, PR #193 / #195).
- **Sincronización de rutas de Layered Architecture en `.agents/` y `docs/architecture/api-versioning.md`**: actualizados `.agents/rules/add-rate-source.md`, `.agents/rules/database-schema-sync.md`, `.agents/roles/database_specialist.md`, `.agents/roles/backend_architect.md` y `docs/architecture/api-versioning.md` eliminando referencias obsoletas (`dollar_endpoints`, `DollarEndpoints`, `bd_service`, `venezuela_controller`, `history_controller`) (#192, PR #194 / #195).
- `Constants.VERSION` actualizado a `4.2.2`.

## [4.2.1] - 2027-01-01

_The Layered Architecture Patch. Detalle completo en [`docs/release/RELEASE_v4.2.1.md`](docs/release/RELEASE_v4.2.1.md)._

### Changed
- **Proveedores autocontenidos**: eliminado `api/services/dollar_endpoints.py`; los 9 proveedores en `api/providers/` resuelven sus propias URLs dinámicamente desde `get_settings()` (#177, PR #189).
- **Separación ORM vs. Pydantic**: movidos `schemas.py`, `setting_schemas.py` y `market_request.py` a `api/schemas/` (con `api/schemas/__init__.py`) y migrados todos los imports en `api/` y `tests/`; `api/models/` conserva únicamente modelos SQLAlchemy (#178, PR #189).
- **Capa dedicada `api/db/`**: creados `api/db/session.py`, `api/db/seed.py`, `api/db/repositories/currency_repository.py` y `api/db/repositories/provider_health_repository.py`; `DollarService` recibe `currency_repository` concreto opcional por constructor y eliminado `api/services/bd_service.py` (#179, PR #189).
- **Composition Root limpio**: `api/core/dependencies.py` asume la propiedad exclusiva de `dollar_service`, `telegram_client` y `command_handler`, eliminando todos los imports invertidos `core -> controller`, `core(no dependencies) -> services` y `controller -> controller` (#180, PR #189).
- **Sub-routers por país (`api/controller/venezuela/`)**: dividido `venezuela_controller.py` e integrado `history_controller.py` en `api/controller/venezuela/` (`__init__.py`, `responses.py`, `live.py`, `sync.py`, `history.py`) preservando intactos los contratos HTTP y OpenAPI (#181, PR #189).
- **Documentación arquitectónica**: añadida la decisión [`docs/architecture/layered-architecture.md`](docs/architecture/layered-architecture.md) y actualizados `README.md` y `CONTRIBUTING.md` tras auditoría automatizada contra el código real (#182, PR #189).
- `Constants.VERSION` actualizado a `4.2.1`.

## [4.2.0] - 2027-01-01

_The Observability, Proxy & Protection Update. Detalle completo en [`docs/release/RELEASE_v4.2.0.md`](docs/release/RELEASE_v4.2.0.md)._

### Added
- **Proxy HTTP opcional para scrapers HTML**: soporte opt-in agnóstico de proveedor (`SCRAPING_PROXY_ENABLED`, `SCRAPING_PROXY_URL`, `SCRAPING_PROXY_MODE=fallback|always`) con kill-switch desactivado por defecto y alcance exclusivo a BCV y Exchange Monitor, validado en producción contra Webshare.io Free Tier (#53, PR #168).
- **Salud persistente por proveedor y alertas consolidadas**: clasificador de errores (`blocked` 403, `rate_limited` 429, `geoblocked` 451, `provider_down` 5xx/red, `timeout`, `parse_error`, `empty_data`, `unknown`), tabla fija `provider_health` (9 filas, migración Alembic `0007_add_provider_health_table`), alertas consolidadas de fallos parciales con umbral diferenciado (1 duros / 2 transitorios), cooldown persistente en BD y aviso `✅ Recuperado` en `DollarService.update_from_selection()` (#170, PR #172).
- **Endpoint protegido `GET /health/providers`**: consulta instantánea de las 9 filas de `provider_health` con `overall_status`, `stale` y `?notify_if_unhealthy=true` para programar chequeo diario en Upstash QStash (`23 13 * * *` UTC / 9:23 AM VET), protegido con `enforce_write_rate_limit` y `verify_write_access` (#170, PR #172).
- **Botón y comando `/salud` exclusivos de administrador en Telegram**: helper `api/core/telegram/admin.py` que resuelve admins desde `app_settings` (`telegram.admins` → fallback `alerts.telegram.config.chat_id`) con `TTLCache` de 15 min y modo *fail-closed*, propagación de `chat_id` en `telegram_controller.py`, botón `🩺 Salud proveedores` (`admin:health`) y ocultamiento total para usuarios no-admin (#171, PR #172).
- **Regla permanente de protección de `main`**: creado `.agents/rules/main-branch-protection.md` documentando el Ruleset `Protect main (Production)` y el flujo obligatorio vía PR + check `pytest` (#169, PR #172).

### Changed
- `Constants.VERSION` actualizado a `4.2.0`.
- Reforzado `.agents/skills/release-manager/SKILL.md` para prohibir explícitamente `git push origin main` directo y `git push --force origin main`, exigiendo siempre PR hacia `main` con CI en verde y aprobación del usuario (#169, PR #172).

### Fixed
- **Hardening de Exchange Monitor**: actualizados headers de navegador (`EM_USER_AGENT` → Chrome/136, `EM_PAGE_ACCEPT`, `EM_ACCEPT_LANGUAGE`) en `api/utils/constants/constants.py` y `api/providers/exchange_monitor.py`, ampliando el fallback de proxy también ante `SourceParsingError` y `SourceEmptyError` con 4 nuevos tests en `tests/test_scraping_proxy.py` (PR #172).
- **Contraste de `Authorize` en Swagger UI (`/docs`)**: estilizado `.swagger-ui .scheme-container` (`#0A243A`, bordes `#02466D`, `box-shadow: none`) y `.btn.authorize` legible sin ocultar el componente ni alterar otros elementos blancos o ReDoc (#166, PR #172).
- **Renderizado de ReDoc (`/redoc`)**: pinneado `https://cdn.redoc.ly/redoc/v2.2.0/bundles/redoc.standalone.js` (eliminado `/latest/`), reemplazada la clave inválida `colors.tonal` por `colors.tonalOffset: 0.2` + `colors.border`, e inicialización segura con `DOMContentLoaded` y fallback hacia `/docs` (#167, PR #172).

### Security
- **Protección de la rama `main`**: activado Ruleset **`Protect main (Production)`** en GitHub requiriendo Pull Request, status check obligatorio `pytest`, bloqueo de force pushes y borrado, sin bypass list (#169).

## [4.1.0] - 2026-12-28

_The Vercel Blob Assets & Live Icons Update. Detalle completo en [`docs/release/RELEASE_v4.1.0.md`](docs/release/RELEASE_v4.1.0.md)._

### Added
- **Assets públicos en Vercel Blob (`dolartracker-assets`)**: migrados los 9 logos de plataformas (`platforms/*.png`), 9 iconos circulares de monedas (`currencies/*.png`) y la bandera de Venezuela (`countries/ve.svg`) a URLs públicas estables sin dependencia de SDK en runtime, con migración reversible Alembic `0006_update_blob_asset_urls`, documentación en `docs/architecture/assets-blob.md` y tests en `tests/test_blob_asset_urls.py` (#75, PR #160).
- **Campos `currency_icon` y `country_flag` en `/api/v1`**: añadidos de forma retrocompatible junto a `platform_img` en `CurrencySchema`, `CurrencyHistorySchema`, `Currency.to_dict()` y `CurrencyHistory.to_dict()` sin queries adicionales (#75, PR #160).
- **Iconos en vivo para Exchange Monitor**: mapeo en memoria (`Constants.EXCHANGE_MONITOR_LIVE_ICON_URLS` + `_transient_currency_icon`) para las 12 entradas adicionales en vivo (`bcv`, `binance`, `yadio`, `md` → `platforms/monitor-dolar.png` y los 8 bancos venezolanos → `banks/bank-*.png`) en `GET /api/v1/venezuela/exchange-monitor` y `GET /api/v1/venezuela/all-currencies`, sin alterar la persistencia en PostgreSQL (#161, PR #164).

### Changed
- `Constants.VERSION` actualizado a `4.1.0` y eliminadas las URLs heredadas de terceros en `api/utils/constants/constants.py` (#75, PR #160).

### Fixed
- **Prioridad y cache-busting del favicon**: `/favicon.ico?v=2` pasa primero como fallback y `/favicon.png?v=2` (`192×192`) después en `api/utils/html/head_links.py` y `api/openapi/swagger_theme.py`, asegurando que Chromium/Safari muestren el icono de alta resolución en `/`, `/docs`, `/redoc` y `/health/ui` (PR #164).

## [4.0.1] - 2026-12-28

_The Post-Release Fixes & Hardening Patch. Detalle completo en [`docs/release/RELEASE_v4.0.1.md`](docs/release/RELEASE_v4.0.1.md)._

### Fixed
- **Migración Alembic `0004` en PostgreSQL**: ampliado `alembic_version.version_num` a `VARCHAR(128)` en PostgreSQL antes de aplicar `0004_normalize_schema_and_market_type` (37 caracteres), evitando el error `StringDataRightTruncation` sobre el límite por defecto `VARCHAR(32)`.
- **Serialización de `id` en monedas guardadas**: incluido `"id": self.id` en `Currency.to_dict()` (`api/models/bd_currency.py`) para que los endpoints de lectura desde BD (`POST /api/v1/venezuela/saved-currencies`, etc.) retornen la clave primaria real sin queries adicionales; los endpoints en vivo mantienen `id: null` (#156, PR #158).

### Security
- **Protección de `GET /health/ready`**: protegido el readiness probe con `enforce_write_rate_limit` y `verify_write_access` (`Upstash-Signature` o `Authorization: Bearer <UPDATE_API_KEY>`) con respuestas `401`/`429` documentadas en OpenAPI y cubiertas en el guardrail de seguridad, previniendo abuso de CU-hours en Neon y exposición pública del estado de la BD; `GET /health` permanece público sin consultar BD (#157, PR #158).

## [4.0.0] - 2026-12-28

_The Architecture, Normalization & History Update. Detalle completo en [`docs/release/RELEASE_v4.0.0.md`](docs/release/RELEASE_v4.0.0.md)._

### Added
- **Histórico append-only (`currency_history`)**: nueva tabla con las mismas claves de dominio y FKs del esquema normalizado, migración Alembic `0005_add_currency_history_table`, inserción atómica en `save_currencies_to_db` y endpoint paginado `GET /api/v1/venezuela/history` en `api/controller/history_controller.py` con `PaginationMeta` en `BaseResponse.meta` (#14).
- **Endpoint parametrizado por mercado**: nueva ruta `PUT /api/v1/venezuela/update-currencies/{market}` (`market: MarketName`) protegida con `enforce_write_rate_limit` y `verify_write_access`, manteniendo la agrupación de tags en Swagger (#70, #69).
- **Esquema relacional normalizado**: nuevas tablas `countries` (PK ISO `code CHAR(2)`), `platforms` y `currency_types` (`fiat` | `stablecoin` | `crypto`) con migración única Alembic `0004_normalize_schema_and_market_type` y columna `source_date` en `currencies` (#73, #74).
- **Despacho asíncrono de alertas vía Upstash QStash**: endpoint `POST /api/v1/internal/alerts/dispatch` protegido con `verify_write_access` (`Upstash-Signature`) y `enforce_write_rate_limit`, evaluación de cooldown antes de publicar, envío paralelo Email + Telegram con `asyncio.gather` reutilizando `httpx.AsyncClient` compartido, *loop guard* y fallback local/tests sin `QSTASH_TOKEN` (#149).
- **Observabilidad y trazabilidad**: middleware ASGI puro `RequestIDMiddleware` (`X-Request-ID` propagado vía `ContextVar`, respuestas HTTP, CORS y `AlertEvent` sin alterar `dedup_key()`) y logs estructurados configurables vía `LOG_FORMAT=json|text` (#145).
- **Hardening de arranque y readiness**: `GET /health/ready` (`SELECT 1` vía `asyncio.to_thread` → `200`/`503`) manteniendo `/health` como liveness, `/__import_error` y tracebacks ocultos sin flag debug en producción, y exclusión de `init_db()` del cold start productivo (#144).
- **UI de bienvenida y vistas de error**: panel de bienvenida rediseñado con enlaces y paleta `themeV2` (#8, PR #142), helper compartido `api/utils/html/head_links.py` y vista branded `api/utils/html/error_html.py` alineada con `/docs` y `/redoc` (#7).
- **Seguridad y operación HTTP**: `CORSMiddleware` configurable por `CORS_ORIGINS` (PR #133), rate-limiting acotado con esquemas OpenAPI OR (`QStashSignature` / `BearerAuth`), aislamiento del bypass TLS exclusivamente al host del BCV (PR #126), `pool_pre_ping` + `NullPool` para serverless (PR #127) y caché TTL en memoria por fuente (PR #128).
- **Tooling de releases**: nueva skill `.agents/skills/release-manager/SKILL.md` alineada con `.agents/rules/release-versioning.md` y `.claude/pr-config.json` (#153).

### Changed
- **BREAKING**: contrato `/api/v1` actualizado con nombres canónicos limpios de moneda sin sufijos `-Buy`/`-Sell` (Opción A: `"Tether"`, `"USD Coin"`, `"Dólar"`), separación explícita de `market_type` (`'official' | 'parallel' | 'na'`, serializado como `null` en JSON cuando es `'na'`) respecto a `variant` (`'na' | 'buy' | 'sell' | 'average'`), y `UNIQUE(country_code, currency_id, platform_id, variant, market_type)` (#73, #74).
- **BREAKING**: Exchange Monitor normalizado bajo código `USD` y `market_type='parallel'` (`ve-em` → `variant='na'`, `ve-average` → `variant='average'`) (#73, #74).
- **Provider Pattern**: `api/services/dollar_services.py` dividido en 9 proveedores independientes en `api/providers/*.py` bajo `BaseRateProvider` / `ProviderRegistry` (`api/providers/base.py`), dejando `DollarService` como orquestador ligero y preservando `lxml` + `asyncio.to_thread` (#45, PR #140) y type hints verificados con `mypy` (#23, PR #139) (#146).
- **Inyección de dependencias y singleflight**: `DollarService` y `HttpClient` unificados vía `app.state` + `Depends` (`api/core/dependencies.py`), `httpx.AsyncClient` compartido entre HTTP, Telegram y alertas, `live_rate_cache` movida al servicio con singleflight por `(loop, key)` eliminando el doble `deepcopy` e interfaz desacoplada `RateCacheStore` lista para Redis a futuro (#148).
- **Configuración tipada**: `Config` y todos los `os.getenv()` dispersos migrados a `Settings(BaseSettings)` (`pydantic-settings==2.15.0`) conservando nombres exactos de variables y comportamiento *fail-fast* sin exponer secretos (#147).
- **Lecturas sin N+1 y Swagger**: consultas con `joinedload`/`contains_eager` en 1 query con `INNER JOIN` (#74), agrupación de endpoints de Swagger por tag de mercado con guardrail (#69, PR #141), parámetro `status` en `api_response` (PR #137), migración a SQLAlchemy 2.0 `DeclarativeBase` (PR #151) y `Constants.VERSION` actualizado a `4.0.0`.

### Removed
- **BREAKING**: tabla `platform_dates` (la fecha reportada por la fuente pasa a `currencies.source_date`) (#74).
- **BREAKING**: valores heredados `"oficial"`/`"paralelo"` en `variant` y códigos sintéticos `"em"`/`"average"` (#73).

## [3.2.0] - 2026-12-27

_The Operations, Alerts & Telegram Bot Update. Detalle completo en [`docs/release/RELEASE_v3.2.0.md`](docs/release/RELEASE_v3.2.0.md)._

### Added
- **Bot de Telegram completo e interactivo**: `TelegramBotClient` sobre `httpx`, endpoint webhook `POST /telegram/webhook` con validación *fail-closed* de `X-Telegram-Bot-Api-Secret-Token`, script CLI `scripts/register_telegram_webhook.py` (`--dry-run`, `--info`, `--delete`, `--commands`, `allowed_updates=["message", "callback_query"]`) y documentación en `docs/architecture/telegram-bot.md` (#76, #135).
- **Comandos y UX interactiva en Telegram**: `/tasas`, `/dolar`, `/mercado <nombre>`, `/help`, `/start` con lectura desde BD (`saved-currencies`) por defecto, menú nativo (`setMyCommands`), fallback amigable, formato HTML con branding **DolarTracker**, teclados inline, manejo de `callback_query` (`editMessageText` + `answerCallbackQuery`) y paginación por plataforma (#77, #78).
- **Canal de alertas en vivo por Telegram** (`TelegramAlertChannel`, tópico `alerts.telegram`) integrado en `AlertDispatcher` con escape HTML y truncamiento seguro (#114).
- **Sistema de alertas por correo vía Resend** (`ResendEmailAlertChannel`, plantilla HTML y cooldown anti-spam por tópico) y captura genérica mediante `AlertLoggingHandler` + alertas en `HTTPException` 5xx (#113, #122).
- **Configuraciones dinámicas (`app_settings`)**: tabla en PostgreSQL con migración Alembic `0003_add_app_settings_table`, servicio `settings_service` y endpoints CRUD protegidos bajo `/api/v1/admin/settings` (#111, #112).
- **Cron serverless con Upstash QStash**: autenticación dual (`Upstash-Signature` o `Authorization: Bearer <UPDATE_API_KEY>`) en `PUT /api/v1/venezuela/update-currencies` y script declarativo `scripts/sync_qstash_schedules.py` (#107).
- **Tolerancia a fallos parciales (`207 Multi-Status`)** en `update-currencies` con reintento por fuente y detalle estructurado de mercados exitosos/fallidos (PR #118).

### Changed
- `Constants.VERSION` actualizado a `3.2.0`.
- Encabezado `Cache-Control` añadido a las respuestas de íconos estáticos (`/favicon.ico`, `/favicon.png`, `/apple-touch-icon.png`) (#5).

### Fixed
- Favicon borroso reemplazado por ICO multi-resolución y PNGs retina (`favicon.png`, `apple-touch-icon.png`) (#5).
- Sanitización de errores internos, rechazo de tasas no finitas (`NaN`/`Inf`), omisión de reintentos ante timeout, matching case-insensitive de `ves/usd` en Airtm y soporte de separadores de miles en `formatCuValue` (PR #118).
- Hotfix en `vercel.json` eliminando el catch-all rewrite que interceptaba rutas de la API (PRs #104, #105).

### Removed
- Workflow obsoleto `.github/workflows/main.yml` de scraping programado en GitHub Actions, reemplazado por Upstash QStash (#107).

## [3.1.0] - 2026-08-07

_The Data Integrity Update. Detalle completo en [`docs/release/RELEASE_v3.1.0.md`](docs/release/RELEASE_v3.1.0.md)._

### Added
- Columna **`variant`** en `currencies` (NOT NULL, centinela `'na'`): identifica la serie de una cotización dentro de `(code, platform)` — `buy`/`sell` en los P2P y Airtm, `oficial`/`paralelo` en DolarAPI, `average` en los modos promedio (#73).
- Constraint `UNIQUE (code, platform, variant)` y migración `0002_add_currency_variant` con backfill de datos que **reutiliza** las filas huérfanas como la serie que faltaba, sin borrar ninguna (#73).
- Input `include_bcv` en el `workflow_dispatch` del cron, para refrescar el BCV fuera de su horario.
- `CurrencySchema` expone `variant` como campo opcional.

### Changed
- La **clave de negocio** de una cotización pasa de `(code, platform)` a `(code, platform, variant)`: el upsert, la lectura de BD y el cálculo de ROC en vivo cruzan por las tres columnas (#73).
- `_query_latest_rows` deja de usar la subconsulta `max(id)`, obsoleta con el `UNIQUE` nuevo.

### Fixed
- Las fuentes que publican varias series por moneda ya no se pisan entre sí al persistir: el lado de **compra** de Binance, Bybit, OKX, Bitget y Airtm, y el dólar **oficial** de DolarAPI, vuelven a tener fila propia. Antes solo sobrevivía la última serie escrita del lote (#73).
- La API dejaba de servir el dato fresco: el upsert escribía en la fila de `id` más bajo mientras la lectura devolvía `max(id)`, así que ante filas gemelas se servía la que nadie actualizaba —congelada desde julio en 12 de las 20 monedas (#73).
- El `change` de las fuentes con dos lados era el spread compra/venta en vez de la variación contra la corrida anterior (#73).
- El cron nunca incluía el BCV: decidía con `date -u +%H` = `"04"`, la hora real de arranque, y GitHub Actions retrasa los crons de 1 a 3 horas. Ahora se compara `github.event.schedule`, el cron literal que disparó la corrida.

## [3.0.0] - 2026-07-26

_The Contract & Performance Update. Detalle completo en [`docs/release/RELEASE_v3.0.0.md`](docs/release/RELEASE_v3.0.0.md)._

### Added
- **Body por mercado** (`MarketSelection`) con máquina de estados explícita para `update-currencies` y `saved-currencies`: cada fuente declara su modo (`off`, `solo-dolar`, `todas`, `bd-solo-dolar`, `bd-todas`, `average`, `ambas`, `own`, `own+monitor`), validado por mercado con Pydantic (#71).
- Soporte de **Docker** funcional: `Dockerfile` (imagen slim, usuario no-root), `.dockerignore` y `docker-compose.yml` con API + PostgreSQL y healthcheck (#25).
- **Logging estructurado** con logger central namespaced, nivel configurable vía `LOG_LEVEL` (opcional) y guardrail AST que falla si aparece `print()` en `api/` (#26).
- Router que **posee la versión** (`api/router/v1.py`), preparado para múltiples países y versiones coexistiendo (#52).
- El cron refresca las **nueve fuentes** con el Body por mercado, con `workflow_dispatch`, fallo visible ante no-2xx y soporte opcional de `UPDATE_API_KEY` (#72).

### Changed
- **BREAKING**: `update-currencies` y `saved-currencies` dejan de aceptar los flags de query (`bcv`, `yadio`, …, `fill_missing`, `enforce_*`) y reciben un Body por mercado; `saved-currencies` pasa de **GET a POST**. `update-currencies` rechaza los modos `bd-*` con `422` (#71).
- Lectura de BD acotada **en SQL**: última fila por `(code, platform)` con los filtros de plataforma y solo-dólar empujados a la consulta (#46, #14).
- `dollar_controller.py` renombrado a `venezuela_controller.py`; las rutas públicas no cambian (#52).
- Dependencias pinneadas con `==` en `requirements.txt` y `requirements-dev.txt` (#24).
- `UpdateCurrenciesResponseData` migrado a `model_config = ConfigDict(...)` de Pydantic v2 (#29).

### Fixed
- Eliminados dos patrones **N+1**: `calculate_live_changes` (#27) y `save_currencies_to_db` (#48) pasan a un número de queries constante, independiente de la cantidad de monedas.
- Clientes `httpx.AsyncClient` **compartidos a nivel de app** con keep-alive, con aislamiento entre el cliente `verify=True` y el `verify=False` para que la desactivación de TLS del BCV no se filtre a otras fuentes (#50).
- `update-currencies` devuelve `{message, updated_count}` en ambos caminos, sin depender de `populate_by_name` (#30).
- Import obsoleto de `dollar_controller` en el `lifespan` y en la suite tras el rename: dejaba de aplicarse el keep-alive y la suite quedaba en rojo.
- `createCurrency` deja de instanciar `Helper()` dos veces por moneda y el mapa de imágenes de plataforma pasa a constante de clase (#49).

### Removed
- Paquetes erróneos de `requirements.txt`: `asyncio` (stdlib desde Python 3.4) y `dotenv` (distribución equivocada; la correcta ya estaba como `python-dotenv`) (#24).

## [2.1.1] - 2026-07-24

_The Maintainability & Foundations Update. Detalle completo en [`docs/release/RELEASE_v2.1.1.md`](docs/release/RELEASE_v2.1.1.md)._

### Added
- Suite de tests del proyecto: parseo del HTML del BCV con fixtures, mapeo de JSON de Yadio/Binance y endpoints vía `httpx.MockTransport` (con casos de error); CI que corre `pytest` en cada PR (#20).
- Configuración de **Alembic** con la migración inicial del esquema y `init_db` ejecutado una sola vez en el arranque (#19).
- Guardrails de tooling: reglas que exigen tests por endpoint/fuente nueva, coherencia salida ↔ `response_model` y flujo de migraciones; auto-asignación de autor y labels por tipo en cada PR.

### Changed
- `getSavedCurrencies` ejecuta la lectura de BD en un hilo (`run_in_executor`), sin bloquear el event loop (#15).
- Fetch por fuente, bloque de las 4 tareas de Binance y cálculo de ROC centralizados para eliminar duplicación (DRY) (#21).

### Fixed
- Los endpoints devuelven el envelope tipado para que FastAPI aplique realmente el `response_model` declarado (fin del drift doc vs realidad) (#18).

### Removed
- Código muerto: `FilterParams`, la clase `BcvCurrency`, `Helper.validateDate`, `reset_db` y la línea comentada de `save_currencies_to_db`, sin imports huérfanos (#22).
- La base de datos SQLite `api/data/bcv.db` deja de versionarse y se ignora en `.gitignore` (#17).

## [2.1.0] - 2026-07-22

_The Multi-Source Update. Detalle completo en [`docs/release/RELEASE_v2.1.0.md`](docs/release/RELEASE_v2.1.0.md)._

### Added
- Seis fuentes de tasa nuevas sobre endpoints públicos: **Bybit P2P**, **OKX P2P**, **Bitget P2P**, **Airtm** (+ `/airtm/averaged`), **DolarAPI** y **Exchange Monitor** (scraping híbrido token CSRF + JSON).
- `update-currencies` y `saved-currencies` aceptan todas las fuentes como activadores independientes (ciclo guardar ↔ releer completo para las 8 fuentes).
- Filtros `enforce_em_own` / `enforce_em_average` en `saved-currencies` para acotar Exchange Monitor a su valor propio o a su promedio de forma independiente.
- `.env.example` con las variables requeridas; reglas de tooling `environment-variables` y `documentation-convention`; carpeta `design/` con `themeV2.json`.

### Changed
- `update-currencies` refactorizado a una tabla de fuentes emparejada con `zip` (elimina el conteo de índices frágil; sin cambio de comportamiento).
- Docstrings de servicios/endpoints y metadata OpenAPI actualizados con las fuentes.

### Fixed
- **Bitget 429**: los 4 pares se piden en serie (no en ráfaga) y reintentan ante `429` con backoff (respetando `Retry-After`).
- Parseo JSON tolerante (`strict=False`) en `HttpClient`: un carácter de control crudo en un anuncio P2P ya no tumba la fuente.

## [2.0.0] - 2026-07-08

_The Hardening & Versioning Update. Detalle completo en [`docs/release/RELEASE_v2.0.0.md`](docs/release/RELEASE_v2.0.0.md)._

### Added
- Versionado de los endpoints de negocio bajo el prefijo `/api/v1` (DT-008).
- Sobre de error uniforme con códigos tipados para todas las respuestas de error de la API (DT-007).
- Validación de variables de entorno requeridas al arranque, con fallo temprano y claro (DT-004).
- Proceso formal de CHANGELOG y versionado SemVer (DT-002).
- Versionado del tooling agéntico del repo: skills, rules y roles (DT-001).
- Control de despliegues en Vercel (allowlist `preview`/`main`) y flujo de promoción staged.
- Pruebas: caso de respuesta P2P vacía de Binance (DT-006) y sobre de error uniforme (DT-007).

### Changed
- **BREAKING**: los endpoints de negocio se movieron bajo `/api/v1`; los consumidores deben actualizar sus URLs (DT-008).
- `HttpClient` migrado a `httpx` asíncrono real; timeout HTTP extraído a `Constants` (DT-003).

### Fixed
- El scraper lanza errores tipados ante fallo de la fuente en vez de devolver una lista vacía con `200` (DT-005).
- Evitado `ZeroDivisionError` al promediar ofertas de Binance P2P validándolas antes (DT-006).

## [1.1.1] - 2026-04-15

_The Professionalization Update. Detalle completo en [`docs/release/RELEASE_v1.1.1.md`](docs/release/RELEASE_v1.1.1.md)._

### Added
- Custom ReDoc Dark Theme basado en la paleta de colores de `themeV2.json`.
- Custom Swagger UI con CSS inyectado para mantener coherencia visual con la marca.
- Identidad visual: `logo_center.svg` y `favicon.ico` integrados en toda la UI de la API.
- Página raíz dinámica que actúa como portal de bienvenida con accesos directos.
- Health Check: endpoint `/health` (JSON) y `/health/ui` (visual) para monitoreo de uptime.
- Licencia MIT.
- Guías de contribución para colaboradores externos.

### Changed
- Modularización de controladores: `docs_controller.py` y `health_controller.py` para limpiar el punto de entrada de la app.
- Ajustes de configuración para despliegues fluidos en Vercel.
- `.gitignore` afinado para entornos virtuales y limpieza de archivos de sistema.

## [1.1.0] - 2026-02-03

### Added
- Seguimiento de cambios de moneda y gestión de fecha de plataforma (change tracking).
- Registro de reloj de ejecución para los guardados (save execution clock).
- Soporte inicial para nuevos activos bancarios.
- Favicon.

### Fixed
- Refuerzo de la búsqueda por vigencia de fecha (enforce date vigency).
- Dependencias faltantes añadidas (hotfix de requerimientos).

### Changed
- Actualización de imágenes y recursos.

## [1.0.0] - 2026-01-28

### Added
- Nueva arquitectura modular: cliente HTTP para requests, config manager para leer `.env`, constantes divididas por políticas de negocio y capa de helpers.
- Servicios de búsqueda de monedas y endpoints del servicio de dólar.
- Envoltorio de respuesta (response wrapper) estandarizado.
- Plantilla HTML raíz y renderizado con datos desde `.env`.
- Persistencia para guardar y obtener monedas guardadas.
- Modo `bcv/with-memory`: usar la moneda del BCV en memoria o volver a scrapearla.
- Dockerfile y comando de ejecución.
- Constantes de nombre y versión de la app; helpers de formato de fecha y valor.

### Changed
- Refactor del modelo y de la estructura de BD de monedas.
- Reubicación de constantes y helpers a su nueva ubicación.

## [0.5.0] - 2025-11-06

### Added
- Implementación inicial de la API DolarTracker con funcionalidades de tipo de cambio.
- Workflow programado de GitHub Actions para scraping diario mediante cron.
- Manejo de conexión a PostgreSQL (psycopg2) y lógica de recuperación de monedas.
- Clase `Helper` para gestión de zona horaria.
- Carga de variables de entorno al inicio (dotenv).

### Fixed
- Corrección de rutas de importación entre controladores y servicios.
- Manejo de errores en la importación del router.
- Simplificación de la lógica de comparación de fechas.

[4.2.3]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v4.2.2...v4.2.3
[4.2.2]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v4.2.1...v4.2.2
[4.2.1]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v4.2.0...v4.2.1
[4.2.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v4.1.0...v4.2.0
[4.1.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v4.0.1...v4.1.0
[4.0.1]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v4.0.0...v4.0.1
[4.0.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v3.2.0...v4.0.0
[3.2.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v3.1.0...v3.2.0
[3.1.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v3.0.0...v3.1.0
[3.0.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v2.1.1...v3.0.0
[2.1.1]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v2.1.0...v2.1.1
[2.1.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v2.0.0...v2.1.0
[2.0.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v1.1.1...v2.0.0
[1.1.1]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Teixeira49/bcv_tracker_backend/compare/v0.5.0...v1.0.0
[0.5.0]: https://github.com/Teixeira49/bcv_tracker_backend/releases/tag/v0.5.0
