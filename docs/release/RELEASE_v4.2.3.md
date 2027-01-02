# Release Notes - v4.2.3 🐳
**DolarTracker Backend: The Python 3.12 CI & Docker Modernization Patch**
*Fecha de lanzamiento: 01 de Enero de 2027*

---

## 💎 Visión General

La versión **4.2.3** alinea el entorno de integración continua en **GitHub Actions** con la versión de Python de la imagen Docker (`3.12`) y moderniza el `Dockerfile`, `.dockerignore` y `docker-compose.yml` para reflejar el estado real de **DolarTracker**:

- El CI ejecuta `pytest` sobre **Python 3.12**, coincidiendo con `python:3.12-slim`.
- La imagen Docker incluye `tzdata` para resolver `America/Caracas` sin caer a UTC, evita duplicar capas con `COPY --chown=appuser:appuser`, soporta `PORT` dinámico con `--proxy-headers`, incorpora `HEALTHCHECK` sin `curl` y excluye artefactos innecesarios de forma recursiva.
- `docker-compose.yml` ejecuta `alembic upgrade head` automáticamente antes de levantar la API, arranca con `ENV=development` por defecto e incluye `healthcheck` en el servicio `app`.

No hay cambios en contratos HTTP, esquemas OpenAPI, migraciones Alembic ni variables de entorno obligatorias.

---

## ✨ Registro de Cambios

### 💚 Alineación de Python 3.12 en CI (#200, PR #203 / #206)
- Actualizado `.github/workflows/tests.yml` de `python-version: "3.10"` a `python-version: "3.12"` (sin `strategy.matrix`, preservando el nombre exacto del check obligatorio `pytest` en el Ruleset `Protect main (Production)`).
- Actualizada la sección `Requisitos Previos` en `README.md` (`Python 3.10 o superior (CI y Docker usan Python 3.12).`).

### 👷 Modernización de `Dockerfile` y `.dockerignore` (#201, PR #204 / #206)
- Instalado `tzdata` con `DEBIAN_FRONTEND=noninteractive` y limpieza de `/var/lib/apt/lists/*` para evitar fallback silencioso a UTC en `ZoneInfo("America/Caracas")`.
- Creado usuario no-root `appuser` (UID 1000) antes de `COPY --chown=appuser:appuser . .` para evitar duplicar capas de `/app`.
- Añadido `HEALTHCHECK` usando stdlib de Python (`urllib.request`) contra `http://127.0.0.1:${PORT}/health`, tolerante a `PORT` ausente o vacío (`os.environ.get("PORT") or "8000"`).
- Actualizado `CMD` a `exec uvicorn api.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers` (propagación limpia de `SIGTERM` y 1 worker por `TTLCache` y `SlidingWindowRateLimiter` en memoria).
- Recortado `.dockerignore` excluyendo `.agents/`, `.claude/`, `.github/`, `.mypy_cache/`, `tests/`, `pytest.ini`, `requirements-dev.txt`, `skills-lock.json`, `design/`, `docs/`, `*.md`, `vercel.json`, `Dockerfile`, `docker-compose.yml`, `.dockerignore` y `scripts/promote.sh`, con patrones recursivos `**/__pycache__/`, `**/*.pyc`, `**/*.pyo`, `**/*.pyd` y `**/.DS_Store`.

### 🗄️ Migraciones Automáticas en `docker-compose.yml` y Docs Docker (#202, PR #205 / #206)
- Añadido servicio one-shot `migrate` (`alembic upgrade head`, `restart: "no"`) dependiente de `db` (`service_healthy`).
- Actualizado `app` para depender de `db` (`service_healthy`) y `migrate` (`service_completed_successfully`), establecer `ENV: ${ENV:-development}` por defecto, exponer `${PORT:-8000}:${PORT:-8000}`, incluir `healthcheck` con stdlib de Python (`os.environ.get("PORT") or "8000"`) y compartir `image: dolartracker:local`.
- Actualizada la sección `Despliegue con Docker` en `README.md`: corrige la afirmación obsoleta sobre `init_db()` en PostgreSQL, documenta `alembic upgrade head` automático en Compose y explícito en standalone, soporte de `PORT` dinámico y recomendación de pooler por `NullPool`.

---

## 🛠️ Notas de Actualización y Migraciones Alembic

- **Sin migraciones nuevas:** el esquema permanece en `0007_add_provider_health_table (head)`.
- **Sin nuevas variables de entorno:** compatibilidad 100% con `.env` y Vercel.

---

## ✅ Verificación

- **CI en PR #203–#206:** `Tests/pytest` (Python 3.12), `Vercel` y `Vercel Preview Comments` en verde.
- **Suite de pruebas (`docs/release-v4.2.3`):** `venv/bin/pytest -q` → **440 passed** (0 fallos, 0 regresiones).
- **Configuración Compose:** `docker compose config -q` → **OK**.

---

*DolarTracker - Monitorizando la economía con precisión y elegancia.*
