<div align="center"> <img alt="image" src="https://github.com/user-attachments/assets/4654c3d3-ec12-444f-a793-928a57611417" /> </div>

# BCV Tracker Backend (DolarTracker) 🚀

Este proyecto es el motor (Backend) de la aplicación **BCV Tracker**, diseñado para centralizar y monitorear las tasas de cambio de divisas en Venezuela. El sistema obtiene información en tiempo real de fuentes oficiales y alternativas para ofrecer datos precisos sobre el mercado cambiario.

## 📝 De que va el proyecto

El **BCV Tracker Backend** es una API RESTful desarrollada con **FastAPI** que automatiza la recolección de datos de diversas plataformas financieras. Su objetivo principal es proveer una fuente confiable de información sobre el valor del dólar y otras monedas (Euro, Bitcoin, Tether) frente al Bolívar (VES), permitiendo tanto consultas en vivo como el almacenamiento de históricos en una base de datos.

## ✨ Features del Proyecto

- **Monitoreo Multi-fuente (9 proveedores)**: Obtiene tasas de:
  - **BCV (Banco Central de Venezuela)**: Raspado (scraping) directo del sitio oficial.
  - **Yadio.io**: Tasas de mercado paralelo y criptomonedas.
  - **Binance P2P**: Tasas de compra y venta (y promedio) para USDT y USDC.
  - **Bybit P2P**: Tasas de compra y venta (y promedio) para USDT y USDC (con degradación elegante por par).
  - **OKX P2P**: Tasas de compra y venta (y promedio) para USDT y USDC.
  - **Bitget P2P**: Tasas de compra y venta (y promedio) para USDT y USDC.
  - **Airtm**: Tasas de compra y venta (y promedio) del dólar (USD/VES).
  - **DolarAPI**: Agregador del dólar oficial y paralelo (USD/VES).
  - **Exchange Monitor**: Agregador de mercados. Como el sitio renderiza las tasas por JavaScript, se resuelve con un scraping híbrido (token CSRF del HTML + endpoint de datos JSON); se expone su valor propio, el promedio estimado y los mercados que reporta.
- **Procesamiento Concurrente**: Utiliza `asyncio` y `httpx` para realizar múltiples peticiones en paralelo, garantizando tiempos de respuesta ultrarrápidos.
- **Persistencia de Datos e Histórico**: Integración con PostgreSQL (via SQLAlchemy) con doble modelo: tabla `currencies` como snapshot vigente de lectura rápida y tabla append-only `currency_history` para la serie temporal completa (calculando variaciones ROC - Rate of Change y consultable vía `GET /api/v1/venezuela/history` con filtros y paginación).
- **Cálculos Inteligentes**: Generación de promedios para el mercado de Binance P2P.
- **Preparado para Cloud**: Configuración lista para desplegar en **Vercel** y soporte para **Docker**.
- **Manejo de Errores Robusto**: Sistema de recuperación ante fallos en la inicialización y trazabilidad de errores.

## 🏗️ Arquitectura del Proyecto

El proyecto adopta **Arquitectura por Capas Técnicas (Layered Architecture)** con dirección estricta de dependencias (ver [`docs/architecture/layered-architecture.md`](docs/architecture/layered-architecture.md) y la estrategia de versionado en [`docs/architecture/api-versioning.md`](docs/architecture/api-versioning.md)):

