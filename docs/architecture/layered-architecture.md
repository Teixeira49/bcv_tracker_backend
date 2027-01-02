# Arquitectura por Capas Técnicas (Layered Architecture)

> Decisión arquitectónica adoptada para DolarTracker Backend. Define el estilo
> estructural del repositorio, las responsabilidades de cada capa, la dirección
> obligatoria de dependencias, la política de interfaces (`ABC` / `Protocol`) y
> el plan de migración incremental (issues #177–#182).

---

## 1. Contexto y decisión estructural

El proyecto evolucionó orgánicamente sobre FastAPI + SQLAlchemy 2.0 hasta
alcanzar ~3.600 líneas en controladores y servicios, 9 proveedores de tasas
externas, sistema de alertas multicanal, bot de Telegram, caché TTL con
singleflight y ~65 archivos de tests.

Se evaluaron los dos estilos predominantes en backends FastAPI en producción:

| Criterio | A · Capas Técnicas (*Layered Architecture*) | B · Por Dominio (*Vertical Slicing*) |
|---|---|---|
| Alineación con el estado actual del repo | ~85–90% ya estructurado así | Requeriría desarmar `controller/`, `services/` y `models/` |
| Costo y riesgo de migración | Bajo–medio (5 refactors incrementales) | Alto (churn masivo en imports y ~65 tests) |
| Adaptación al tamaño y dominio (~3.6k LOC) | Óptima; dominio cohesivo y compartido | Pensada para monolitos grandes con múltiples equipos |
| Escalabilidad multi-país (junto a `api-versioning.md`) | Natural (`controller/<pais>/`, `providers/`, `services/` compartidos) | Duplica fronteras cuando la lógica core es común |

### Decisión: **Arquitectura por Capas Técnicas (Layered Architecture)**

Nos apegamos explícitamente a **Capas Técnicas** bien delimitadas, combinada
con la decisión ortogonal de versionado de contrato documentada en
[`docs/architecture/api-versioning.md`](api-versioning.md).

---

## 2. Decisión sobre persistencia y contratos (`models/` vs `schemas/` vs `db/`)

Para separar los modelos ORM de SQLAlchemy de los esquemas Pydantic de API y de
la infraestructura de base de datos, se adopta la **Opción 1** (convención
estándar de FastAPI):

- **`api/models/`** $\rightarrow$ **únicamente modelos ORM de SQLAlchemy**
  (`bd_currency.py`, `bd_provider_health.py`, `bd_setting.py`). Mantiene
  intactos los imports de Alembic en `migrations/env.py` sin introducir riesgo
  de drift en migraciones.
- **`api/schemas/`** $\rightarrow$ **únicamente esquemas Pydantic / DTOs y
  contratos de entrada/salida** (`schemas.py`, `setting_schemas.py`,
  `market_request.py`).
- **`api/db/`** $\rightarrow$ **infraestructura de base de datos, seeding y
  repositorios de acceso a datos** (`session.py`, `seed.py`,
  `repositories/`).

*(Se descartó mover los modelos ORM dentro de `api/db/models/` para preservar
la convención idiomática `models/` vs `schemas/` de FastAPI y minimizar
fricción con Alembic.)*

---

## 3. Estructura objetivo de capas

```text
api/
├── main.py                      # Entrypoint FastAPI, lifespan, middleware, montaje de routers
├── router/                      # Dueño del versionado de API (v1.py, futuro v2.py)
│   └── v1.py
├── controller/                  # Capa de presentación HTTP (APIRouter delgados, 0 lógica de negocio)
│   ├── venezuela/               # Sub-routers de país ensamblados por __init__.py
│   │   ├── __init__.py          # APIRouter() que incluye live, sync e history
│   │   ├── responses.py         # Helpers DRY para bloques OpenAPI responses={}
│   │   ├── live.py              # APIRouter(prefix="/venezuela") — GET en vivo por fuente
│   │   ├── sync.py              # APIRouter(prefix="/venezuela") — PUT /update-currencies*, POST /saved-currencies
│   │   └── history.py           # APIRouter(prefix="/venezuela") — GET /history
│   ├── settings_controller.py
│   ├── alerts_controller.py
│   ├── health_controller.py
│   ├── docs_controller.py
│   └── telegram_controller.py
├── schemas/                     # Contratos Pydantic (requests, responses, enums de mercado)
│   ├── schemas.py
│   ├── setting_schemas.py
│   └── market_request.py
├── services/                    # Lógica de negocio y orquestación (caché, ROC, alertas, salud)
│   ├── dollar_services.py
│   ├── provider_health_service.py
│   └── settings_service.py
├── providers/                   # Adaptadores de fuentes externas (100% autocontenidos)
│   ├── base.py                  # BaseRateProvider(ABC), ProviderMetadata, ProviderRegistry
│   ├── bcv.py                   # Cada provider resuelve su propia URL desde get_settings()
│   ├── binance.py
│   └── ...
├── db/                          # Capa de persistencia (infraestructura + seed + queries SQLAlchemy)
│   ├── session.py               # build_engine, engine, SessionLocal, init_db, check_db_ready, session_scope
│   ├── seed.py                  # SEED_*, CatalogCache, ensure_reference_catalog
│   └── repositories/
│       ├── currency_repository.py
│       └── provider_health_repository.py
├── models/                      # Modelos ORM de SQLAlchemy (tablas de BD)
│   ├── bd_currency.py
│   ├── bd_provider_health.py
│   └── bd_setting.py
├── core/                        # Infraestructura transversal (sin dependencias hacia controller/ ni services/)
│   ├── dependencies.py          # Composition Root: wiring de singletons y app.state
│   ├── config/
│   ├── client/
│   ├── cache/
│   ├── alerts/
│   ├── telegram/
│   ├── auth/
│   ├── errors/
│   ├── logging/
│   ├── middleware/
│   └── response/
├── openapi/                     # Theming Swagger UI / ReDoc
└── utils/                       # Constantes centralizadas, helpers puros y plantillas HTML
```

---

## 4. Dirección obligatoria de dependencias

Las dependencias entre capas deben fluir en una sola dirección (de arriba hacia
abajo):

```mermaid
flowchart TD
    Main["api/main.py + Composition Root (dependencies.py)"]
    Router["api/router/ (v1)"]
    Controller["api/controller/ (sub-routers HTTP)"]
    Services["api/services/ (lógica de negocio)"]
    Providers["api/providers/ (integraciones externas)"]
    DB["api/db/ (session, seed, repositories)"]
    Models["api/models/ (ORM SQLAlchemy)"]
    Schemas["api/schemas/ (Pydantic DTOs)"]
    Core["api/core/ + api/utils/ (infraestructura transversal)"]

    Main --> Router
    Router --> Controller
    Controller --> Services
    Controller --> Schemas
    Services --> Providers
    Services --> DB
    Services --> Models
    Services --> Schemas
    Providers --> Models
    Providers --> Schemas
    DB --> Models
    Providers --> Core
    DB --> Core
    Services --> Core
    Controller --> Core
```

### Reglas estrictas (invariantes de arquitectura)

1. **`controller/` $\not\rightarrow$ `controller/`:** ningún controller importa
   singletons ni helpers de otro controller (p. ej. `telegram_controller` nunca
   importa `dollar_service` desde `venezuela_controller`).
2. **`core/` $\not\rightarrow$ `controller/`:** los singletons viven en el
   *Composition Root* (`dependencies.py`), nunca declarados a nivel de módulo en
   un controller.
3. **`core/` $\not\rightarrow$ `services/`:** los componentes transversales en
   `core/` (como `AlertDispatcher` o `TelegramBotClient`) no importan módulos de
   `api/services/`; reciben sus colaboraciones inyectadas (vía `Callable` o
   `Protocol` mínimo) desde el *Composition Root*.
4. **`providers/` $\not\rightarrow$ `services/`:** cada proveedor en
   `api/providers/` es autocontenido y lee su URL base directamente desde
   `api/core/config` (`get_settings()`).
5. **`services/` $\not\rightarrow$ queries SQLAlchemy directas:** los servicios
   de negocio no abren `SessionLocal()` ni construyen joins `session.query(...)`
   en línea; delegan el acceso a datos a `api/db/repositories/` (excepción
   pragmática permitida: CRUD trivial autocontenido como `settings_service.py`
   mientras no justifique un wrapper vacío).

---

## 5. Política de interfaces (`abc.ABC` y `typing.Protocol`)

En Python no se implementan interfaces 1:1 espejo (*Header Interfaces*, tipo
`IDollarService` / `ICurrencyRepository`) entre cada capa. La creación de
abstracciones formales se rige por tres criterios estrictos:

1. **Usar `abc.ABC`** cuando existen **múltiples implementaciones concretas y
   comportamiento compartido** (ejemplos vigentes en el repo):
   - `BaseRateProvider` (`api/providers/base.py`) — 9 implementaciones.
   - `AlertChannel` (`api/core/alerts/channels.py`) — 2 implementaciones extensibles.
2. **Usar `typing.Protocol` (PEP 544) o `Callable`** cuando se necesita un
   **contrato estructural mínimo** para:
   - Intercambiar un backend de infraestructura volátil sin acoplar consumidores
     (ejemplo vigente: `RateCacheStore` en `api/core/cache/ttl_cache.py`).
   - Romper una dependencia invertida (p. ej. inyectar `settings_loader` en
     `AlertDispatcher` o `session_factory: Callable[[], Session]` en
     repositorios/servicios).
3. **No crear interfaces** cuando solo existe una implementación concreta y la
   capa se sustituye en tests mediante FastAPI `Depends` / `dependency_overrides`
   o inyección directa por constructor (`Controller -> Service`, `Service -> Repository` concreto).

---

## 6. Plan de migración incremental (Issues #177–#182)

La convergencia hacia esta arquitectura se divide en **6 issues independientes y
ordenados** para minimizar el riesgo y mantener toda la suite de tests en verde
en cada paso:

| Orden | Issue | Alcance | Dependencias |
| :-: | :--- | :--- | :--- |
| 1 | **#177** | Eliminar `api/services/dollar_endpoints.py` y mover la resolución dinámica de URLs dentro de cada provider en `api/providers/` | Ninguna |
| 2 | **#178** | Separar modelos ORM (`api/models/`) de esquemas Pydantic (`api/schemas/`) — Opción 1 | Ninguna |
| 3 | **#179** | Crear `api/db/` (`session.py`, `seed.py`, `repositories/`) y sacar `bd_service.py` y queries ORM de `DollarService` y `provider_health_service.py` | Recomendado tras #177 y #178 |
| 4 | **#180** | Corregir Composition Root en `dependencies.py` (sacar singletons de controllers y eliminar imports `core -> controller` / `core -> services`) | Recomendado tras #179 |
| 5 | **#181** | Dividir `venezuela_controller.py` en sub-routers bajo `api/controller/venezuela/` (`live.py`, `sync.py`, `history.py`, `responses.py`) | **Después de #180** |
| 6 | **#182** | Actualizar `README.md` y `CONTRIBUTING.md` documentando la Layered Architecture y el árbol final del repositorio | **Después de #177–#181** |

### Notas para el agente ejecutor

- Ejecutar cada issue en su propia rama/PR siguiendo `.agents/rules/branch-naming.md`,
  `.agents/rules/commit-convention.md` y `.agents/rules/pull-request.md`.
- No alterar contratos HTTP (paths `/api/v1/...`, payloads JSON, status codes,
  seguridad `QStashSignature` / `BearerAuth`, tags OpenAPI) ni nombres de
  variables de entorno en `.env`.
- Verificar al cierre de cada issue que `pytest` pasa al 100% sin regresiones.
