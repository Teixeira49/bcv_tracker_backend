# Release Notes - v4.0.0 🚀
**DolarTracker Backend: The Architecture, Normalization & History Update**
*Fecha de lanzamiento: 28 de Diciembre de 2026*

---

## 💎 Visión General

La versión **4.0.0** consolida una transformación arquitectónica integral de **DolarTracker Backend** en cuatro oleadas de ingeniería: normaliza por completo el modelo de datos relacional (`countries`, `platforms`, `currency_types`, `currencies` con `source_date`, `variant` y `market_type`), incorpora persistencia **histórica append-only** (`currency_history`) con un endpoint paginado de consulta, divide los scrapers en un **Provider Pattern** desacoplado, unifica la inyección de dependencias con un `httpx.AsyncClient` compartido y caché *singleflight*, centraliza la configuración con `pydantic-settings`, añade trazabilidad end-to-end (`X-Request-ID` y logs JSON estructurados) y traslada el despacho de alertas a **Upstash QStash** con ejecución paralela.

Además, endurece el arranque productivo y los probes de salud (`/health/ready`), alinea las vistas HTML de error y bienvenida con la paleta oficial, unifica la actualización de mercados en un endpoint parametrizado y formaliza el ciclo de lanzamientos mediante la skill `release-manager`.

> **Nota de compatibilidad (`MAJOR`):** esta versión introduce *breaking changes* intencionales en el contrato `/api/v1` y en el esquema de base de datos (ver **Evolución de la Arquitectura y Modelo de Datos** y **Notas de Actualización y Migraciones Alembic**).

---

## ✨ Registro de Cambios

### 🗄️ Modelo de Datos Normalizado e Histórico (#73, #74, #14, PR #151)
- **Esquema relacional normalizado (`0004_normalize_schema_and_market_type`):**
  - Nuevas tablas `countries` (PK natural ISO `code CHAR(2)`, `name`, `quote_currency_id`, `timezone`, `flag_url`), `platforms` (`id`, `slug`, `name`, `url`, `logo_url`, `is_active`) y `currency_types` (`id`, `code`, `name`, `asset_type` en `'fiat' | 'stablecoin' | 'crypto'`, `icon_url`).
  - `currencies` actualizada con `country_code`, `currency_id`, `platform_id`, `variant`, `market_type`, `value`, `change`, `source_date` y restricción `UNIQUE(country_code, currency_id, platform_id, variant, market_type)`.
  - Eliminación de la tabla `platform_dates` (la fecha reportada por la fuente pasa a `currencies.source_date`).
  - Separación explícita de `variant` (`'na' | 'buy' | 'sell' | 'average'`) y `market_type` (`'na' | 'official' | 'parallel'`, serializado como `null` en JSON cuando es `'na'`).
  - **BREAKING (Opción A):** nombres canónicos limpios en `/api/v1` sin sufijos `-Buy`/`-Sell` (`"Tether"`, `"USD Coin"`, `"Dólar"`), y Exchange Monitor normalizado bajo `USD` con `market_type='parallel'` (`ve-em` → `variant='na'`, `ve-average` → `variant='average'`).
  - Lecturas optimizadas con `joinedload`/`contains_eager` en una sola query con `INNER JOIN` (sin N+1).