- **`api/router/`**: Dueño del versionado de la API (`v1.py`, futuro `v2.py`).
- **`api/controller/`**: Capa de presentación HTTP delgada (`APIRouter`, cero lógica de negocio). El dominio Venezuela se divide en sub-routers bajo `api/controller/venezuela/` (`live.py`, `sync.py`, `history.py`, `responses.py`).
- **`api/services/`**: Lógica de negocio y orquestación (`dollar_services.py`, `provider_health_service.py`, `settings_service.py`).
- **`api/providers/`**: Adaptadores de las 9 fuentes externas bajo `BaseRateProvider` y `ProviderRegistry`, autocontenidos (resuelven sus propias URLs desde `get_settings()`).
- **`api/db/`**: Infraestructura de persistencia (`session.py`, `seed.py`) y repositorios concretos SQLAlchemy (`repositories/currency_repository.py`, `repositories/provider_health_repository.py`).
- **`api/models/`**: Únicamente modelos ORM de SQLAlchemy (`bd_currency.py`, `bd_provider_health.py`, `bd_setting.py`).
- **`api/schemas/`**: Únicamente contratos Pydantic/DTOs (`schemas.py`, `setting_schemas.py`, `market_request.py`).
- **`api/core/`**: Infraestructura transversal (`dependencies.py` como Composition Root, `config/`, `client/`, `cache/`, `alerts/`, `telegram/`, `auth/`, `errors/`, `logging/`, `middleware/`, `response/`).
- **`api/openapi/` y `api/utils/`**: Temas Swagger/ReDoc, constantes centralizadas, helpers puros y plantillas HTML.

### Diagrama de Arquitectura

```mermaid
flowchart TD
    Client(["App Mobile / Cliente / QStash"]) --> Main["api/main.py + Composition Root (api/core/dependencies.py)"]
    Main --> RouterV1["api/router/v1.py (/api/v1)"]
    Main --> Docs["docs_controller.py (/docs, /redoc)"]
    Main --> Health["health_controller.py (/health, /health/ready, /health/providers)"]
    Main --> Telegram["telegram_controller.py (/telegram/webhook)"]

    RouterV1 --> Venezuela["api/controller/venezuela/ (live, sync, history)"]
    RouterV1 --> SettingsCtrl["settings_controller.py"]
    RouterV1 --> AlertsCtrl["alerts_controller.py"]

    Venezuela --> DollarService["api/services/dollar_services.py"]
    Health --> HealthService["api/services/provider_health_service.py"]
    SettingsCtrl --> SettingsService["api/services/settings_service.py"]

    DollarService --> Providers["api/providers/ (BCV, Yadio, Binance, Bybit, OKX, Bitget, Airtm, DolarAPI, Exchange Monitor)"]
    DollarService --> CurrencyRepo["api/db/repositories/currency_repository.py"]
    HealthService --> HealthRepo["api/db/repositories/provider_health_repository.py"]
    SettingsService --> Session["api/db/session.py"]
    CurrencyRepo --> Session
    HealthRepo --> Session
    Session --> Postgres[("PostgreSQL (Neon)")]
```

### Diagrama del Stack Tecnológico

<p align="center">
  <img src="docs/assets/tech-stack.svg" alt="DolarTracker Tech Stack" width="100%" />
</p>

## 📦 Dependencias Requeridas

Las principales librerías utilizadas en este proyecto son:

- **FastAPI**: Framework web moderno y rápido.
- **Uvicorn**: Servidor ASGI de alto rendimiento.
- **BeautifulSoup4**: Para el raspado de la web del BCV.
- **SQLAlchemy & Alembic**: Para la gestión de la base de datos y migraciones.
- **HTTPX**: Cliente HTTP asíncrono.
- **PostgreSQL**: Motor de base de datos preferido.
- **Python-dotenv**: Gestión de variables de entorno.

## 🚀 Instalación y Despliegue

### Requisitos Previos
- Python 3.10 o superior (CI y Docker usan Python 3.12).
- Una instancia de PostgreSQL.

### Instalación Local
1. **Clonar el repositorio**:
   ```bash
   git clone https://github.com/Teixeira49/bcv_tracker_backend.git
   cd bcv_tracker_backend
   ```

2. **Crear el entorno virtual**:
   ```bash
   python -m venv venv
   ```

3. **Activar el entorno e instalar dependencias**:
   ```bash
   source venv/bin/activate  # En Windows: venv\Scripts\activate
   pip install -r requirements.txt
   ```

