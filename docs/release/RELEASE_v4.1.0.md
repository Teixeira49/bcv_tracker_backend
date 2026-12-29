# Release Notes - v4.1.0 🎨
**DolarTracker Backend: The Vercel Blob Assets & Live Icons Update**
*Fecha de lanzamiento: 28 de Diciembre de 2026*

---

## 💎 Visión General

La versión **4.1.0** completa la independencia de assets gráficos de **DolarTracker** migrando todos los logos de plataformas, iconos de monedas, bandera de Venezuela e iconos bancarios a **Vercel Blob** (`dolartracker-assets`, región `IAD1`) —manteniendo la API 100% desacoplada del SDK en tiempo de ejecución—, incorpora los nuevos campos retrocompatibles `currency_icon` y `country_flag` en `/api/v1`, mapea en memoria los iconos en vivo de **Exchange Monitor** (incluyendo los 8 bancos venezolanos y Monitor Dólar) y corrige la prioridad de favicon de alta resolución en todas las vistas HTML.

---

## ✨ Registro de Cambios

### 🖼️ Alojamiento de Assets en Vercel Blob (#75, PR #160)
- **Tienda pública `dolartracker-assets`** (`https://4iub0o3ebxt9o3ac.public.blob.vercel-storage.com`):
  - `platforms/`: 9 logos uniformes `256×256` PNG `RGBA` (`bcv`, `yadio`, `binance`, `bybit`, `okx`, `bitget`, `airtm`, `dolarapi`, `exchange-monitor`) más `monitor-dolar.png`.
  - `currencies/`: 9 medallones circulares `256×256` PNG `RGBA` (`ves`, `usd`, `eur`, `cny`, `try`, `rub`, `btc`, `usdt`, `usdc`).
  - `countries/`: `ve.svg` vectorial.
  - `banks/`: 8 iconos cuadrados `256×256` PNG `RGBA` (`bank-bancaribe`, `bank-exterior`, `bank-mercantil`, `bank-provincial`, `bank-banesco`, `bank-bnc`, `bank-bvc`, `bank-instituciones`).
- **Eliminación de URLs heredadas de terceros:** `api/utils/constants/constants.py` reemplaza todas las `*_LOGO_URL` externas por `ASSETS_BASE_URL` (conservando las antiguas únicamente en `downgrade()` de la migración `0006` para reversibilidad).
- **API retrocompatible (`api/models/bd_currency.py`, `api/models/schemas.py`):** añadidos los campos opcionales `currency_icon` y `country_flag` junto a `platform_img` en `CurrencySchema`, `CurrencyHistorySchema`, `Currency.to_dict()` y `CurrencyHistory.to_dict()` (0 queries adicionales).
- **Seeds y migración (`api/services/bd_service.py`, `0006_update_blob_asset_urls`):** actualiza `platforms.logo_url`, `currency_types.icon_url` y `countries.flag_url`.
- **Documentación y tests:** añadidos `docs/architecture/assets-blob.md` y `tests/test_blob_asset_urls.py`.

### 🏦 Iconos en Vivo para Exchange Monitor (#161, PR #164)
- **`Constants.EXCHANGE_MONITOR_LIVE_ICON_URLS` + `ExchangeMonitorProvider.build_currency()`:** mapeo en memoria de `currency_icon` para las 12 entradas adicionales en vivo (`bcv`, `binance`, `yadio`, `md` y los 8 bancos venezolanos) en `GET /api/v1/venezuela/exchange-monitor` y `GET /api/v1/venezuela/all-currencies`.
- **Sin impacto en BD:** `_transient_currency_icon` en `Currency` opera únicamente en memoria; `fetch_raw()` continúa persistiendo únicamente `ve-em` y `ve-average` como `USD`.
- Cobertura añadida en `tests/test_exchange_monitor.py`.

### 🐛 Favicon de Alta Resolución en Vistas HTML (PR #164)
- **`api/utils/html/head_links.py` y `api/openapi/swagger_theme.py`:** `/favicon.ico?v=2` pasa primero como fallback y `/favicon.png?v=2` (`192×192`) después (con `/apple-touch-icon.png?v=2`), asegurando que Chromium y Safari prioricen el icono nítido en `/`, `/docs`, `/redoc` y `/health/ui`.
- Guardrail añadido en `tests/test_favicon.py`.

---

## 🛠️ Notas de Actualización y Migraciones Alembic

- **Migración `0006_update_blob_asset_urls`** (`down_revision = "0005_add_currency_history_table"`): ya fue ejecutada y verificada en Neon (`0006_update_blob_asset_urls (head)`).
- **Variables de entorno:** no se requieren nuevas variables en producción (`BLOB_READ_WRITE_TOKEN` no es necesario en runtime).

---

## ✅ Verificación

- **Assets en Vercel Blob:** 28/28 URLs públicas verificadas con `curl` → **`200 OK`** (`10 platforms/*.png` + `9 currencies/*.png` + `1 countries/ve.svg` + `8 banks/*.png`).
- **Suite de pruebas (`docs/release-v4.1.0`):** `venv/bin/pytest -q` → **405 passed in 6.32s** (0 fallos, 0 regresiones).

---

*DolarTracker - Monitorizando la economía con precisión y elegancia.*
