# Guía de Contribución - BCV Tracker Backend 🤝

¡Gracias por tu interés en contribuir a **BCV Tracker**! Este documento detalla las reglas de implementación, la estructura arquitectónica y el flujo de trabajo para mantener el proyecto limpio, escalable y eficiente.

---

## 🏛️ Guía de Arquitectura

El proyecto utiliza **Arquitectura por Capas Técnicas (Layered Architecture)** para separar responsabilidades y mantener la dirección de dependencias en un solo sentido. La decisión completa vive en [`docs/architecture/layered-architecture.md`](docs/architecture/layered-architecture.md) (complementada por [`docs/architecture/api-versioning.md`](docs/architecture/api-versioning.md)).

### Mapa de capas

| Capa | Ruta | Responsabilidad |
|---|---|---|
| Entrypoint y Versionado | `api/main.py`, `api/router/v1.py` | Arranque FastAPI, `lifespan`, middlewares y montaje de rutas versionadas (`/api/v1`). |
| Controllers (HTTP) | `api/controller/` | `APIRouter` delgados (**cero lógica de negocio**). El dominio Venezuela vive en `api/controller/venezuela/` (`__init__.py`, `responses.py`, `live.py`, `sync.py`, `history.py`). Siempre responder usando `api_response`. |
| Services | `api/services/` | Lógica de negocio y orquestación (`dollar_services.py`, `provider_health_service.py`, `settings_service.py`). **No** abren `SessionLocal()` ni escriben `session.query(...)` directos (excepción pragmática: CRUD trivial en `settings_service.py`). |
| Providers | `api/providers/` | Adaptadores externos autocontenidos bajo `BaseRateProvider` y `ProviderRegistry`. Cada provider resuelve sus propias URLs leyendo `get_settings()`. |
| Persistencia (`db`) | `api/db/` | `session.py` (engine, `SessionLocal`, `session_scope`, `init_db`, `check_db_ready`), `seed.py` (catálogos idempotentes) y `repositories/` (`currency_repository.py`, `provider_health_repository.py`). |
| Modelos ORM | `api/models/` | Únicamente tablas SQLAlchemy (`bd_currency.py`, `bd_provider_health.py`, `bd_setting.py`). |
| Esquemas Pydantic | `api/schemas/` | Únicamente DTOs de entrada/salida y enums de mercado (`schemas.py`, `setting_schemas.py`, `market_request.py`). |
| Core / Infraestructura | `api/core/` | Composition Root (`dependencies.py`), `config/`, `client/`, `cache/`, `alerts/`, `telegram/`, `auth/`, `errors/`, `logging/`, `middleware/`, `response/`. |
| OpenAPI y Utils | `api/openapi/`, `api/utils/` | Temas Swagger/ReDoc, constantes centralizadas (`constants.py`, `scrapping_tags.py`, `tags_metadata.py`), helpers puros y plantillas HTML. |

### Dirección obligatoria de dependencias

- `controller/` **nunca** importa otro `controller/`.
- `core/` **nunca** importa `controller/` ni `services/` (la única excepción es el Composition Root en `api/core/dependencies.py`, que cablea singletons y callbacks).
- `providers/` **nunca** importa `services/`.
- `services/` delega queries SQLAlchemy en `api/db/repositories/`.

### Política de interfaces (`ABC` / `Protocol`)

- Usa **`abc.ABC`** solo cuando existan múltiples implementaciones concretas con comportamiento compartido (ej. `BaseRateProvider`, `AlertChannel`).
- Usa **`typing.Protocol` / `Callable`** solo para contratos estructurales mínimos en fronteras volátiles o para romper dependencias invertidas (ej. `RateCacheStore`, `RateReaderProtocol`, `SettingsLoader`).
- **No** crees interfaces espejo 1:1 innecesarias (`IDollarService`, `ICurrencyRepository`).

---

## 🛠️ Reglas de Implementación

Para mantener la calidad del código, sigue estas reglas:

1. **Async por defecto**: Todas las operaciones que involucren peticiones externas (scraping, APIs) o base de datos deben ser no bloqueantes (`httpx.AsyncClient`, `asyncio.to_thread` / `run_in_executor`).
2. **Inyección de Dependencias desde el Composition Root**: No instancies singletons en `controller/`. Regístralos en `api/core/dependencies.py` y consúmelos mediante `Depends(...)`.
3. **Acceso a datos encapsulado**: Las consultas ORM de dominio viven en `api/db/repositories/`, nunca dentro de `services/` ni `controller/`.
4. **Manejo de Constantes**: No escribas strings "mágicos" en el código. Agrégalos a `api/utils/constants/constants.py` o al archivo correspondiente.
5. **Scraping Limpio**: Si vas a añadir una nueva fuente de scraping, añade las clases/IDs de CSS a `api/utils/constants/scrapping_tags.py`.
6. **Base de Datos**: Cualquier cambio en los modelos de `api/models/` requiere una nueva migración de Alembic (`alembic revision --autogenerate`).
7. **Formateo y tipado**: Sigue **PEP 8**, agrega type hints y verifica con `mypy` y `pytest`.

