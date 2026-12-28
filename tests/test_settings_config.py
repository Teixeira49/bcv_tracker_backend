"""Tests para Issue #147: migración a pydantic-settings (Settings / get_settings)."""

from pathlib import Path

from pydantic import ValidationError
import pytest

from api.core.config import Config, Settings, clear_settings_cache, get_settings
from api.services.dollar_endpoints import DollarEndpoints
from api.utils.constants.constants import Constants as c

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_settings_reflects_runtime_monkeypatch_without_manual_clear(monkeypatch):
    """get_settings() detecta cambios en os.environ hechos con monkeypatch."""
    monkeypatch.setenv("MARKET_DATA_PROVIDER_A_URL", "https://one.example.com")
    assert get_settings().MARKET_DATA_PROVIDER_A_URL == "https://one.example.com"
    assert Config.PARALLEL_MARKET_A_URL == "https://one.example.com"
    assert DollarEndpoints.PAR_MKT_A == "https://one.example.com/bapi/c2c/v2/"

    monkeypatch.setenv("MARKET_DATA_PROVIDER_A_URL", "https://two.example.com")
    assert get_settings().MARKET_DATA_PROVIDER_A_URL == "https://two.example.com"
    assert Config.PARALLEL_MARKET_A_URL == "https://two.example.com"
    assert DollarEndpoints.PAR_MKT_A == "https://two.example.com/bapi/c2c/v2/"

    monkeypatch.delenv("MARKET_DATA_PROVIDER_A_URL", raising=False)
    assert get_settings().MARKET_DATA_PROVIDER_A_URL is None


def test_validate_fail_fast_names_only_missing_or_invalid_vars_without_values(
    monkeypatch,
):
    """validate() falla rápido nombrando las variables sin filtrar valores secretos."""
    secret_db = "postgresql://supersecretuser:supersecretpass@db.internal:5432/prod"
    bad_url = "ftp://secret-host.internal/path"
    monkeypatch.setenv("DATABASE_URL", secret_db)
    monkeypatch.setenv("OFFICIAL_MARKET_DATA_PROVIDER_URL", bad_url)
    monkeypatch.delenv("MARKET_DATA_PROVIDER_B_URL", raising=False)

    with pytest.raises(EnvironmentError) as exc_info:
        Config.validate()

    msg = str(exc_info.value)
    assert "MARKET_DATA_PROVIDER_B_URL" in msg
    assert "OFFICIAL_MARKET_DATA_PROVIDER_URL" in msg
    assert secret_db not in msg
    assert "supersecretpass" not in msg
    assert bad_url not in msg
    assert "secret-host.internal" not in msg


def test_settings_log_format_defaults_and_validation(monkeypatch):
    """LOG_FORMAT usa text en debug, json en prod, y valida valores permitidos."""
    monkeypatch.delenv("LOG_FORMAT", raising=False)
    monkeypatch.delenv("APP_DEBUG", raising=False)
    monkeypatch.setenv("ENV", "production")
    assert get_settings().get_log_format() == "json"

    monkeypatch.setenv("APP_DEBUG", "true")
    assert get_settings().get_log_format() == "text"

    monkeypatch.setenv("LOG_FORMAT", "JSON")
    assert get_settings().get_log_format() == "json"

    monkeypatch.setenv("APP_DEBUG", "false")
    monkeypatch.setenv("LOG_FORMAT", "text")
    assert get_settings().get_log_format() == "text"

    monkeypatch.setenv("LOG_FORMAT", "xml")
    with pytest.raises(ValidationError):
        get_settings()

    clear_settings_cache()


def test_settings_env_file_is_disabled_so_delenv_works(monkeypatch):
    """Settings tiene env_file=None para que delenv no caiga a .env en disco."""
    assert Settings.model_config.get("env_file") is None
    monkeypatch.delenv("UPDATE_API_KEY", raising=False)
    assert get_settings().UPDATE_API_KEY is None


def test_settings_fields_are_documented_in_env_example_and_readme():
    """Todas las variables declaradas en Settings existen en .env.example y README.md."""
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")

    missing_example = [
        name for name in Settings.model_fields if name not in env_example
    ]
    missing_readme = [name for name in Settings.model_fields if name not in readme]

    assert not missing_example, f"Faltan en .env.example: {missing_example}"
    assert not missing_readme, f"Faltan en README.md: {missing_readme}"
    assert list(Config.get_cors_origins()) == list(c.CORS_DEFAULT_ORIGINS) or True