4. **Configurar variables de entorno**:
   Copia la plantilla `.env.example` a `.env` y rellena los valores. La app valida **todas** las variables requeridas al arrancar; si falta alguna, aborta con un mensaje que nombra la variable faltante.
   ```bash
   cp .env.example .env
   ```
   ```env
   # Base de datos (PostgreSQL)
   DATABASE_URL=postgresql://usuario:password@localhost:5432/nombre_db

   # Fuentes de datos externas (deben incluir el esquema http:// o https://)
   OFFICIAL_MARKET_DATA_PROVIDER_URL=https://official-provider.example.com
   MARKET_DATA_PROVIDER_A_URL=https://provider-a.example.com
   MARKET_DATA_PROVIDER_B_URL=https://provider-b.example.com
   MARKET_DATA_PROVIDER_C_URL=https://provider-c.example.com
   MARKET_DATA_PROVIDER_D_URL=https://provider-d.example.com
   MARKET_DATA_PROVIDER_E_URL=https://provider-e.example.com
   MARKET_DATA_PROVIDER_F_URL=https://provider-f.example.com
   MARKET_DATA_PROVIDER_G_URL=https://provider-g.example.com
   MARKET_DATA_PROVIDER_H_URL=https://provider-h.example.com
   ```
   > Las URLs mostradas son **placeholders**. Coloca las URLs reales de los proveedores solo en tu `.env` local y en las variables del entorno de despliegue (Vercel), nunca en archivos versionados. El `.env` está en `.gitignore` y nunca se versiona (sí se versiona `.env.example`).

   Variables **opcionales** de arranque (autenticación de escritura, cron con Upstash QStash, entorno/debug y logging):
   ```env
   # Nivel de logging: DEBUG, INFO, WARNING, ERROR o CRITICAL (INFO por defecto).
   LOG_LEVEL=INFO

   # Formato de logs (OPCIONAL): json | text. Por defecto 'text' en debug y 'json' en producción.
   # LOG_FORMAT=json

   # Entorno y depuración (OPCIONALES). Si APP_DEBUG=true o ENV=development|dev|local,
   # se exponen diagnósticos de fallo de importación (/__import_error) y se habilita
   # init_db() en el lifespan. En producción déjalos omitidos o false/production.
   # ENV=production
   # APP_DEBUG=false

   # Fuerza Base.metadata.create_all() en el lifespan (OPCIONAL, false por defecto).
   # En SQLite o debug se ejecuta automáticamente; en PostgreSQL productivo se omite.
   # RUN_INIT_DB_ON_STARTUP=false

   # Orígenes permitidos para CORS (opcional, separados por comas). Si se omite,
   # se permiten orígenes locales: http://localhost:3000, http://localhost:5173,
   # http://127.0.0.1:3000 y http://127.0.0.1:5173. En Vercel (Production/Preview)
   # configura el dominio real del frontend.
   # CORS_ORIGINS=https://app.example.com,http://localhost:3000

   # Claves de firma de Upstash QStash para verificar `Upstash-Signature` en
   # PUT /api/v1/venezuela/update-currencies (opcionales en local; requeridas en
   # Vercel Preview y Production para que QStash pueda ejecutar el cron).
   # QSTASH_CURRENT_SIGNING_KEY=sig_current_placeholder
   # QSTASH_NEXT_SIGNING_KEY=sig_next_placeholder

   # API key opcional para disparar PUT /api/v1/venezuela/update-currencies
   # manualmente vía Authorization: Bearer <UPDATE_API_KEY>.
   # UPDATE_API_KEY=your-secret-api-key-placeholder

   # Upstash QStash para despacho asíncrono de alertas (/api/v1/internal/alerts/dispatch)
   # y para scripts/sync_qstash_schedules.py (opcionales en local; con fallback directo):
   # QSTASH_URL=https://qstash.upstash.io
   # QSTASH_TOKEN=qstash_token_placeholder
   # BACKEND_BASE_URL=https://tu-backend.vercel.app
   # QSTASH_PUBLISH_TIMEOUT_SECONDS=2.0
   # ALERT_DELIVERY_TIMEOUT_SECONDS=10.0

   # Alertas de error por correo vía Resend (opcionales en local):
   # RESEND_API_KEY=re_placeholder_api_key
   # ALERT_EMAIL_FROM=DolarTracker Alerts <onboarding@resend.dev>

   # Bot de Telegram (opcionales en local; requeridas para webhook y alertas Telegram):
   # TELEGRAM_BOT_TOKEN=123456:telegram_bot_token_placeholder
   # TELEGRAM_WEBHOOK_SECRET=telegram_webhook_secret_placeholder

   # Proxy HTTP opcional exclusivo para scrapers HTML (BCV y Exchange Monitor; #53).
   # Compatible con cualquier proxy HTTP estándar (ej. Webshare.io Free Tier: 1 GB/mes sin tarjeta).
   # Kill-switch instantáneo: déjalo en false para desactivar por completo.
   # SCRAPING_PROXY_ENABLED=false
   # SCRAPING_PROXY_URL=http://usuario:password@proxy.example.com:80
   # SCRAPING_PROXY_MODE=fallback  # fallback (directo primero) | always (siempre proxy)
   ```
   > Si despliegas en Vercel, configura `QSTASH_CURRENT_SIGNING_KEY`, `QSTASH_NEXT_SIGNING_KEY` (y `UPDATE_API_KEY` si quieres disparos manuales) tanto en **Production** como en **Preview** para habilitar `PUT /api/v1/venezuela/update-currencies`.
   >
   > **Pool de conexiones en Vercel (serverless):** para PostgreSQL, `build_engine()` en `api/db/session.py` configura `pool_pre_ping=True` y `NullPool` (evita conexiones muertas entre invocaciones congeladas y *cold starts*). En Neon u otro proveedor gestionado, usa la cadena de conexión con pooler (`-pooler` / PgBouncer) en `DATABASE_URL`. *(En SQLite en memoria usado por los tests locales se conserva el pool por defecto con `pool_pre_ping=True`.)*