---

## 🔄 Flujo de Trabajo (Workflow)

1. **Explora el código**: Familiarízate con `api/services/dollar_services.py`, ya que es el núcleo del proyecto.
2. **Crea una rama**:
   ```bash
   git checkout -b feature/nombre-de-tu-mejora
   ```
3. **Instala dependencias**: Asegúrate de tener el entorno virtual activo y haber ejecutado `pip install -r requirements.txt`.
4. **Implementa**: Sigue las guías de arquitectura mencionadas arriba.
5. **Prueba localmente**: Ejecuta el servidor con `uvicorn api.main:app --reload` y verifica tus cambios en Swagger UI (`/docs`).
6. **Pull Request**: Sube tus cambios a tu fork y abre un PR describiendo detalladamente qué has añadido o corregido.

---

## 🏷️ Versionado y Changelog

El proyecto sigue **[Semantic Versioning](https://semver.org/lang/es/)** (`MAJOR.MINOR.PATCH`, con tags `vX.Y.Z`) y mantiene un historial formal en [`CHANGELOG.md`](CHANGELOG.md) con el formato **[Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/)**.

### Cómo elegir el incremento (SemVer)

| Cambio predominante | Parte que sube | Ejemplo |
|---|---|---|
| Breaking change (`!` o footer `BREAKING CHANGE:`) | **MAJOR** | `v1.1.1` → `v2.0.0` |
| `feat` (nueva funcionalidad no-breaking) | **MINOR** | `v1.1.1` → `v1.2.0` |
| `fix`, `perf`, `refactor`, `docs`, `build`, `chore`… | **PATCH** | `v1.1.1` → `v1.1.2` |

El `type` predominante de tus commits (ver arriba) determina el incremento.

### Proceso para actualizar el changelog en cada release

El changelog **no se edita a mano en cada commit**: se actualiza al **lanzar una versión**, a partir de un **PR ya aprobado y mergeado**. Por cada release:

1. Se determina la versión nueva según la tabla SemVer de arriba.
2. Se escribe la nota de release detallada en `docs/release/RELEASE_v<X.Y.Z>.md`.
3. Se agrega una entrada **concisa** al tope de `CHANGELOG.md` (orden descendente, la más reciente primero) con la fecha de merge y solo las subsecciones que apliquen (`Added`, `Changed`, `Fixed`, `Removed`, `Deprecated`, `Security`).
4. Se mantienen los enlaces de comparación por versión al final del archivo (`[X.Y.Z]: .../compare/vA.B.C...vX.Y.Z`).
5. Se crea el **GitHub Release** con el tag `vX.Y.Z` sobre `main`.

El detalle completo de este flujo (con los gates de confirmación) vive en la convención del repositorio [`.agents/rules/release-versioning.md`](.agents/rules/release-versioning.md). El `CHANGELOG.md` es el resumen navegable; la nota en `docs/release/` es el documento extenso, y ambos deben ser consistentes con lo que el PR realmente cambió.

---

## 🚀 Nuevas Fuentes de Datos

Si deseas agregar un nuevo monitor de divisas (checklist completo en [`.agents/rules/add-rate-source.md`](.agents/rules/add-rate-source.md)):

1. Declara la variable de entorno base en `api/core/config/config.py`, `.env.example` y `README.md`.
2. Crea un nuevo proveedor en `api/providers/<fuente>.py` heredando de `BaseRateProvider`, resolviendo sus propias URLs desde `get_settings()`, y regístralo en `build_default_registry()` (`api/providers/__init__.py`).
3. Añade el mercado a `MarketName` / `ALLOWED_MODES` / `PLATFORM_BY_MARKET` (`api/schemas/market_request.py`) y al catálogo de seeding en `api/db/seed.py` (más su migración Alembic si agrega datos/esquema).
4. Expone las rutas en el sub-router correspondiente bajo `api/controller/venezuela/` (p. ej. `live.py`, con tag propio en `api/utils/constants/tags_metadata.py`) consumiendo `Depends(get_dollar_service)`.
5. Añade tests con fixtures estáticos / `httpx.MockTransport` y verifica `venv/bin/pytest -q`.

---

## 🤖 Tooling Agéntico (`.agents/` y `.claude/`)

Este repositorio versiona un conjunto de **convenciones y capacidades para asistentes de IA** (Claude Code y compatibles), de forma que todo el equipo desarrolle con las mismas reglas y atajos sin configuración adicional. Al clonar el repo ya vienen incluidos.

### Estructura de `.agents/`

```
.agents/
├── rules/    # Convenciones obligatorias del repositorio
├── roles/    # Personas/expertos especializados para tareas concretas
└── skills/   # Capacidades instalables (guías + scripts + plantillas)
```

#### `rules/` — Convenciones del repositorio
Reglas que el asistente debe respetar en todo el flujo `issue → rama → commits → PR → release`:

| Regla | Para qué sirve |
|---|---|
| `branch-naming.md` | Nomenclatura de ramas (`<tipo>/DT-<núm>`) y vínculo con el issue de GitHub |
| `commit-convention.md` | Conventional Commits + gitmoji (estilo extensión *vivaxy*) |
| `issue-convention.md` | Formato de issues (título con gitmoji + User Story + criterios) |
| `pull-request.md` | Flujo, título y descripción de las PR (lee `.claude/pr-config.json`) |
| `release-versioning.md` | SemVer, GitHub Releases y mantenimiento del `CHANGELOG.md` |
| `standard-response.md` | Envelope de respuesta JSON consistente de la API |
| `constants-centralization.md` | Prohíbe valores "mágicos"; centraliza constantes en `api/utils/constants/` |
| `environment-variables.md` | Sincroniza `Config`, `.env.example` y README al tocar variables de entorno (solo placeholders, nunca URLs reales) |
| `pagination-enforcement.md` | Uso obligatorio de paginación en endpoints de listado |
| `schema-naming-convention.md` | Convención de nombres del esquema de base de datos |
| `database-schema-sync.md` | Sincronización entre modelos y esquema documentado |
| `documentation-convention.md` | Todo método/endpoint/fuente nuevo nace documentado igual que el resto (docstring, OpenAPI y listas de fuentes sincronizadas) |
| `logging-convention.md` | Obliga a usar logging estructurado (`api/core/logging/logger.py`), no `print()`, en todo `api/` (con check en CI) |
| `add-rate-source.md` | Checklist obligatorio para integrar nuevas fuentes externas con `BaseRateProvider` y `ProviderRegistry` |
| `alembic-migrations.md` | Convenciones para crear, nombrar y ejecutar migraciones Alembic |
| `main-branch-protection.md` | Reglas de protección de la rama `main` (`Protect main (Production)`): prohibido push directo, force push y borrado |
| `test-coverage.md` | Estándares de cobertura y pruebas automatizadas |
| `write-endpoint-protection.md` | Protección obligatoria (`enforce_write_rate_limit` + `verify_write_access`) en endpoints de escritura y operativos |

#### `roles/` — Expertos especializados
Personas que orientan al asistente según el tipo de tarea:

- `backend_architect.md` — arquitectura en capas (FastAPI), envelope y patrones async.
- `database_specialist.md` — capa de persistencia (SQLAlchemy + PostgreSQL), upsert y sesiones.
- `domain_guardian.md` — invariantes del dominio cambiario (tasas, plataformas, Buy/Sell).
- `performance_optimizer.md` — concurrencia async real y detección de código bloqueante.
- `security_sentinel.md` — seguridad de la API pública (endpoint de escritura, secretos, scraping).
- `documentation_agent.md` — OpenAPI/Swagger/ReDoc, docstrings y ejemplos de Pydantic.

#### `skills/` — Capacidades instalables
Skills traídas del ecosistema abierto (FastAPI, scraping con BeautifulSoup, paginación, diseño de APIs, Neon, cron, etc.). Se gestionan con el CLI `npx skills` y su procedencia queda fijada en **`skills-lock.json`** (raíz del repo), que registra el `source`, `skillPath` y un `hash` por skill para reproducibilidad.

```bash
npx skills find <query>     # buscar skills en el ecosistema
npx skills add <package>    # instalar una skill
npx skills check            # ver actualizaciones disponibles
npx skills update           # actualizar las skills instaladas
```

### Configuración: `.claude/pr-config.json`
Config compartida que las reglas leen para operar de forma consistente:

- `branchProjectCode`: iniciales del proyecto para el ID de rama (`DT`).
- `baseBranch` / `productionBranch`: `development` / `main`.
- `triggerMode`: nivel de autonomía para subir PR/releases (`manual` | `ask` | `auto`).
- `draftsDir`: carpeta de borradores de PR (`docs/pull-requests/`).
- `reviewers`: reviewers candidatos del equipo.

### Qué se versiona y qué se ignora
- ✅ **Se versiona**: `.agents/` (rules, roles, skills), `.claude/pr-config.json` y `skills-lock.json`.
- 🚫 **Se ignora** (ver `.gitignore`): config personal/local del asistente (`.claude/settings.local.json`, `.claude/*.local.json`, `.mcp.local.json`), variables de entorno (`.env`) y cualquier secreto o artefacto local. **Nunca** subas credenciales dentro de `.claude/` o `.agents/`.

### Cómo usarlas
1. Clona el repo: las reglas, roles y skills ya están disponibles, sin setup extra.
2. Usa un asistente compatible (ej. Claude Code) desde la raíz del proyecto; detectará automáticamente `.agents/` y `.claude/pr-config.json`.
3. Al crear issues, ramas, commits, PR o releases, el asistente aplicará las reglas de `.agents/rules/`.
4. Para tareas específicas, invoca el rol adecuado de `.agents/roles/`.
5. Para añadir o actualizar skills, usa `npx skills` y **commitea** los cambios en `.agents/skills/` junto con `skills-lock.json`.

---

¡Feliz codificación! Si tienes dudas, abre un **Issue** para discutir tu propuesta antes de empezar.
