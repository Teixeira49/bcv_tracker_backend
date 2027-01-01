from api.db import session as db_session
"""Issue #112: endpoints internos protegidos (CRUD) para gestionar app_settings."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.main as main
from api.models.bd_currency import Base
from api.services import settings_service
from api.utils.constants.constants import Constants as c

client = TestClient(main.app)
BASE = f"{c.API_V1_STR}/admin/settings"


@pytest.fixture
def isolated_settings_db(monkeypatch):
    """BD SQLite en memoria compartida entre hilos (para asyncio.to_thread)."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", TestingSessionLocal)
    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


@pytest.mark.auth_enforced
@pytest.mark.parametrize(
    ("method", "path", "payload"),
    [
        ("GET", BASE, None),
        ("GET", f"{BASE}/alerts.email", None),
        ("PUT", f"{BASE}/alerts.email", {"config": {"email": "dev@example.com"}}),
        ("PATCH", f"{BASE}/alerts.email/enabled", {"enabled": False}),
        ("DELETE", f"{BASE}/alerts.email", None),
    ],
)
def test_all_admin_settings_endpoints_require_auth(
    isolated_settings_db,
    monkeypatch,
    method: str,
    path: str,
    payload: dict | None,
):
    """Todas las rutas de /admin/settings responden 401 sin credenciales válidas."""
    monkeypatch.setenv("UPDATE_API_KEY", "admin-secret-key")
    monkeypatch.delenv("QSTASH_CURRENT_SIGNING_KEY", raising=False)
    monkeypatch.delenv("QSTASH_NEXT_SIGNING_KEY", raising=False)

    res = client.request(method, path, json=payload)
    body = res.json()

    assert res.status_code == 401
    assert set(body.keys()) == {"status", "message"}
    assert body["status"] == c.STATUS_ERROR_MSG


@pytest.mark.auth_enforced
def test_admin_settings_flow_with_valid_bearer_token(isolated_settings_db, monkeypatch):
    """Con Authorization Bearer válido el flujo CRUD completo responde 200."""
    monkeypatch.setenv("UPDATE_API_KEY", "admin-secret-key")
    headers = {"Authorization": "Bearer admin-secret-key"}

    put_res = client.put(
        f"{BASE}/alerts.email",
        json={"config": {"email": "dev@example.com"}, "enabled": True},
        headers=headers,
    )
    assert put_res.status_code == 200

    list_res = client.get(BASE, headers=headers)
    assert list_res.status_code == 200
    assert len(list_res.json()["data"]) == 1

    get_res = client.get(f"{BASE}/alerts.email", headers=headers)
    assert get_res.status_code == 200

    patch_res = client.patch(
        f"{BASE}/alerts.email/enabled",
        json={"enabled": False},
        headers=headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["data"]["enabled"] is False

    del_res = client.delete(f"{BASE}/alerts.email", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["data"] == {"topic": "alerts.email", "deleted": True}


def test_put_email_setting_validates_payload_and_forbids_extra_fields(isolated_settings_db):
    """PUT /alerts.email valida email y rechaza campos extra (ej. secretos)."""
    ok = client.put(
        f"{BASE}/Alerts.Email",
        json={
            "config": {"email": "Ops@Example.COM", "cooldown_seconds": 600},
            "enabled": True,
            "description": "Correo de alertas",
        },
    )
    assert ok.status_code == 200
    data = ok.json()["data"]
    assert data["topic"] == "alerts.email"
    assert data["config"] == {
        "email": "ops@example.com",
        "from_email": None,
        "min_severity": "error",
        "cooldown_seconds": 600,
    }
    assert data["description"] == "Correo de alertas"

    with_from = client.put(
        f"{BASE}/alerts.email",
        json={
            "config": {
                "email": "ops@example.com",
                "from_email": "DolarTracker <alertas@example.com>",
            }
        },
    )
    assert with_from.status_code == 200
    assert (
        with_from.json()["data"]["config"]["from_email"]
        == "DolarTracker <alertas@example.com>"
    )

    bad_from = client.put(
        f"{BASE}/alerts.email",
        json={"config": {"email": "ops@example.com", "from_email": "invalido"}},
    )
    assert bad_from.status_code == 422

    bad_email = client.put(
        f"{BASE}/alerts.email",
        json={"config": {"email": "no-es-correo"}},
    )
    assert bad_email.status_code == 422

    extra_field = client.put(
        f"{BASE}/alerts.email",
        json={"config": {"email": "ops@example.com", "api_key": "secret"}},
    )
    assert extra_field.status_code == 422


def test_put_telegram_and_custom_topics_and_invalid_topic(isolated_settings_db):
    """Valida alerts.telegram, permite tópicos custom y rechaza tópicos inválidos."""
    tg_ok = client.put(
        f"{BASE}/alerts.telegram",
        json={"config": {"chat_id": -1001234567890, "min_severity": "warning"}},
    )
    assert tg_ok.status_code == 200
    assert tg_ok.json()["data"]["config"]["chat_id"] == "-1001234567890"

    tg_missing = client.put(
        f"{BASE}/alerts.telegram",
        json={"config": {"min_severity": "error"}},
    )
    assert tg_missing.status_code == 422

    custom_ok = client.put(
        f"{BASE}/custom.feature",
        json={"config": {"threshold": 5, "tags": ["a", "b"]}, "enabled": False},
    )
    assert custom_ok.status_code == 200
    assert custom_ok.json()["data"]["config"] == {"threshold": 5, "tags": ["a", "b"]}

    bad_topic = client.put(
        f"{BASE}/bad topic!",
        json={"config": {"k": "v"}},
    )
    assert bad_topic.status_code == 422


def test_get_patch_and_delete_crud_and_404_edges(isolated_settings_db):
    """Verifica listado ordenado, 404 en ausentes, toggle y eliminación."""
    client.put(f"{BASE}/z.topic", json={"config": {"a": 1}})
    client.put(f"{BASE}/a.topic", json={"config": {"b": 2}})

    listed = client.get(BASE)
    assert listed.status_code == 200
    assert [item["topic"] for item in listed.json()["data"]] == ["a.topic", "z.topic"]

    assert client.get(f"{BASE}/missing.topic").status_code == 404
    assert (
        client.patch(f"{BASE}/missing.topic/enabled", json={"enabled": True}).status_code
        == 404
    )
    assert client.delete(f"{BASE}/missing.topic").status_code == 404

    toggled = client.patch(f"{BASE}/a.topic/enabled", json={"enabled": False})
    assert toggled.status_code == 200
    assert toggled.json()["data"]["enabled"] is False

    deleted = client.delete(f"{BASE}/a.topic")
    assert deleted.status_code == 200
    assert deleted.json()["data"] == {"topic": "a.topic", "deleted": True}
    assert client.delete(f"{BASE}/a.topic").status_code == 404


def test_openapi_registers_admin_settings_routes_and_401():
    """El esquema OpenAPI incluye los endpoints de /admin/settings con respuesta 401."""
    schema = main.app.openapi()
    paths = schema["paths"]

    assert BASE in paths
    assert f"{BASE}/{{topic}}" in paths
    assert f"{BASE}/{{topic}}/enabled" in paths

    assert "401" in paths[BASE]["get"]["responses"]
    assert "401" in paths[f"{BASE}/{{topic}}"]["get"]["responses"]
    assert "401" in paths[f"{BASE}/{{topic}}"]["put"]["responses"]
    assert "401" in paths[f"{BASE}/{{topic}}"]["delete"]["responses"]
    assert "401" in paths[f"{BASE}/{{topic}}/enabled"]["patch"]["responses"]
