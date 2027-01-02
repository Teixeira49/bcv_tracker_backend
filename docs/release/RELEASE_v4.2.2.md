# Release Notes - v4.2.2 🧩
**DolarTracker Backend: The Layered Architecture Follow-up & Visual Stack Patch**
*Fecha de lanzamiento: 01 de Enero de 2027*

---

## 💎 Visión General

La versión **4.2.2** cierra los dos puntos de seguimiento de la migración a **Arquitectura por Capas Técnicas (*Layered Architecture*)** iniciada en `v4.2.1` y suma una mejora visual autocontenida al `README.md`:

- Completa la inyección de dependencias de persistencia en `DollarService`, eliminando el último llamado directo a la función global `save_currencies_to_db`.
- Sincroniza las reglas y roles internos en `.agents/` y la decisión de versionado `docs/architecture/api-versioning.md` con las rutas vigentes.
- Incorpora un diagrama SVG vectorial del stack tecnológico real del backend directamente en el `README.md`.

No hay cambios en contratos HTTP, esquemas OpenAPI, migraciones Alembic ni variables de entorno.

---

## ✨ Registro de Cambios

### 💉 Inyección de Dependencias en Persistencia (#191, PR #193 / #195)
- `DollarService.save_currencies_to_db_async` delega ahora en `self.currency_repository.save_currencies` mediante `loop.run_in_executor`.
- Eliminado el import huérfano `save_currencies_to_db` de `api/services/dollar_services.py` (la función pública de módulo se conserva en `api/db/repositories/currency_repository.py` por compatibilidad).
- Añadido `tests/test_currency_repository_di.py` (2 tests nuevos) verificando que `DollarService(currency_repository=fake_repo)` enruta `save_currencies_to_db_async`, `getSavedCurrencies` y `calculate_live_changes` exclusivamente por el repositorio inyectado sin tocar `SessionLocal`, y que una lista vacía omite la escritura.

### 🗂️ Sincronización de Rutas en `.agents/` y Versionado (#192, PR #194 / #195)
- Actualizados 5 archivos para reflejar la estructura real descrita en `docs/architecture/layered-architecture.md`:
  - `.agents/rules/add-rate-source.md`
  - `.agents/rules/database-schema-sync.md`
  - `.agents/roles/database_specialist.md`
  - `.agents/roles/backend_architect.md`
  - `docs/architecture/api-versioning.md`
- Eliminadas referencias obsoletas a `dollar_endpoints`, `DollarEndpoints`, `bd_service`, `venezuela_controller` y `history_controller`.
- Preservados intactos los documentos históricos (`docs/release/`, `docs/pull-requests/`, `docs/research/`) y la decisión de diseño Opción A en `api-versioning.md`.

### 🎨 Diagrama Vectorial del Stack Tecnológico (#196, PR #197 / #198)
- Creado `docs/assets/tech-stack.svg`, diagrama SVG vectorial autocontenido (sin dependencias externas que rompan la CSP de GitHub) con la paleta oscura oficial de DolarTracker (`#040A10`, `#0A243A`, `#39E079`, `#4990E2`).
- Representa las 22 tecnologías y servicios de terceros realmente implementados en el repositorio, agrupados en 6 bloques conectados:
  - *Cloud, Assets & Runtime*: Vercel, Vercel Blob, Docker, Python.
  - *API Core*: FastAPI, Pydantic, Uvicorn.
  - *Async Scraping & HTTP*: HTTPX, BS4 · lxml, HTTP Proxy.
  - *Cron & Alerts*: QStash (Upstash), Resend, Telegram.
  - *Data & Persistence*: SQLAlchemy, Alembic, PostgreSQL, Neon.
  - *Quality, Docs & CI/CD*: Pytest, Mypy, Swagger UI, ReDoc, GitHub Actions.
- Integrado en `README.md` bajo la subsección `### Diagrama del Stack Tecnológico`.

---

## 🛠️ Notas de Actualización y Migraciones Alembic

- **Sin migraciones nuevas:** el esquema permanece en `0007_add_provider_health_table (head)`.
- **Sin nuevas variables de entorno:** compatibilidad 100% con `.env` y Vercel.

---

## ✅ Verificación

- **CI en PR #193–#198:** `Tests/pytest`, `Vercel` y `Vercel Preview Comments` en verde.
- **Suite de pruebas (`docs/release-v4.2.2`):** `venv/bin/pytest -q` → **440 passed** (0 fallos, 0 regresiones).
- **Auditoría de rutas obsoletas:** `grep -rn "dollar_endpoints\|DollarEndpoints\|bd_service\|venezuela_controller\|history_controller" .agents/ docs/architecture/api-versioning.md` → **0 resultados**.

---

*DolarTracker - Monitorizando la economía con precisión y elegancia.*