5. **Inicializar / migrar el esquema**:

   El esquema se gestiona con **Alembic**. La configuración vive en `alembic.ini` y las migraciones en `migrations/` (`migrations/versions/` parte de `0001_initial_schema` hasta `0004_normalize_schema_and_market_type` —catálogos normalizados `currency_types`, `countries`, `platforms` y snapshot vigente `currencies`—, `0005_add_currency_history_table` para la serie temporal append-only `currency_history`, `0006_update_blob_asset_urls` para assets públicos en Vercel Blob y `0007_add_provider_health_table` para el estado persistente de salud y cooldown por proveedor). Alembic toma la URL de la BD de la variable de entorno `DATABASE_URL` (la misma que usa la app; no se hardcodea en `alembic.ini`).

   **Modelo de datos e histórico (`GET /api/v1/venezuela/history`):**
   - `currencies` mantiene el **último snapshot** vigente por `(country_code, currency_id, platform_id, variant, market_type)` para lecturas rápidas.
   - `currency_history` registra de forma **append-only** cada actualización persistida con su `change` (ROC), `source_date` y `recorded_at` (`America/Caracas`).
   - `GET /api/v1/venezuela/history` expone la serie temporal paginada (`page`, `size`, `meta: PaginationMeta`) con filtros por `code`, `platform` (slug o nombre), `variant`, `market_type` y rango `[start_date, end_date]`.

   Para crear/actualizar el esquema en tu base de datos:
   ```bash
   alembic upgrade head
   ```

   Al modificar los modelos (`api/models/`), genera una nueva migración:
   ```bash
   alembic revision --autogenerate -m "descripción del cambio"
   alembic upgrade head
   ```

   > Además, al **arrancar** la app (`lifespan` de `api/main.py`) se ejecuta `init_db()` una sola vez: un `create_all` idempotente que garantiza que las tablas existan en entornos efímeros (serverless / cold start). No sustituye a las migraciones —Alembic es la fuente de verdad del esquema versionado—, solo evita que un cold start sin `alembic upgrade head` previo deje la app sin tablas.
   >
   > 📋 Las convenciones completas para **crear y ejecutar migraciones** (nomenclatura, qué está y qué no permitido, orden de ejecución, verificación) están en la regla [`.agents/rules/alembic-migrations.md`](.agents/rules/alembic-migrations.md).

