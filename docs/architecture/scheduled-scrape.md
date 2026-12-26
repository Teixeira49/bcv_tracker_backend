# Cron de actualización de fuentes (Scheduled Scrape)

> Issue #107 (reemplaza el enfoque original del issue #72). Cron que refresca en
> BD **todas** las fuentes varias veces al día, llamando a
> `PUT /api/v1/venezuela/update-currencies` con el **Body por mercado** (#71).

## Decisión: Upstash QStash (reemplaza GitHub Actions)

| Criterio | Upstash QStash (actual) | GitHub Actions (obsoleto) |
|---|---|---|
| Puntualidad del cron | Preciso (sin colas de runners) | Retrasos de 1 a 3 horas en repos gratuitos |
| Zona horaria | Nativa en el cron (`CRON_TZ=America/Caracas`) | Solo UTC (requería conversión manual) |
| Reintentos | Automáticos ante fallos (`retries=3`) | Sin reintento automático |
| Seguridad | Firma criptográfica (`Upstash-Signature`) por petición | Secreto estático opcional |
| Neutralidad de hosting | Independiente del hosting | Independiente del hosting |

El workflow `.github/workflows/main.yml` fue eliminado (se conserva únicamente
`.github/workflows/tests.yml` para CI de tests).

### Motivo histórico de la migración

GitHub Actions encola los crons de repositorios gratuitos y los arranca con
retrasos de **1 a 3 horas** (llegando incluso a desfasar ventanas enteras). Con
**Upstash QStash**, cada corrida dispara a la hora exacta en
`America/Caracas`, incluye reintentos automáticos ante fallos transitorios y
firma cada HTTP request con `Upstash-Signature`.

## Fuentes y modos (Body #71)

En cada corrida se envía el Body por mercado:

- **P2P cripto** (Binance, Bybit, OKX, Bitget): `ambas` (persiste buy y sell).
- **Fiat / agregadores** (Yadio, Airtm, DolarAPI): `todas`.
- **Exchange Monitor**: `own+monitor` (valor propio + promedio).
- **BCV**: `todas`, **solo** en la corrida de la medianoche (`00:00 America/Caracas`).

## Cadencia (6 corridas diarias — `America/Caracas`)

| Schedule ID | Cron (`CRON_TZ=America/Caracas`) | Equiv. UTC anterior | Incluye BCV |
|---|---|---|---|
| `dolartracker-scrape-midnight-bcv` | `CRON_TZ=America/Caracas 0 0 * * *` | `04:00 UTC` | Sí (`"bcv": "todas"`) |
| `dolartracker-scrape-0300` | `CRON_TZ=America/Caracas 0 3 * * *` | `07:00 UTC` | No |
| `dolartracker-scrape-0700` | `CRON_TZ=America/Caracas 0 7 * * *` | `11:00 UTC` | No |
| `dolartracker-scrape-1045` | `CRON_TZ=America/Caracas 45 10 * * *` | `14:45 UTC` | No |
| `dolartracker-scrape-1415` | `CRON_TZ=America/Caracas 15 14 * * *` | `18:15 UTC` | No |
| `dolartracker-scrape-1900` | `CRON_TZ=America/Caracas 0 19 * * *` | `23:00 UTC` | No |

Todos los schedules ejecutan `PUT /api/v1/venezuela/update-currencies` con
`Content-Type: application/json` y `retries=3`.

## Autenticación y seguridad (`verify_write_access`)

`PUT /api/v1/venezuela/update-currencies` está protegido con la dependencia
reutilizable `verify_write_access` (`api/core/auth/write_auth.py`), con
comportamiento **fail-closed** (`401 Unauthorized` si faltan credenciales o no
pueden validarse):

1. **QStash (`Upstash-Signature`)**: verifica la firma JWT del header contra
   `QSTASH_CURRENT_SIGNING_KEY` y `QSTASH_NEXT_SIGNING_KEY` sobre el cuerpo
   crudo de la petición usando `qstash.Receiver`.
2. **Llamadas manuales (`Authorization: Bearer <UPDATE_API_KEY>`)**: valida el
   token en tiempo constante con `hmac.compare_digest` contra `UPDATE_API_KEY`
   para disparar actualizaciones manuales desde CLI/operación sin pasar por QStash.

## Guía operativa

### 1. Variables de entorno en Vercel (Production y Preview)

Configura en el proyecto de Vercel:
- `QSTASH_CURRENT_SIGNING_KEY` (obtenida en Upstash Console → QStash → Signing Keys)
- `QSTASH_NEXT_SIGNING_KEY` (obtenida en Upstash Console → QStash → Signing Keys)
- `UPDATE_API_KEY` *(opcional, recomendada para corridas manuales)*

### 2. Sincronizar los schedules en QStash

Con `QSTASH_TOKEN` y `BACKEND_BASE_URL` definidos en `.env` o en tu shell:

```bash
# Vista previa sin llamar a la API de QStash:
python scripts/sync_qstash_schedules.py --dry-run

# Crear o actualizar los 6 schedules de forma idempotente:
python scripts/sync_qstash_schedules.py

# Listar schedules activos en QStash:
python scripts/sync_qstash_schedules.py --list

# Eliminar los schedules gestionados por DolarTracker:
python scripts/sync_qstash_schedules.py --delete
```

### 3. Corrida manual puntual (con `UPDATE_API_KEY`)

```bash
curl -X PUT \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $UPDATE_API_KEY" \
  -d '{"markets":{"bcv":"todas","yadio":"todas","binance":"ambas","bybit":"ambas","okx":"ambas","bitget":"ambas","airtm":"todas","dolarapi":"todas","exchange_monitor":"own+monitor"}}' \
  "$BACKEND_BASE_URL/api/v1/venezuela/update-currencies"
```
