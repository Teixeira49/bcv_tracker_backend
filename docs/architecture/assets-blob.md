# Alojamiento de Assets Públicos en Vercel Blob (`#75`)

## Proveedor y arquitectura

- **Proveedor:** Vercel Blob (plan Hobby, tienda pública `dolartracker-assets`, región `IAD1`).
- **Dominio público base:** `https://4iub0o3ebxt9o3ac.public.blob.vercel-storage.com`
- **Desacoplamiento:** la API **no** depende del SDK de Vercel Blob en tiempo de ejecución ni requiere `BLOB_READ_WRITE_TOKEN` en producción. Las URLs públicas finales se almacenan directamente en PostgreSQL:
  - `platforms.logo_url` → expuesto en la API como `platform_img`
  - `currency_types.icon_url` → expuesto en la API como `currency_icon`
  - `countries.flag_url` → expuesto en la API como `country_flag`

## Estructura de carpetas y convención de nombres

| Carpeta | Contenido | Formato estándar | Mapeo en BD |
|---|---|---|---|
| `platforms/` | `bcv.png`, `yadio.png`, `binance.png`, `bybit.png`, `okx.png`, `bitget.png`, `airtm.png`, `dolarapi.png`, `exchange-monitor.png` | PNG `RGBA` `256×256` optimizado | `platforms.logo_url` |
| `currencies/` | `ves.png`, `usd.png`, `eur.png`, `cny.png`, `try.png`, `rub.png`, `btc.png`, `usdt.png`, `usdc.png` | PNG `RGBA` `256×256` circular (medallón a color con símbolo blanco) | `currency_types.icon_url` |
| `countries/` | `ve.svg` | SVG vectorial | `countries.flag_url` |

> Los assets propios de branding del backend (`logo_center.svg`, `favicon.ico`, `favicon.png`, `apple-touch-icon.png`) permanecen en `static/` servidos directamente por Vercel.

## Cómo subir o actualizar un asset

1. Prepara el icono respetando el formato estándar (`256×256` PNG `RGBA` o SVG limpio) y el nombre exacto `<slug>.png` / `<code>.png` / `<iso2>.svg`.
2. Entra en **Vercel Dashboard → Storage → `dolartracker-assets` → Manage Blobs**.
3. Abre la carpeta correspondiente (`platforms/`, `currencies/` o `countries/`), reemplaza el archivo manteniendo el mismo nombre (sin sufijos aleatorios) y verifica que responda `200 OK` en incógnito.
4. Si se agrega una nueva plataforma, moneda o país:
   - Sube el asset al bucket.
   - Actualiza `Constants.ASSETS_BASE_URL` / `CURRENCY_ICON_URLS` / `COUNTRY_FLAG_URLS` / `*_LOGO_URL` en `api/utils/constants/constants.py`.
   - Crea una migración Alembic (o `UPDATE` controlado) para persistir la URL en la tabla correspondiente.

## Portabilidad (ej. Cloudflare R2 / S3)

Si en el futuro otro proyecto en la cuenta Hobby de Vercel compite por la cuota de Blob:
1. Sube exactamente la misma estructura `platforms/`, `currencies/` y `countries/` al nuevo bucket público (ej. Cloudflare R2).
2. Actualiza `Constants.ASSETS_BASE_URL`.
3. Ejecuta un `UPDATE` en `platforms`, `currency_types` y `countries` reemplazando el host antiguo por el nuevo, sin cambiar lógica de negocio ni contratos del frontend.
