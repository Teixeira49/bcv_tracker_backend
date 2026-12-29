"""Configuración centralizada de la aplicación basada en ``pydantic-settings``."""

import os
from typing import ClassVar, List, Literal, Optional, Tuple, cast

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from api.utils.constants.constants import Constants


class Settings(BaseSettings):
    """Esquema tipado de variables de entorno de DolarTracker.

    ``env_file=None`` evita releer ``.env`` en disco cuando los tests mutan
    ``os.environ`` con ``monkeypatch.setenv`` / ``monkeypatch.delenv``; la carga
    inicial del archivo ``.env`` ocurre una sola vez en ``api/main.py``.
    """

    model_config = SettingsConfigDict(
        env_file=None,
        case_sensitive=True,
        extra="ignore",
    )

    DATABASE_URL: Optional[str] = None

    # Logging y modo de ejecución (opcionales).
    LOG_LEVEL: Optional[str] = None
    LOG_FORMAT: Optional[str] = None
    APP_DEBUG: Optional[bool] = None
    ENV: str = "production"
    RUN_INIT_DB_ON_STARTUP: bool = False

    # Orígenes permitidos para CORS (opcional, lista separada por comas).
    CORS_ORIGINS: Optional[str] = None

    # Credenciales de escritura, cron QStash y alertas asíncronas.
    QSTASH_CURRENT_SIGNING_KEY: Optional[str] = None
    QSTASH_NEXT_SIGNING_KEY: Optional[str] = None
    UPDATE_API_KEY: Optional[str] = None
    QSTASH_TOKEN: Optional[str] = None
    QSTASH_URL: Optional[str] = None
    BACKEND_BASE_URL: Optional[str] = None
    QSTASH_PUBLISH_TIMEOUT_SECONDS: float = 2.0
    ALERT_DELIVERY_TIMEOUT_SECONDS: float = 10.0

    # Alertas de error por correo vía Resend (opcionales en arranque local).
    RESEND_API_KEY: Optional[str] = None
    ALERT_EMAIL_FROM: Optional[str] = None

    # Bot de Telegram (opcionales en arranque local).
    TELEGRAM_BOT_TOKEN: Optional[str] = None
    TELEGRAM_WEBHOOK_SECRET: Optional[str] = None

    # Proxy HTTP opcional exclusivamente para proveedores de scraping HTML
    # (BCV y Exchange Monitor; issue #53). Agnóstico de proveedor (ej. Webshare
    # Free Tier 1 GB/mes sin tarjeta). Desactivado por defecto (kill-switch).
    SCRAPING_PROXY_ENABLED: bool = False
    SCRAPING_PROXY_URL: Optional[str] = None
    SCRAPING_PROXY_MODE: str = "fallback"

    # Fuentes de datos externas (requeridas en arranque).
    OFFICIAL_MARKET_DATA_PROVIDER_URL: Optional[str] = None
    MARKET_DATA_PROVIDER_A_URL: Optional[str] = None
    MARKET_DATA_PROVIDER_B_URL: Optional[str] = None
    MARKET_DATA_PROVIDER_C_URL: Optional[str] = None
    MARKET_DATA_PROVIDER_D_URL: Optional[str] = None
    MARKET_DATA_PROVIDER_E_URL: Optional[str] = None
    MARKET_DATA_PROVIDER_F_URL: Optional[str] = None
    MARKET_DATA_PROVIDER_G_URL: Optional[str] = None
    MARKET_DATA_PROVIDER_H_URL: Optional[str] = None

    _REQUIRED_ENV: ClassVar[Tuple[Tuple[str, bool], ...]] = (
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

    @field_validator("APP_DEBUG", mode="before")
    @classmethod
    def _empty_debug_to_none(cls, value: object) -> object:
        if value is None:
            return None
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("RUN_INIT_DB_ON_STARTUP", mode="before")
    @classmethod
    def _empty_init_db_to_false(cls, value: object) -> object:
        if value is None:
            return False
        if isinstance(value, str) and not value.strip():
            return False
        return value

    @field_validator("SCRAPING_PROXY_ENABLED", mode="before")
    @classmethod
    def _empty_proxy_enabled_to_false(cls, value: object) -> object:
        if value is None:
            return False
        if isinstance(value, str) and not value.strip():
            return False
        return value

    @field_validator("SCRAPING_PROXY_MODE", mode="before")
    @classmethod
    def _normalize_scraping_proxy_mode(cls, value: object) -> str:
        if value is None:
            return "fallback"
        text = str(value).strip().lower()
        if not text:
            return "fallback"
        if text not in ("fallback", "always"):
            raise ValueError(
                "SCRAPING_PROXY_MODE inválido: debe ser 'fallback' o 'always'."
            )
        return text

    @field_validator("ENV", mode="before")
    @classmethod
    def _normalize_env(cls, value: object) -> str:
        if value is None:
            return "production"
        text = str(value).strip()
        return text if text else "production"

    @field_validator("LOG_FORMAT", mode="before")
    @classmethod
    def _normalize_log_format(cls, value: object) -> Optional[str]:
        if value is None:
            return None
        text = str(value).strip().lower()
        if not text:
            return None
        if text not in (Constants.LOG_FORMAT_JSON, Constants.LOG_FORMAT_TEXT):
            raise ValueError(
                f"LOG_FORMAT inválido: debe ser '{Constants.LOG_FORMAT_JSON}' o '{Constants.LOG_FORMAT_TEXT}'."
            )
        return text

    @field_validator("QSTASH_PUBLISH_TIMEOUT_SECONDS", mode="before")
    @classmethod
    def _normalize_qstash_publish_timeout(cls, value: object) -> float:
        if value is None or (isinstance(value, str) and not value.strip()):
            return 2.0
        if not isinstance(value, (int, float, str)):
            raise ValueError("QSTASH_PUBLISH_TIMEOUT_SECONDS debe ser numérico.")
        parsed = float(value)
        if parsed <= 0:
            raise ValueError("QSTASH_PUBLISH_TIMEOUT_SECONDS debe ser mayor que 0.")
        return parsed

    @field_validator("ALERT_DELIVERY_TIMEOUT_SECONDS", mode="before")
    @classmethod
    def _normalize_alert_delivery_timeout(cls, value: object) -> float:
        if value is None or (isinstance(value, str) and not value.strip()):
            return 10.0
        if not isinstance(value, (int, float, str)):
            raise ValueError("ALERT_DELIVERY_TIMEOUT_SECONDS debe ser numérico.")
        parsed = float(value)
        if parsed <= 0:
            raise ValueError("ALERT_DELIVERY_TIMEOUT_SECONDS debe ser mayor que 0.")
        return parsed

    def validate_required(self) -> None:
        """Valida (fail-fast) que las variables de entorno requeridas existan.

        Lanza ``EnvironmentError`` nombrando **solo** las variables faltantes o
        con formato inválido, sin exponer ningún valor.
        """
        missing: List[str] = []
        invalid_scheme: List[str] = []
        for name, needs_http in self._REQUIRED_ENV:
            value = getattr(self, name, None)
            if not isinstance(value, str) or not value.strip():
                missing.append(name)
            elif needs_http and not value.strip().lower().startswith(("http://", "https://")):
                invalid_scheme.append(name)

        if self.SCRAPING_PROXY_ENABLED:
            proxy_raw = (self.SCRAPING_PROXY_URL or "").strip()
            if not proxy_raw:
                missing.append("SCRAPING_PROXY_URL")
            elif not proxy_raw.lower().startswith(("http://", "https://")):
                invalid_scheme.append("SCRAPING_PROXY_URL")

        errors: List[str] = []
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

    def get_cors_origins(self) -> List[str]:
        """Devuelve la lista de orígenes permitidos para CORS."""
        raw = self.CORS_ORIGINS
        if raw:
            origins = [
                item.strip().rstrip("/")
                for item in raw.split(",")
                if item.strip().rstrip("/")
            ]
            if origins:
                return origins
        return list(Constants.CORS_DEFAULT_ORIGINS)

    def is_debug(self) -> bool:
        """Indica si el entorno opera en modo debug/desarrollo."""
        if self.APP_DEBUG is not None:
            return self.APP_DEBUG
        return self.ENV.strip().lower() in ("development", "dev", "local")

    def get_log_format(self) -> Literal["json", "text"]:
        """Devuelve el formato de logging efectivo (``json`` o ``text``)."""
        if self.LOG_FORMAT == Constants.LOG_FORMAT_JSON:
            return "json"
        if self.LOG_FORMAT == Constants.LOG_FORMAT_TEXT:
            return "text"
        return "text" if self.is_debug() else "json"

    def get_qstash_url(self) -> str:
        """Devuelve la URL base de Upstash QStash sin barra final."""
        raw = (self.QSTASH_URL or "").strip().rstrip("/")
        return raw if raw else "https://qstash.upstash.io"

    def get_scraping_proxy_url(self) -> Optional[str]:
        """Devuelve la URL del proxy de scraping solo si el kill-switch está activo."""
        if not self.SCRAPING_PROXY_ENABLED:
            return None
        raw = (self.SCRAPING_PROXY_URL or "").strip()
        if not raw or not raw.lower().startswith(("http://", "https://")):
            return None
        return raw


_TRACKED_ENV_KEYS: Tuple[str, ...] = tuple(Settings.model_fields.keys())
_settings_cache: Optional[Tuple[Tuple[Optional[str], ...], Settings]] = None


def _env_snapshot() -> Tuple[Optional[str], ...]:
    return tuple(os.environ.get(key) for key in _TRACKED_ENV_KEYS)


def get_settings() -> Settings:
    """Devuelve ``Settings`` actualizado respecto a ``os.environ``.

    Cachea la instancia mientras ninguna variable rastreada cambie en
    ``os.environ``, de modo que ``monkeypatch.setenv`` / ``delenv`` en tests
    surten efecto inmediato sin invalidación manual.
    """
    global _settings_cache
    snapshot = _env_snapshot()
    cached = _settings_cache
    if cached is not None and cached[0] == snapshot:
        return cached[1]
    settings = Settings()
    _settings_cache = (snapshot, settings)
    return settings


def clear_settings_cache() -> None:
    """Limpia explícitamente la caché en memoria de ``get_settings()``."""
    global _settings_cache
    _settings_cache = None


class _ConfigMeta(type):
    """Permite leer atributos heredados de ``Config`` dinámicamente vía ``get_settings()``."""

    _FIELD_MAP = {
        "DATABASE_URL": "DATABASE_URL",
        "LOG_LEVEL": "LOG_LEVEL",
        "LOG_FORMAT": "LOG_FORMAT",
        "APP_DEBUG": "APP_DEBUG",
        "ENV": "ENV",
        "RUN_INIT_DB_ON_STARTUP": "RUN_INIT_DB_ON_STARTUP",
        "QSTASH_CURRENT_SIGNING_KEY": "QSTASH_CURRENT_SIGNING_KEY",
        "QSTASH_NEXT_SIGNING_KEY": "QSTASH_NEXT_SIGNING_KEY",
        "UPDATE_API_KEY": "UPDATE_API_KEY",
        "QSTASH_TOKEN": "QSTASH_TOKEN",
        "QSTASH_URL": "QSTASH_URL",
        "BACKEND_BASE_URL": "BACKEND_BASE_URL",
        "QSTASH_PUBLISH_TIMEOUT_SECONDS": "QSTASH_PUBLISH_TIMEOUT_SECONDS",
        "ALERT_DELIVERY_TIMEOUT_SECONDS": "ALERT_DELIVERY_TIMEOUT_SECONDS",
        "RESEND_API_KEY": "RESEND_API_KEY",
        "ALERT_EMAIL_FROM": "ALERT_EMAIL_FROM",
        "CORS_ORIGINS": "CORS_ORIGINS",
        "TELEGRAM_BOT_TOKEN": "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_WEBHOOK_SECRET": "TELEGRAM_WEBHOOK_SECRET",
        "SCRAPING_PROXY_ENABLED": "SCRAPING_PROXY_ENABLED",
        "SCRAPING_PROXY_URL": "SCRAPING_PROXY_URL",
        "SCRAPING_PROXY_MODE": "SCRAPING_PROXY_MODE",
        "OFFICIAL_URL": "OFFICIAL_MARKET_DATA_PROVIDER_URL",
        "PARALLEL_MARKET_A_URL": "MARKET_DATA_PROVIDER_A_URL",
        "PARALLEL_MARKET_B_URL": "MARKET_DATA_PROVIDER_B_URL",
        "PARALLEL_MARKET_C_URL": "MARKET_DATA_PROVIDER_C_URL",
        "PARALLEL_MARKET_D_URL": "MARKET_DATA_PROVIDER_D_URL",
        "PARALLEL_MARKET_E_URL": "MARKET_DATA_PROVIDER_E_URL",
        "PARALLEL_MARKET_F_URL": "MARKET_DATA_PROVIDER_F_URL",
        "PARALLEL_MARKET_G_URL": "MARKET_DATA_PROVIDER_G_URL",
        "PARALLEL_MARKET_H_URL": "MARKET_DATA_PROVIDER_H_URL",
    }

    def __getattr__(cls, name: str):
        mapped = cls._FIELD_MAP.get(name)
        if mapped is not None:
            return getattr(get_settings(), mapped)
        raise AttributeError(f"type object {cls.__name__!r} has no attribute {name!r}")


class Config(metaclass=_ConfigMeta):
    """Fachada compatible con el código legado que delega en ``Settings``."""

    _REQUIRED_ENV = Settings._REQUIRED_ENV

    @classmethod
    def validate(cls) -> None:
        """Valida (fail-fast) que las variables de entorno requeridas existan."""
        get_settings().validate_required()

    @classmethod
    def get_cors_origins(cls) -> List[str]:
        """Devuelve la lista de orígenes permitidos para CORS."""
        return get_settings().get_cors_origins()

    @classmethod
    def is_debug(cls) -> bool:
        """Indica si el entorno opera en modo debug/desarrollo."""
        return get_settings().is_debug()
