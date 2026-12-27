# Bot de Telegram (Infraestructura base — Webhook)

> Issue #76. Base técnica del bot de Telegram sobre FastAPI + Vercel Serverless
> usando **webhooks** y llamadas directas a la Bot API vía `httpx` (sin
> dependencias adicionales).

## Arquitectura

- **Modo elegido:** Webhook (`POST /telegram/webhook`) en lugar de *long-polling*,
  porque Vercel es serverless y no mantiene procesos en bucle infinito.
- **Cliente HTTP (`api/core/telegram/client.py`):** `TelegramBotClient` usa
  `httpx.AsyncClient` contra `https://api.telegram.org/bot<TOKEN>/<method>`.
  Nunca registra el token ni la URL completa en los logs.
- **Seguridad (*fail-closed*):** `verify_telegram_webhook_secret` exige el header
  `X-Telegram-Bot-Api-Secret-Token` y lo compara en tiempo constante
  (`hmac.compare_digest`) contra `TELEGRAM_WEBHOOK_SECRET` (responde `401` si
  falta la variable de entorno o el header no coincide).
- **Handler mínimo:** al recibir `/start` (o `/start@NombreDelBot`), responde al
  `message.chat.id` remitente con el mensaje de bienvenida.

## Guía paso a paso

### 1. Crear el bot y generar el secreto

1. Abre `@BotFather` en Telegram, ejecuta `/newbot` y guarda el **token** que te entrega (`TELEGRAM_BOT_TOKEN`).
2. Genera un secreto aleatorio para validar que solo Telegram pueda invocar tu webhook:
   ```bash
   openssl rand -hex 32
   ```
   Guárdalo como `TELEGRAM_WEBHOOK_SECRET`.

### 2. Configurar variables de entorno

Configura en **Vercel** (Production y Preview) y en tu `.env` local si vas a registrar el webhook desde tu máquina:

- `TELEGRAM_BOT_TOKEN`: token entregado por `@BotFather`
- `TELEGRAM_WEBHOOK_SECRET`: secreto aleatorio generado arriba
- `BACKEND_BASE_URL` *(solo para el script de registro)*: URL pública del despliegue en Vercel (sin barra final)

### 3. Registrar el webhook en Telegram

Una vez desplegado `POST /telegram/webhook` en Vercel:

```bash
# Simulación local (sin llamar a Telegram)
python scripts/register_telegram_webhook.py --dry-run

# Registrar el webhook en Telegram
python scripts/register_telegram_webhook.py

# Consultar estado del webhook registrado
python scripts/register_telegram_webhook.py --info

# Eliminar el webhook (si necesitas desactivarlo)
python scripts/register_telegram_webhook.py --delete
```

### 4. Probar el circuito

Abre tu bot en Telegram y envía `/start`. Debe responderte inmediatamente con el mensaje de bienvenida de DolarTracker.
