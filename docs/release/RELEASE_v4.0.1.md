# Release Notes - v4.0.1 🛠️
**DolarTracker Backend: The Post-Release Fixes & Hardening Patch**
*Fecha de lanzamiento: 28 de Diciembre de 2026*

---

## 💎 Visión General

La versión **4.0.1** es un release de mantenimiento (`PATCH`) sobre `v4.0.0` que corrige el límite de longitud de `alembic_version.version_num` al migrar `0004` en PostgreSQL (Neon), expone el `id` real de base de datos en los endpoints de lectura de monedas guardadas y protege el probe de readiness `GET /health/ready` con autenticación y rate-limiting para evitar abuso de CU-hours y exposición del estado interno de la BD.

---

## ✨ Registro de Cambios

### 🗄️ Migraciones Alembic en PostgreSQL (`4f95306`)
- **`migrations/versions/0004_normalize_schema_and_market_type.py`:** al inicio de `upgrade()`, cuando el dialecto es `postgresql`, se ejecuta `ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)` antes de actualizar la revisión. Esto evita el error `StringDataRightTruncation` provocado porque el ID `0004_normalize_schema_and_market_type` mide 37 caracteres frente al límite por defecto `VARCHAR(32)` de Alembic.

### 🐛 API y Serialización (#156, PR #158)
- **`Currency.to_dict()` (`api/models/bd_currency.py`, `9785c96`):** añadido `"id": self.id` para que los endpoints que consultan la base de datos (`POST /api/v1/venezuela/saved-currencies`, etc.) retornen la clave primaria real entera sin queries adicionales (0 ms de overhead).
- Los endpoints en vivo (sin consulta a BD) mantienen `id: null`.
- Cobertura añadida en `tests/test_currency_id_serialization.py`.

### 🔒 Seguridad Operativa (#157, PR #158)
- **`GET /health/ready` (`api/controller/health_controller.py`, `ff9ece2`):** protegido con `enforce_write_rate_limit` y `verify_write_access` (`Upstash-Signature` o `Authorization: Bearer <UPDATE_API_KEY>`), documentando respuestas `401` y `429` en OpenAPI y añadiéndolo al guardrail `tests/test_write_protection_guardrail.py`.
- **`GET /health`:** permanece público como liveness ligero en memoria sin tocar la base de datos (ideal para monitores externos de uptime sin impedir el *auto-suspend* de Neon).
- Tests actualizados en `tests/test_health_ready.py` con `@pytest.mark.auth_enforced`.

---

## ✅ Verificación

Suite completa ejecutada sobre la rama `docs/release-v4.0.1` (`origin/main` + bump de `Constants.VERSION = "4.0.1"`):

- `venv/bin/pytest -q` → **400 passed in 5.38s** (0 fallos, 0 regresiones).

Además, los fixes `#156` y `#157` fueron validados manualmente E2E contra `uvicorn` + SQLite migrada (`0001` → `0005`) y `curl`:
- `GET /health` → `200 OK` (público)
- `GET /health/ready` sin auth / Bearer inválido → `401 Unauthorized`
- `GET /health/ready` con Bearer válido → `200 OK`
- Ráfaga > 10 peticiones a `GET /health/ready` → `429 Too Many Requests` (`retry-after: 60`)
- `POST /api/v1/venezuela/saved-currencies` → `200 OK` retornando `id` entero real (`1`, `2`)

---

*DolarTracker - Monitorizando la economía con precisión y elegancia.*
