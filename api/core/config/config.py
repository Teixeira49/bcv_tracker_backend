import os

from api.utils.constants.constants import Constants


class Config:

    DATABASE_URL = os.getenv("DATABASE_URL")

    # Nivel de logging (opcional). Si no se define, se usa
    # Constants.LOG_LEVEL_DEFAULT (INFO). No entra en _REQUIRED_ENV: la app
    # arranca sin él.
    LOG_LEVEL = os.getenv("LOG_LEVEL")

    # Credenciales de escritura para PUT /api/v1/venezuela/update-currencies (opcionales
    # en arranque local, requeridas en runtime para autorizar QStash o llamadas manuales).
    QSTASH_CURRENT_SIGNING_KEY = os.getenv("QSTASH_CURRENT_SIGNING_KEY")
    QSTASH_NEXT_SIGNING_KEY = os.getenv("QSTASH_NEXT_SIGNING_KEY")
    UPDATE_API_KEY = os.getenv("UPDATE_API_KEY")

    # Alertas de error por correo vía Resend (opcionales en arranque local).
    RESEND_API_KEY = os.getenv("RESEND_API_KEY")
    ALERT_EMAIL_FROM = os.getenv("ALERT_EMAIL_FROM")

    # Orígenes permitidos para CORS (opcional, lista separada por comas).
    # Si se omite o queda vacía, se usan Constants.CORS_DEFAULT_ORIGINS.
    CORS_ORIGINS = os.getenv("CORS_ORIGINS")

    # Bot de Telegram (opcionales en arranque local).
    TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
    TELEGRAM_WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET")

    OFFICIAL_URL = os.getenv("OFFICIAL_MARKET_DATA_PROVIDER_URL")

    PARALLEL_MARKET_A_URL = os.getenv("MARKET_DATA_PROVIDER_A_URL")

    PARALLEL_MARKET_B_URL = os.getenv("MARKET_DATA_PROVIDER_B_URL")

    PARALLEL_MARKET_C_URL = os.getenv("MARKET_DATA_PROVIDER_C_URL")

    # D queda asignado a Airtm (rates.airtm.io); Exchange Monitor usa F.
    PARALLEL_MARKET_D_URL = os.getenv("MARKET_DATA_PROVIDER_D_URL")

    PARALLEL_MARKET_E_URL = os.getenv("MARKET_DATA_PROVIDER_E_URL")

    PARALLEL_MARKET_F_URL = os.getenv("MARKET_DATA_PROVIDER_F_URL")

    PARALLEL_MARKET_G_URL = os.getenv("MARKET_DATA_PROVIDER_G_URL")

    PARALLEL_MARKET_H_URL = os.getenv("MARKET_DATA_PROVIDER_H_URL")

    # Variables de entorno requeridas para arrancar la app.
    # (nombre_de_variable, requiere_esquema_http)
    _REQUIRED_ENV = (
        ("DATABASE_URL", False),
        ("OFFICIAL_MARKET_DATA_PROVIDER_URL", True),
        ("MARKET_DATA_PROVIDER_A_URL", True),
        ("MARKET_DATA_PROVIDER_B_URL", True),
        ("MARKET_DATA_PROVIDER_C_URL", True),
        ("MARKET_DATA_PROVIDER_D_URL", True),
        ("MARKET_DATA_PROVIDER_E_URL", True),
        ("MARKET_DATA_PROVIDER_F_URL", True),
        ("MARKET_DATA_PROVIDER_G_URL", True),
        ("MARKET_DATA_PROVIDER_H_URL", True),
    )

    @classmethod
    def validate(cls):
        """Valida (fail-fast) que las variables de entorno requeridas existan.

        Se ejecuta al arrancar la app. Lanza ``EnvironmentError`` con un mensaje
        que **nombra** la variable faltante o mal formada, en lugar del error
        críptico de httpx ("Request URL is missing an 'http://' ... protocol.")
        que aparecería tarde, en cada request, al construirse URLs como
        ``"None/..."``.

        No expone el valor de las variables (solo el nombre) para no filtrar
        secretos.
        """
        missing = []
        invalid_scheme = []
        for name, needs_http in cls._REQUIRED_ENV:
            value = os.getenv(name)
            if not value or not value.strip():
                missing.append(name)
            elif needs_http and not value.strip().lower().startswith(("http://", "https://")):
                invalid_scheme.append(name)

        errors = []
        if missing:
            errors.append(
                "Faltan variables de entorno requeridas (defínelas en .env): "
                + ", ".join(missing)
            )
        if invalid_scheme:
            errors.append(
                "Estas variables de entorno deben incluir el esquema http:// o https://: "
                + ", ".join(invalid_scheme)
            )
        if errors:
            raise EnvironmentError(" | ".join(errors))

    @classmethod
    def get_cors_origins(cls) -> list:
        """Devuelve la lista de orígenes permitidos para CORS.

        Lee ``CORS_ORIGINS`` (valores separados por comas), normaliza espacios y
        barras finales, y cae a ``Constants.CORS_DEFAULT_ORIGINS`` si la variable
        no está definida o queda vacía.
        """
        raw = os.getenv("CORS_ORIGINS")
        if raw:
            origins = [item.strip().rstrip("/") for item in raw.split(",") if item.strip().rstrip("/")]
            if origins:
                return origins
        return list(Constants.CORS_DEFAULT_ORIGINS)

    @classmethod
    def is_debug(cls) -> bool:
        """Indica si el entorno opera en modo debug/desarrollo.

        Lee ``APP_DEBUG`` (``true``/``1``/``yes``/``on`` o ``false``/``0``/``no``/``off``)
        y, si no está definida, evalúa ``ENV`` (``development``/``dev``/``local``)
        dinámicamente en tiempo de ejecución.
        """
        raw_debug = os.getenv("APP_DEBUG")
        if raw_debug is not None and raw_debug.strip() != "":
            normalized = raw_debug.strip().lower()
            if normalized in ("true", "1", "yes", "on"):
                return True
            if normalized in ("false", "0", "no", "off"):
                return False
        raw_env = os.getenv("ENV", "")
        return raw_env.strip().lower() in ("development", "dev", "local")
