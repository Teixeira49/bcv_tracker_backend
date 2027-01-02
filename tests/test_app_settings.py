from api.db import session as db_session
"""Issue #111: tabla app_settings, migración Alembic y servicio settings_service."""

from datetime import datetime
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from api.models.bd_currency import Base
from api.models.bd_setting import AppSetting
from api.services import settings_service


@pytest.fixture
def isolated_db(monkeypatch):
    """Provee una BD SQLite en memoria aislada y redirige settings_service.SessionLocal."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", TestingSessionLocal)
    try:
        yield TestingSessionLocal
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_upsert_creates_and_updates_setting_preserving_created_at(isolated_db):
    """upsert_setting crea un tópico y al actualizarlo conserva createDate."""
    created = settings_service.upsert_setting(
        topic="alerts.email",
        config={"email": "dev@example.com"},
        enabled=True,
        description="Correo para reportes de error",
    )

    assert created["topic"] == "alerts.email"
    assert created["enabled"] is True
    assert created["config"] == {"email": "dev@example.com"}
    assert created["description"] == "Correo para reportes de error"
    assert created["createDate"] is not None

    updated = settings_service.upsert_setting(
        topic="alerts.email",
        config={"email": "ops@example.com", "min_severity": "error"},
        enabled=False,
    )

    assert updated["id"] == created["id"]
    assert updated["createDate"] == created["createDate"]
    assert updated["config"] == {"email": "ops@example.com", "min_severity": "error"}
    assert updated["enabled"] is False
    assert updated["description"] == "Correo para reportes de error"


def test_normalize_topic_and_input_validation(isolated_db):
    """Normaliza espacios/mayúsculas y rechaza tópicos vacíos o config no-dict."""
    saved = settings_service.upsert_setting(
        topic="  Alerts.Email  ",
        config={"email": "dev@example.com"},
    )
    assert saved["topic"] == "alerts.email"

    fetched = settings_service.get_setting("ALERTS.EMAIL")
    assert fetched is not None
    assert fetched["id"] == saved["id"]

    with pytest.raises(ValueError):
        settings_service.normalize_topic("   ")

    with pytest.raises(ValueError):
        settings_service.upsert_setting(topic="alerts.email", config=["not-a-dict"])  # type: ignore[arg-type]


def test_unique_topic_constraint_enforced_at_db_level(isolated_db):
    """La columna topic tiene constraint UNIQUE en la BD."""
    now = datetime(2026, 12, 26, 23, 0, 0)
    session = isolated_db()
    try:
        session.add(
            AppSetting(
                topic="alerts.email",
                enabled=True,
                config={"email": "a@example.com"},
                createDate=now,
                updateDate=now,
            )
        )
        session.commit()

        session.add(
            AppSetting(
                topic="alerts.email",
                enabled=True,
                config={"email": "b@example.com"},
                createDate=now,
                updateDate=now,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()


def test_is_enabled_respects_flag_missing_and_db_errors(isolated_db):
    """is_enabled devuelve True/False según estado y falla cerrado ante errores."""
    assert settings_service.is_enabled("alerts.email") is False

    settings_service.upsert_setting(
        topic="alerts.email",
        config={"email": "dev@example.com"},
        enabled=True,
    )
    assert settings_service.is_enabled("alerts.email") is True

    toggled = settings_service.set_enabled("alerts.email", False)
    assert toggled is not None
    assert toggled["enabled"] is False
    assert settings_service.is_enabled("alerts.email") is False

    assert settings_service.set_enabled("alerts.nonexistent", True) is None

    broken_session = MagicMock()
    broken_session.query.side_effect = RuntimeError("db down")
    assert settings_service.is_enabled("alerts.email", session=broken_session) is False


def test_list_settings_sorted_and_delete(isolated_db):
    """list_settings ordena alfabéticamente y delete_setting retorna True/False."""
    settings_service.upsert_setting("alerts.telegram", {"chat_id": "123"}, enabled=False)
    settings_service.upsert_setting("alerts.email", {"email": "dev@example.com"}, enabled=True)

    items = settings_service.list_settings()
    assert [item["topic"] for item in items] == ["alerts.email", "alerts.telegram"]

    assert settings_service.delete_setting("alerts.telegram") is True
    assert settings_service.delete_setting("alerts.telegram") is False
    assert [item["topic"] for item in settings_service.list_settings()] == ["alerts.email"]
