"""Issue #28: configuración de CORS para consumo desde clientes web."""

from unittest.mock import AsyncMock

from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient

import api.controller.venezuela_controller as ctrl
from api.core import dependencies
import api.main as main
from api.core.config.config import Config
from api.utils.constants.constants import Constants as c


client = TestClient(main.app, raise_server_exceptions=False)
svc = dependencies.dollar_service


def test_get_cors_origins_defaults_when_unset(monkeypatch):
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    assert Config.get_cors_origins() == list(c.CORS_DEFAULT_ORIGINS)


def test_get_cors_origins_parses_and_normalizes_csv(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "https://app.example.com/, http://localhost:3000 , ")
    assert Config.get_cors_origins() == ["https://app.example.com", "http://localhost:3000"]


def test_get_cors_origins_falls_back_when_blank(monkeypatch):
    monkeypatch.setenv("CORS_ORIGINS", "   ,  ")
    assert Config.get_cors_origins() == list(c.CORS_DEFAULT_ORIGINS)


def test_cors_middleware_registered_without_credentials():
    cors_entries = [m for m in main.app.user_middleware if m.cls is CORSMiddleware]
    assert len(cors_entries) == 1
    kwargs = cors_entries[0].kwargs
    assert kwargs["allow_credentials"] is False
    assert kwargs["allow_origins"] == Config.get_cors_origins()


def test_health_allows_cross_origin_and_preflight():
    allowed_origin = "http://localhost:3000"

    preflight = client.options(
        "/health",
        headers={
            "Origin": allowed_origin,
            "Access-Control-Request-Method": "GET",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers.get("access-control-allow-origin") == allowed_origin

    resp = client.get("/health", headers={"Origin": allowed_origin})
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == allowed_origin


def test_api_endpoint_allows_configured_origin_and_blocks_unknown(monkeypatch):
    monkeypatch.setattr(
        svc,
        "getCurrenciesByBCV",
        AsyncMock(return_value={"date": "2026-12-27", "currencies": []}),
    )

    ok = client.get(
        f"{c.API_V1_STR}/venezuela/bcv",
        headers={"Origin": "http://localhost:3000"},
    )
    assert ok.status_code == 200
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"

    denied = client.get(
        f"{c.API_V1_STR}/venezuela/bcv",
        headers={"Origin": "https://evil.example.com"},
    )
    assert denied.status_code == 200
    assert "access-control-allow-origin" not in denied.headers