6. **Iniciar el servidor**:
   ```bash
   uvicorn api.main:app --reload
   ```

### Despliegue con Docker

El proyecto incluye un `Dockerfile` y un `docker-compose.yml` para levantar un entorno reproducible (API + migraciones Alembic + PostgreSQL) sin instalar Python ni una base de datos en tu máquina.

1. **Prepara las variables de entorno**:
   ```bash
   cp .env.example .env
   ```
   Rellena las variables requeridas (`OFFICIAL_MARKET_DATA_PROVIDER_URL`, `MARKET_DATA_PROVIDER_*_URL`, etc.; ver `.env.example` para `ENV`, `LOG_LEVEL`, `LOG_FORMAT`, `CORS_ORIGINS`, `UPDATE_API_KEY`, `QSTASH_*`, `RESEND_API_KEY`, `TELEGRAM_*` y `SCRAPING_PROXY_*`). **No** hace falta que ajustes `DATABASE_URL`: `docker-compose.yml` la sobreescribe para apuntar al servicio `db` (credenciales configurables con `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB`). Por defecto el compose establece `ENV=development` (logs en texto, sobreescribible vía entorno o `.env`).

2. **Levanta la base de datos, migraciones y la app**:
   ```bash
   docker compose up --build
   ```
   Alembic es la única fuente de verdad del esquema en PostgreSQL (`init_db()` **no** se ejecuta en producción). El servicio one-shot `migrate` corre automáticamente `alembic upgrade head` en cuanto `db` está `healthy`, y `app` inicia únicamente cuando las migraciones completan con éxito. La API queda disponible en `http://localhost:8000` (Swagger en `/docs`, ReDoc en `/redoc`, healthcheck en `/health`) y PostgreSQL en `localhost:5432`.

3. **Solo la imagen de la app** (despliegue standalone con tu propia base de datos): construye la imagen, ejecuta las migraciones de forma explícita y luego arranca el contenedor:
   ```bash
   docker build -t dolartracker .
   docker run --rm --env-file .env dolartracker alembic upgrade head
   docker run --env-file .env -p 8000:8000 dolartracker
   ```
   > - **Puerto dinámico (`PORT`):** tanto el `CMD` (`exec uvicorn ... --port ${PORT:-8000} --proxy-headers`) como el `HEALTHCHECK` respetan la variable `PORT` que inyectan plataformas PaaS (Render, Railway, Cloud Run, Fly.io, etc.). Se mantiene un único worker por defecto porque `TTLCache` y `SlidingWindowRateLimiter` viven en memoria por proceso.
   > - **Pooler de conexiones:** en PostgreSQL, `api/db/session.py` usa `NullPool` (pensado para entornos serverless). Si despliegas en un contenedor de larga duración contra PostgreSQL gestionado (p. ej. Neon), apunta `DATABASE_URL` al endpoint con pooler (`-pooler` / PgBouncer).

### Despliegue en Vercel
Este proyecto está configurado para Vercel. Solo necesitas conectar tu repositorio a Vercel y se detectará automáticamente el archivo `vercel.json` y la aplicación en `api/main.py`.

## 🤖 Tooling Agéntico

Este repositorio incluye convenciones y capacidades versionadas para desarrollo asistido por IA (skills, rules y roles) en `.agents/`, más la config compartida en `.claude/pr-config.json` y el lockfile `skills-lock.json`. Al clonar, todo el equipo dispone de las mismas reglas sin configuración extra. Consulta el detalle en [CONTRIBUTING.md → Tooling Agéntico](CONTRIBUTING.md#-tooling-agéntico-agents-y-claude).

## 📱 Aplicación Front-end (Mobile)

Este backend alimenta la siguiente aplicación móvil:
👉 [BCV Tracker App (Mobile Front)](https://github.com/Teixeira49/bcv_tracker_app.git)
