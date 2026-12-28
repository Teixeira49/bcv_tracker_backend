# Release Notes - v3.2.0 🤖
**DolarTracker Backend: The Operations, Alerts & Telegram Bot Update**
*Fecha de lanzamiento: 27 de Diciembre de 2026*

---

## 💎 Visión General

La versión **3.2.0** lleva la operación de **DolarTracker** a producción autónoma y observable: sustituye el cron de GitHub Actions por **Upstash QStash** con verificación criptográfica de firmas, introduce una tabla de configuraciones dinámicas (`app_settings`) protegida por autenticación de administrador, habilita un **sistema extensible de alertas en vivo** (correo vía **Resend** y mensajes en vivo por **Telegram**) y entrega el **bot interactivo de Telegram** completo para consultar las tasas desde el chat.

Además, endurece el ciclo de actualización masiva (`update-currencies`) devolviendo `207 Multi-Status` cuando alguna fuente externa falla sin descartar las fuentes que sí respondieron, y mejora la identidad visual estática y la tolerancia de parsing en fuentes clave.

---

## ✨ Registro de Cambios

### 🤖 Bot de Telegram e Interactividad (#76, #77, #78, #135)
- **Infraestructura base (`POST /telegram/webhook`):** validación *fail-closed* de `X-Telegram-Bot-Api-Secret-Token` mediante `hmac.compare_digest` y cliente HTTP propio (`TelegramBotClient`) sobre `httpx` sin exposición del token en logs.
- **Comandos de consulta y guía:** `/tasas`, `/dolar`, `/mercado <nombre>`, `/help` y `/start` conectados a `DollarService.read_from_selection` (lectura rápida desde BD por defecto para evitar rate-limits en fuentes externas) y fallback amigable ante comandos desconocidos o texto libre.
- **Experiencia interactiva y formato:** mensajes en HTML con branding de **DolarTracker**, teclados inline para elegir mercados o vistas (`editMessageText` + `answerCallbackQuery`), lista blanca estricta en `handle_callback` y paginación por plataforma.
- **Automatización CLI:** `scripts/register_telegram_webhook.py` con soporte `--dry-run`, `--info`, `--delete`, `--commands`, sincronización de `setMyCommands` y `DEFAULT_ALLOWED_UPDATES = ["message", "callback_query"]`.

### 🚨 Alertas en Vivo y Configuraciones Dinámicas (#111, #112, #113, #114, #122)
- **Tabla `app_settings` + migración Alembic `0003_add_app_settings_table`:** almacenamiento JSON por tópico (`enabled`, `config`, `description`) y servicio `settings_service` con lectura *fail-safe*.
- **API administrativa (`/api/v1/admin/settings`):** CRUD protegido por `verify_write_access` (`UPDATE_API_KEY` o firma QStash) y rate limiting.
- **Canales extensibles (`AlertDispatcher`):**
  - `ResendEmailAlertChannel` (`alerts.email`): envío HTML vía Resend API con remitente configurable y ventana anti-spam por tópico/evento.
  - `TelegramAlertChannel` (`alerts.telegram`): envío de alertas en vivo en HTML escapado y truncamiento seguro (`<= 4000` chars).
- **Captura genérica:** `AlertLoggingHandler` conectado al logger raíz `dolartracker` (con protección anti-recursión) y notificaciones automáticas ante `HTTPException` 5xx y respuestas parciales `207`.

### ⏱️ Cron Serverless y Resiliencia Operativa (#107, PRs #104, #105, #118)
- **Migración a Upstash QStash:** verificación de firma `Upstash-Signature` (con alternativa `Bearer UPDATE_API_KEY`) en `PUT /api/v1/venezuela/update-currencies`, script idempotente `scripts/sync_qstash_schedules.py` en `America/Caracas` y eliminación de `.github/workflows/main.yml`.
- **Actualizaciones parciales `207 Multi-Status`:** reintento por fuente en `update-currencies`, retorno de mercados exitosos/fallidos y sanitización de errores internos.
- **Endurecimiento y fixes:** rechazo de tasas no finitas (`NaN`/`Inf`), omisión de reintentos ante timeout, matching case-insensitive de `ves/usd` en Airtm, soporte de separadores de miles en `formatCuValue` y eliminación del catch-all rewrite en `vercel.json`.

### 🎨 UI y Recursos Estáticos (#5, PR #110)
- Reemplazo del favicon borroso por ICO multi-resolución y PNGs retina (`favicon.ico`, `favicon.png`, `apple-touch-icon.png`) con encabezado `Cache-Control`.

---

## ✅ Verificación

Suite completa ejecutada sobre la rama `docs/release-v3.2.0` (`origin/main` + docs/version de v3.2.0):

- `./venv/bin/pytest -q` → **257 passed, 8 warnings** (incluyendo cobertura de QStash auth, `207` parcial, `app_settings`, `AlertDispatcher`, `ResendEmailAlertChannel`, `TelegramAlertChannel`, webhook, comandos y callbacks interactivos).

---

## 🚀 Próximos Pasos

- Implementar la skill `.agents/skills/release-manager/SKILL.md` (#153) para estandarizar futuros releases, tags y actualización obligatoria del `CHANGELOG.md`.
- Promover hacia `main` las optimizaciones pendientes en `development` (caché TTL en vivo, pool serverless `NullPool`, aislamiento TLS del BCV, rate-limit/OpenAPI y CORS).

---

*DolarTracker - Monitorizando la economía con precisión y elegancia.*
