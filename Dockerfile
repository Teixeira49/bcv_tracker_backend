# syntax=docker/dockerfile:1
#
# Imagen de la API de DolarTracker (FastAPI + Uvicorn).
# Base slim de Python; psycopg2-binary y lxml traen wheels, así que no se
# necesitan toolchains de compilación en la imagen.
# Se instala `tzdata` para que ZoneInfo("America/Caracas") resuelva sin caer a UTC.

FROM python:3.12-slim

# - PYTHONUNBUFFERED: logs sin buffer (se ven en tiempo real en `docker logs`).
# - PYTHONDONTWRITEBYTECODE: no generar .pyc dentro del contenedor.
# - PIP_*: instalación limpia y silenciosa.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Debian slim no incluye datos de zonas horarias por defecto.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Se copian primero solo las dependencias para aprovechar la caché de capas:
# el `pip install` solo se re-ejecuta si cambia requirements.txt.
COPY requirements.txt ./
RUN pip install -r requirements.txt

# Crea el usuario no-root (UID 1000) antes de copiar el código y usa --chown
# para evitar duplicar capas de /app con un `chown -R` posterior.
RUN useradd --create-home --uid 1000 appuser \
    && chown appuser:appuser /app

# Código de la aplicación (el .dockerignore excluye venv, .git, .env, docs, tests, etc.).
COPY --chown=appuser:appuser . .

USER appuser

EXPOSE 8000

# Verifica liveness contra GET /health usando solo stdlib de Python (sin curl).
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\") or \"8000\"}/health', timeout=3)"]

# La app lee la configuración vía pydantic-settings (api/core/config/config.py);
# en contenedor se inyectan con `--env-file`/`environment`, no con un .env montado.
# Respeta ${PORT:-8000}, habilita --proxy-headers para reverse proxies y usa `exec`
# para propagar SIGTERM limpiamente. Se mantiene 1 worker porque TTLCache y
# SlidingWindowRateLimiter viven en memoria por proceso.
CMD ["sh", "-c", "exec uvicorn api.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --proxy-headers"]
