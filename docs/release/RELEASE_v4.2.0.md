# Release Notes - v4.2.0 🛡️
**DolarTracker Backend: The Observability, Proxy & Protection Update**
*Fecha de lanzamiento: 01 de Enero de 2027*

---

## 💎 Visión General

La versión **4.2.0** refuerza la resiliencia operativa, la observabilidad y la seguridad de despliegue de **DolarTracker**: incorpora un proxy HTTP opcional con *kill-switch* exclusivo para scrapers HTML (validado en producción con Webshare.io Free Tier), elimina el punto ciego de fallos parciales mediante la nueva tabla fija `provider_health` y alertas consolidadas con cooldown persistente en base de datos, expone `GET /health/providers` junto con un botón/comando `/salud` exclusivo para administradores en Telegram, corrige Swagger UI (`/docs`), ReDoc (`/redoc`) y el hardening de Exchange Monitor frente a Cloudflare, y formaliza la protección de la rama `main` tanto en GitHub como en las reglas y skills del repositorio.

---

## ✨ Registro de Cambios

### 🌐 Proxy HTTP Opcional para Scrapers HTML (#53, PR #168)
- **Soporte opt-in agnóstico de proveedor** en `api/core/config/config.py`, `api/core/client/http_client.py` y `api/providers/exchange_monitor.py`:
  - `SCRAPING_PROXY_ENABLED` (default `false`, *kill-switch*).
  - `SCRAPING_PROXY_URL` (formato `http://usuario:password@host:puerto`).
  - `SCRAPING_PROXY_MODE` (`fallback` por defecto | `always`).
- **Alcance acotado:** actúa únicamente en scrapers HTML (BCV y Exchange Monitor), sin enrutar las APIs REST/P2P (Binance, Bybit, OKX, Bitget, Yadio, Airtm, DolarAPI).
- **Verificado en producción:** tráfico real confirmado en Webshare.io Free Tier (`69.76 KB / 1 GB`) con ambos endpoints respondiendo `200 OK`.

### 🩺 Salud Persistente por Proveedor y Alertas Consolidadas (#170, PR #172)
- **Clasificador de errores (`api/services/provider_health_service.py`):** distingue `blocked` (`403`), `rate_limited` (`429`), `geoblocked` (`451`), `provider_down` (`5xx`/conexión), `timeout`, `parse_error`, `empty_data` y `unknown`.
- **Tabla fija `provider_health` (9 filas, migración `0007_add_provider_health_table`):** registra estado, fallos consecutivos, categoría/código HTTP, latencia y cooldown persistente en Neon en un único `UPSERT` por ejecución de `PUT /update-currencies` y `PUT /update-currencies/{market}`, sin escrituras en tráfico público `GET`.
- **Alertas consolidadas e inmunes a cold starts:**
  - Errores duros (`blocked`, `rate_limited`, `geoblocked`, `parse_error`) alertan desde el 1er fallo; errores transitorios (`timeout`, `provider_down`, `empty_data`, `unknown`) alertan tras 2 fallos consecutivos.
  - Cooldown persistido en BD (sobrevive a reciclado serverless de Vercel); un cambio de categoría dentro del cooldown alerta de inmediato.
  - Múltiples fallos en una misma corrida se consolidan en un único mensaje; cuando un proveedor alertado vuelve a `OK`, se emite aviso breve `✅ Recuperado`.
- **Endpoint protegido `GET /health/providers`:** devuelve `overall_status` (`ok` | `degraded` | `down`), `stale` y detalle por proveedor, con `?notify_if_unhealthy=true` para el chequeo diario en Upstash QStash (`23 13 * * *` UTC = 9:23 AM VET).
- Cobertura en `tests/test_provider_health.py`.

### 🤖 Botón y Comando `/salud` Exclusivo de Admin en Telegram (#171, PR #172)
- **`api/core/telegram/admin.py`:** resuelve los `chat_id` administradores desde `app_settings` (`telegram.admins` → fallback a `alerts.telegram.config.chat_id`), cacheado en `TTLCache` durante 15 min (`900s`) y en modo *fail-closed* ante errores de BD.
- **`api/controller/telegram_controller.py` y `api/core/telegram/commands.py`:** propagan `chat_id`, muestran el botón `🩺 Salud proveedores` (`admin:health`) y habilitan `/salud` únicamente para administradores. Los usuarios no autorizados no ven el botón y reciben `FALLBACK_MESSAGE`.
- Cobertura en `tests/test_telegram_admin_health.py`.

### 🐛 Hardening de Exchange Monitor y Fixes de Documentación (#166, #167, PR #172)
- **Exchange Monitor (`ea00ca5`):** actualizados `EM_USER_AGENT` (Chrome/136), `EM_PAGE_ACCEPT` y `EM_ACCEPT_LANGUAGE`, ampliando el fallback de proxy también ante `SourceParsingError` y `SourceEmptyError` (4 casos nuevos en `tests/test_scraping_proxy.py`).
- **Swagger UI (`/docs`, #166):** estilizado `.swagger-ui .scheme-container` (`#0A243A`, bordes `#02466D`, `box-shadow: none`) y contraste legible en `.btn.authorize` sin ocultar el componente ni afectar otros elementos blancos ni ReDoc.
- **ReDoc (`/redoc`, #167):** bundle pinneado a `https://cdn.redoc.ly/redoc/v2.2.0/bundles/redoc.standalone.js` (elimina `/latest/`), reemplazada la clave inválida `colors.tonal` por `colors.tonalOffset: 0.2` + `colors.border`, e inicialización segura con fallback legible hacia `/docs`.
- Cobertura en `tests/test_docs_themes.py`.

### 🔒 Protección de la Rama `main` (#169, PR #172)
- **GitHub Ruleset `Protect main (Production)`:** activo en `main` requiriendo Pull Request, status check obligatorio `pytest`, bloqueo de force pushes y borrado, sin bypass list.
- **Repositorio:** reforzado `.agents/skills/release-manager/SKILL.md` y añadida la regla permanente `.agents/rules/main-branch-protection.md`.

---

## 🛠️ Notas de Actualización y Migraciones Alembic

- **Migración `0007_add_provider_health_table`** (`down_revision = "0006_update_blob_asset_urls"`): ya aplicada y verificada en Neon (`0007_add_provider_health_table (head)`).
- **Schedule diario recomendado en Upstash QStash:**
  - `GET https://bcv-tracker-backend.vercel.app/health/providers?notify_if_unhealthy=true`
  - Cron: `23 13 * * *` (UTC = 9:23 AM hora Venezuela).

---

## ✅ Verificación

- **Migración en Neon:** `venv/bin/alembic upgrade head` → `0007_add_provider_health_table (head)`.
- **CI en PR #168 y PR #172:** `pytest`, `Vercel` y `Vercel Preview Comments` en verde.
- **Suite de pruebas (`docs/release-v4.2.0`):** `venv/bin/pytest -q` → **438 passed** (0 fallos, 0 regresiones).

---

*DolarTracker - Monitorizando la economía con precisión y elegancia.*
