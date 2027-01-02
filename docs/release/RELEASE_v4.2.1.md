# Release Notes - v4.2.1 🧱
**DolarTracker Backend: The Layered Architecture Patch**
*Fecha de lanzamiento: 01 de Enero de 2027*

---

## 💎 Visión General

La versión **4.2.1** consolida la reorganización interna de **DolarTracker** hacia una **Arquitectura por Capas Técnicas (*Layered Architecture*)** estricta y verificable, sin alterar contratos HTTP, esquemas OpenAPI ni migraciones de base de datos. Cada capa queda ahora claramente delimitada (`router/`, `controller/venezuela/`, `services/`, `providers/`, `db/`, `models/`, `schemas/`, `core/`, `openapi/`, `utils/`), eliminando todas las dependencias invertidas y dejando el repositorio preparado para escalar a nuevos países.

---

## ✨ Registro de Cambios

### 🔌 Proveedores Autocontenidos (#177, PR #183 / #189)
- Eliminado `api/services/dollar_endpoints.py` y su dependencia invertida `providers -> services`.
- Los 9 proveedores en `api/providers/` (`bcv`, `yadio`, `binance`, `bybit`, `okx`, `bitget`, `airtm`, `dolarapi`, `exchange_monitor`) resuelven sus propias URLs dinámicamente desde `get_settings()`.
- Actualizado `tests/test_settings_config.py`.

### 📦 Separación de Contratos y Modelos ORM (#178, PR #184 / #189)
- Creada la carpeta `api/schemas/` (`__init__.py`, `schemas.py`, `setting_schemas.py`, `market_request.py`).
- Migrados los 28 archivos con imports en `api/` y `tests/` (0 referencias restantes a `api.models.(schemas|setting_schemas|market_request)`).
- `api/models/` conserva únicamente los modelos SQLAlchemy (`bd_currency.py`, `bd_provider_health.py`, `bd_setting.py`).

### 🗄️ Capa Dedicada de Persistencia `api/db/` (#179, PR #185 / #189)
- Creada la estructura `api/db/`:
  - `session.py` (`build_engine`, `engine`, `SessionLocal`, `session_scope`, `init_db`, `check_db_ready`).
  - `seed.py` (catálogos de referencia, `CatalogCache`, `ensure_reference_catalog`).
  - `repositories/currency_repository.py` (`CurrencyRepository` concreto + helpers).
  - `repositories/provider_health_repository.py` (queries ORM de `ProviderHealth`).
- `DollarService` recibe `currency_repository` opcional por constructor (sin `SessionLocal` ni queries `session.query(...)` directas).
- `provider_health_service.py` y `settings_service.py` reutilizan `session_scope` desde `api/db/session.py`.
- Eliminado `api/services/bd_service.py` y migrados todos los imports y monkeypatches en `api/` y `tests/`.

### 🧩 Composition Root y Limpieza de `api/core/` (#180, PR #186 / #189)
- `api/core/dependencies.py` asume la propiedad exclusiva de `dollar_service`, `telegram_client` y `command_handler`.
- Eliminados los singletons de módulo en `venezuela_controller.py` y `telegram_controller.py`, así como el import cruzado `telegram_controller -> venezuela_controller`.
- Desacoplados `api/core/alerts/dispatcher.py`, `api/core/telegram/admin.py` y `api/core/telegram/commands.py` mediante callbacks y `RateReaderProtocol` mínimo cableados desde el Composition Root (conservando compatibilidad sin `lifespan`).

### 🗺️ Sub-routers por País en `api/controller/venezuela/` (#181, PR #187 / #189)
- Dividido `venezuela_controller.py` e integrado `history_controller.py` en el paquete `api/controller/venezuela/` (`__init__.py`, `responses.py`, `live.py`, `sync.py`, `history.py`).
- `prefix="/venezuela"` se declara en cada sub-router para preservar el path exacto `/api/v1/venezuela` sin barra final ni cambios en OpenAPI.
- `api/router/v1.py` monta únicamente `from api.controller.venezuela import router as venezuela_router`.

### 📝 Documentación y Decisión Arquitectónica (#182, PR #188 / #189)
- Incorporado `docs/architecture/layered-architecture.md` como fuente de verdad de la arquitectura.
- Actualizados `README.md` y `CONTRIBUTING.md` con las 9 fuentes vigentes, diagrama Mermaid, mapa real de carpetas, dirección de dependencias, política de interfaces (`ABC` / `Protocol`), guía real de nuevas fuentes y tabla completa de `.agents/rules/`.

---

## 🔒 Invariantes Verificadas

- `dollar_endpoints` / `DollarEndpoints`: **0** referencias.
- `api.models.(schemas|setting_schemas|market_request)`: **0** referencias.
- `bd_service`: **0** referencias.
- `session.query` / `SessionLocal` en `api/services/dollar_services.py`: **0** referencias.
- `api/core/* → api/controller/*`: **0** referencias.
- `api/core/* (no dependencies.py) → api/services/*`: **0** referencias.
- `controller → controller`: **0** referencias.

---

## 🛠️ Notas de Actualización y Migraciones Alembic

- **Sin migraciones nuevas:** el esquema permanece en `0007_add_provider_health_table (head)`.
- **Sin nuevas variables de entorno:** compatibilidad 100% con `.env` y Vercel.

---

## ✅ Verificación

- **CI en PR #183–#189:** `Tests/pytest`, `Vercel` y `Vercel Preview Comments` en verde.
- **Suite de pruebas (`docs/release-v4.2.1`):** `venv/bin/pytest -q` → **438 passed** (0 fallos, 0 regresiones).

---

*DolarTracker - Monitorizando la economía con precisión y elegancia.*