- **SQLAlchemy 2.0 `DeclarativeBase` (PR #151):** migración del base declarativo a `sqlalchemy.orm`.
- **Histórico append-only (`0005_add_currency_history_table`, #14):**
  - Nueva tabla `currency_history` con las mismas FKs y clave de dominio (`country_code`, `currency_id`, `platform_id`, `variant`, `market_type`, `value`, `change`, `source_date`, `recorded_at`).
  - Inserción atómica durante `save_currencies_to_db`.
  - Nuevo endpoint `GET /api/v1/venezuela/history` en `api/controller/history_controller.py` con `PaginationMeta` en `BaseResponse.meta`.

### 🧩 Provider Pattern, DI y Caché Singleflight (#148, #146, #45, #23, PR #128, PR #139, PR #140)
- **Provider Pattern (`api/providers/`, #146):** extracción de las 9 fuentes de tasa desde `api/services/dollar_services.py` a módulos independientes bajo `BaseRateProvider` / `ProviderRegistry` (`api/providers/base.py`), dejando `DollarService` como orquestador ligero.
- **Parsing y tipado (#45, #23, PR #139, PR #140):** preservado `lxml` + `asyncio.to_thread` para el parseo HTML del BCV y corrección integral de type hints verificada con `mypy`.
- **DI unificada y `httpx.AsyncClient` compartido (#148):** registro de `DollarService` y `HttpClient` en `app.state` expuestos vía `Depends` (`api/core/dependencies.py`) para que HTTP, Telegram y alertas reutilicen el mismo cliente con keep-alive.
- **Caché TTL con *singleflight* (#148, PR #128):** traslado de `live_rate_cache` de `venezuela_controller.py` a `DollarService`, lock por `(loop, key)` eliminando el doble `deepcopy` e interfaz desacoplada `RateCacheStore` preparada para Redis a futuro.

### ⚙️ Configuración Tipada y Observabilidad (#147, #145, PR #133, PR #137)
- **Migración a `pydantic-settings` (#147):** `Config` y los `os.getenv()` dispersos (`write_auth.py`, `telegram_controller.py`, `telegram/client.py`, `alerts/channels.py`, etc.) migrados a `Settings(BaseSettings)` (`pydantic-settings==2.15.0`) conservando nombres exactos de variables y validación *fail-fast* sin exponer secretos.
- **Trazabilidad y logs estructurados (#145):** middleware ASGI puro `RequestIDMiddleware` (`X-Request-ID` propagado vía `ContextVar`, headers HTTP, CORS y `AlertEvent` sin alterar `dedup_key()`) y soporte de `LOG_FORMAT=json|text`.
- **CORS y contrato de respuesta (PR #133, PR #137):** `CORSMiddleware` configurable mediante `CORS_ORIGINS` y renombrado del parámetro `detail` a `status` en `api_response`.

### 🔔 Alertas Asíncronas y Seguridad Operativa (#149, #144, #31, PR #126, PR #127)
- **Despacho vía Upstash QStash (#149):** nuevo endpoint `POST /api/v1/internal/alerts/dispatch` protegido con `verify_write_access` (`Upstash-Signature`) y `enforce_write_rate_limit`, evaluación de cooldown antes de publicar, envío paralelo de Email + Telegram con `asyncio.gather` sobre el `httpx.AsyncClient` compartido, *loop guard* y fallback directo en local/tests cuando falta `QSTASH_TOKEN`.
- **Hardening de arranque y readiness (#144):** ocultamiento de `/__import_error` (`404`) y detalles de traceback (`503`) en producción detrás de flag debug, exclusión de `init_db()` del cold start productivo (solo dev/SQLite) y nuevo `GET /health/ready` (`SELECT 1` vía `asyncio.to_thread` → `200`/`503`) manteniendo `/health` como liveness.
- **Seguridad y pool serverless (#31, PR #126, PR #127):** rate-limiting acotado con esquemas OpenAPI OR (`QStashSignature` / `BearerAuth`), aislamiento del bypass TLS únicamente al host del BCV y `pool_pre_ping` + `NullPool` para entornos serverless.

### 🌐 API, Swagger, UI y Tooling (#70, #69, #8, #7, #153, PR #141, PR #142)
- **Endpoint unificado por mercado (#70):** nueva ruta parametrizada `PUT /api/v1/venezuela/update-currencies/{market}` (`market: MarketName`) con `enforce_write_rate_limit`, `verify_write_access` y tag `"Venezuela | Save Data"`.
- **Swagger y organización (#69, PR #141):** agrupación de endpoints por tag de mercado con guardrail automatizado.
- **Panel de bienvenida y vistas de error (#8, #7, PR #142):** rediseño del panel raíz con enlaces y paleta `themeV2`, helper `api/utils/html/head_links.py` y vista branded `api/utils/html/error_html.py` alineada con `/docs` y `/redoc`.
- **Skill `release-manager` (#153):** creación de `.agents/skills/release-manager/SKILL.md` alineada con `.agents/rules/release-versioning.md` y `.claude/pr-config.json`.

---

## 🏗️ Evolución de la Arquitectura y Modelo de Datos

| Aspecto | v3.2.0 (Antes) | v4.0.0 (Ahora) |
|---|---|---|
| Esquema BD | `currencies` plano + `platform_dates` | `countries`, `platforms`, `currency_types`, `currencies` (con `source_date`) + `currency_history` |
| Clave única | `(code, platform, variant)` | `(country_code, currency_id, platform_id, variant, market_type)` |
| Variantes y mercado | `variant` mezclaba `oficial`/`paralelo` y `buy`/`sell` | Ejes separados: `variant` (`na`/`buy`/`sell`/`average`) y `market_type` (`na`/`official`/`parallel`; `null` en JSON si `'na'`) |
| Nombres en `/api/v1` | Sufijos `-Buy`/`-Sell` y códigos sintéticos `em`/`average` | Nombres canónicos limpios (`"Tether"`, `"USD Coin"`, `"Dólar"`); Exchange Monitor bajo `USD` |
| Scrapers | Monolito en `api/services/dollar_services.py` | 9 proveedores en `api/providers/*.py` bajo `BaseRateProvider` / `ProviderRegistry` |
| Configuración | `Config` + `os.getenv()` dispersos | `Settings(BaseSettings)` centralizado con validación *fail-fast* |
| DI y HTTP | Instancias y clientes acoplados; caché en controlador | `app.state` + `Depends`, `httpx.AsyncClient` compartido y caché *singleflight* (`RateCacheStore`) |
| Alertas | Envío síncrono/directo en el ciclo de request | Despacho asíncrono vía Upstash QStash + `asyncio.gather` con fallback local |
| Observabilidad | Logs de texto sin ID de correlación | `RequestIDMiddleware` (`X-Request-ID`) + `LOG_FORMAT=json|text` + `/health/ready` |
| Histórico | Sin serie temporal persistida | `currency_history` append-only + `GET /api/v1/venezuela/history` paginado |

---

## 🛠️ Notas de Actualización y Migraciones Alembic

### Orden de despliegue
1. **Ejecutar migraciones Alembic antes de promover el código a producción:**
   - `0004_normalize_schema_and_market_type` (`down_revision = "0003_add_app_settings_table"`)
   - `0005_add_currency_history_table` (`down_revision = "0004_normalize_schema_and_market_type"`)
   ```bash
   alembic upgrade head
   ```
   *(Ambas migraciones fueron verificadas con `upgrade head`, `alembic check` y `downgrade -1` -> `upgrade head` sobre SQLite desechable con head único `0005_add_currency_history_table`.)*
2. **Revisar variables de entorno en Vercel:**
   - `ENV=production`, `APP_DEBUG=false`, `LOG_FORMAT=json`
   - `QSTASH_*`, `BACKEND_BASE_URL`, `UPDATE_API_KEY`
   - `CORS_ORIGINS` con los orígenes explícitos permitidos.
3. **Consumidores de `/api/v1`:**
   - Actualizar parsers que dependieran de sufijos `-Buy`/`-Sell` en `name`, códigos sintéticos `em`/`average` o valores `"oficial"`/`"paralelo"` en `variant`.

---

## ✅ Verificación

Suite completa ejecutada sobre la rama `development` tras reconciliar `v3.2.0` desde `main` y actualizar `Constants.VERSION = "4.0.0"`:

- `venv/bin/pytest -q` → **395 passed in 5.98s** (0 fallos, 0 regresiones).

---

## 🚀 Próximos Pasos

- **#75 (Vercel Blob):** subida manual de iconos, banderas y logos a Vercel Blob y carga de URLs en `countries`, `platforms` y `currency_types`.
- **#53 (Decodo proxies):** evaluación e integración futura de proxies para fuentes sensibles a rate-limit/bloqueos.
- **#143 (Upstash Redis):** implementación de un backend Redis sobre la interfaz desacoplada `RateCacheStore` introducida en `#148`.

---

*DolarTracker - Monitorizando la economía con precisión y elegancia.*
