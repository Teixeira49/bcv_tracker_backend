"""Tests para serie temporal append-only ``currency_history`` y ``GET /api/v1/venezuela/history`` (issue #14)."""

from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.main as main
from api.models.bd_currency import Base, Currency, CurrencyHistory
from api.db import session as db_session
from api.db import seed as db_seed
from api.db.repositories import currency_repository
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c


REPO_ROOT = Path(__file__).resolve().parent.parent
HISTORY_URL = f"{c.API_V1_STR}/venezuela/history"


@pytest.fixture
def history_db(monkeypatch):
    """BD SQLite en memoria con esquema completo y ``SessionLocal`` parcheado."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", factory)
    return engine, factory


def _count_selects(engine):
    counter = {"selects": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["selects"] += 1

    return counter


# --------------------------------------------------------------------------- #
#  Persistencia append-only + atomicidad con currencies
# --------------------------------------------------------------------------- #
def test_save_currencies_appends_history_while_keeping_latest_snapshot(history_db):
    _, factory = history_db
    service = DollarService()

    currency_repository.save_currencies_to_db([
        service.createCurrency(
            "USD",
            "Dólar",
            50.0,
            c.BCV_NAME,
            variant=c.VARIANT_NA,
            market_type=c.MARKET_TYPE_OFFICIAL,
            source_date="2026-12-28",
        )
    ])
    currency_repository.save_currencies_to_db([
        service.createCurrency(
            "USD",
            "Dólar",
            55.0,
            c.BCV_NAME,
            variant=c.VARIANT_NA,
            market_type=c.MARKET_TYPE_OFFICIAL,
            source_date="2026-12-29",
        )
    ])
    currency_repository.save_currencies_to_db([
        service.createCurrency(
            "USD",
            "Dólar",
            66.0,
            c.BCV_NAME,
            variant=c.VARIANT_NA,
            market_type=c.MARKET_TYPE_OFFICIAL,
            source_date="2026-12-30",
        )
    ])

    with factory() as session:
        latest_rows = session.query(Currency).all()
        history_rows = (
            session.query(CurrencyHistory)
            .order_by(CurrencyHistory.id.asc())
            .all()
        )

    assert len(latest_rows) == 1
    assert latest_rows[0].value == 66.0
    assert latest_rows[0].change == pytest.approx(20.0)
    assert latest_rows[0].source_date == "2026-12-30"

    assert len(history_rows) == 3
    assert [(r.value, round(r.change, 4), r.source_date) for r in history_rows] == [
        (50.0, 0.0, "2026-12-28"),
        (55.0, 10.0, "2026-12-29"),
        (66.0, 20.0, "2026-12-30"),
    ]
    assert all(r.recorded_at.tzinfo is None for r in history_rows)


def test_save_currencies_is_atomic_on_commit_failure(history_db):
    _, factory = history_db
    service = DollarService()

    def _failing_session():
        sess = factory()
        sess.commit = lambda: (_ for _ in ()).throw(RuntimeError("boom"))  # type: ignore[method-assign]
        return sess

    with patch("api.db.session.SessionLocal", side_effect=_failing_session):
        with pytest.raises(RuntimeError, match="boom"):
            currency_repository.save_currencies_to_db([
                service.createCurrency(
                    "USD",
                    "Dólar",
                    50.0,
                    c.BCV_NAME,
                    market_type=c.MARKET_TYPE_OFFICIAL,
                )
            ])

    with factory() as session:
        assert session.query(Currency).count() == 0
        assert session.query(CurrencyHistory).count() == 0


# --------------------------------------------------------------------------- #
#  Endpoint GET /api/v1/venezuela/history: filtros, paginación y fechas
# --------------------------------------------------------------------------- #
def _seed_history(factory):
    with factory() as session:
        catalog = db_seed.ensure_reference_catalog(session)
        session.add_all([
            CurrencyHistory(
                country_code="VE",
                currency_id=catalog.currency_ids["USD"],
                platform_id=catalog.platform_ids[c.BCV_NAME],
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_OFFICIAL,
                value=50.0,
                change=0.0,
                source_date="2026-12-26",
                recorded_at=datetime(2026, 12, 26, 10, 0, 0),
            ),
            CurrencyHistory(
                country_code="VE",
                currency_id=catalog.currency_ids["USD"],
                platform_id=catalog.platform_ids[c.BCV_NAME],
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_OFFICIAL,
                value=55.0,
                change=10.0,
                source_date="2026-12-27",
                recorded_at=datetime(2026, 12, 27, 10, 0, 0),
            ),
            CurrencyHistory(
                country_code="VE",
                currency_id=catalog.currency_ids["USDT"],
                platform_id=catalog.platform_ids[c.BINANCE_NAME],
                variant=c.VARIANT_BUY,
                market_type=c.MARKET_TYPE_PARALLEL,
                value=60.0,
                change=0.0,
                source_date=None,
                recorded_at=datetime(2026, 12, 28, 12, 0, 0),
            ),
            CurrencyHistory(
                country_code="VE",
                currency_id=catalog.currency_ids["USD"],
                platform_id=catalog.platform_ids[c.DOLARAPI_NAME],
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_PARALLEL,
                value=61.0,
                change=1.5,
                source_date=None,
                recorded_at=datetime(2026, 12, 28, 15, 0, 0),
            ),
            CurrencyHistory(
                country_code="VE",
                currency_id=catalog.currency_ids["USD"],
                platform_id=catalog.platform_ids[c.EXCHANGE_MONITOR_NAME],
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_NA,
                value=62.0,
                change=0.0,
                source_date="2026-12-28 16:00",
                recorded_at=datetime(2026, 12, 28, 16, 0, 0),
            ),
        ])
        session.commit()


def test_history_endpoint_pagination_ordering_and_zero_n_plus_one(history_db):
    engine, factory = history_db
    _seed_history(factory)
    client = TestClient(main.app)

    counter = _count_selects(engine)
    resp = client.get(HISTORY_URL, params={"page": 1, "size": 2})

    assert resp.status_code == 200
    assert counter["selects"] <= 2  # 1 COUNT + 1 SELECT con JOINs
    body = resp.json()
    assert body["status"] == c.STATUS_OK_MSG
    assert body["meta"] == {"page": 1, "size": 2, "total": 5, "total_pages": 3}
    assert [item["value"] for item in body["data"]] == [62.0, 61.0]
    assert body["data"][0]["market_type"] is None  # 'na' serializa como null
    assert body["data"][0]["platform_img"] == c.EXCHANGE_MONITOR_LOGO_URL

    page3 = client.get(HISTORY_URL, params={"page": 3, "size": 2}).json()
    assert page3["meta"] == {"page": 3, "size": 2, "total": 5, "total_pages": 3}
    assert [item["value"] for item in page3["data"]] == [50.0]

    out_of_range = client.get(HISTORY_URL, params={"page": 10, "size": 2})
    assert out_of_range.status_code == 200
    assert out_of_range.json()["data"] == []
    assert out_of_range.json()["meta"] == {
        "page": 10,
        "size": 2,
        "total": 5,
        "total_pages": 3,
    }


def test_history_endpoint_empty_db_returns_zero_total_pages(history_db):
    _ = history_db
    client = TestClient(main.app)
    resp = client.get(HISTORY_URL)
    assert resp.status_code == 200
    assert resp.json()["data"] == []
    assert resp.json()["meta"] == {"page": 1, "size": 10, "total": 0, "total_pages": 0}


def test_history_endpoint_filters_by_slug_name_code_variant_and_market_type(history_db):
    _, factory = history_db
    _seed_history(factory)
    client = TestClient(main.app)

    # Filtro por slug case-insensitive
    by_slug = client.get(HISTORY_URL, params={"platform": "BCV", "code": "usd"})
    assert by_slug.status_code == 200
    assert [item["value"] for item in by_slug.json()["data"]] == [55.0, 50.0]

    # Filtro por nombre completo de plataforma case-insensitive
    by_name = client.get(
        HISTORY_URL,
        params={"platform": "banco central de venezuela"},
    )
    assert by_name.status_code == 200
    assert [item["value"] for item in by_name.json()["data"]] == [55.0, 50.0]

    # Filtro por variant + market_type
    by_variant = client.get(
        HISTORY_URL,
        params={"variant": "buy", "market_type": "parallel"},
    )
    assert by_variant.status_code == 200
    assert len(by_variant.json()["data"]) == 1
    assert by_variant.json()["data"][0]["code"] == "USDT"
    assert by_variant.json()["data"][0]["platform"] == c.BINANCE_NAME


def test_history_endpoint_normalizes_aware_and_naive_datetimes(history_db):
    _, factory = history_db
    _seed_history(factory)
    client = TestClient(main.app)

    # 2026-12-28T16:00:00Z == 2026-12-28 12:00:00 America/Caracas (-04:00)
    # 2026-12-28T19:00:00Z == 2026-12-28 15:00:00 America/Caracas (-04:00)
    resp = client.get(
        HISTORY_URL,
        params={
            "start_date": "2026-12-28T16:00:00Z",
            "end_date": "2026-12-28T19:00:00Z",
        },
    )
    assert resp.status_code == 200
    assert [item["value"] for item in resp.json()["data"]] == [61.0, 60.0]

    # Un naive Caracas 2026-12-28T14:00:00 es ANTERIOR a 2026-12-28T19:00:00Z (15:00 Caracas)
    # y POSTERIOR a 2026-12-28T16:00:00Z (12:00 Caracas) -> no debe lanzar TypeError
    mixed = client.get(
        HISTORY_URL,
        params={
            "start_date": "2026-12-28T14:00:00",
            "end_date": "2026-12-28T19:00:00Z",
        },
    )
    assert mixed.status_code == 200
    assert [item["value"] for item in mixed.json()["data"]] == [61.0]

    # start_date (aware UTC -> 16:00 Caracas) > end_date (naive -> 15:00 Caracas) => 422
    invalid_range = client.get(
        HISTORY_URL,
        params={
            "start_date": "2026-12-28T20:00:00Z",
            "end_date": "2026-12-28T15:00:00",
        },
    )
    assert invalid_range.status_code == 422


def test_history_endpoint_validates_query_parameters(history_db):
    _ = history_db
    client = TestClient(main.app)

    assert client.get(HISTORY_URL, params={"page": 0}).status_code == 422
    assert client.get(HISTORY_URL, params={"size": 101}).status_code == 422
    assert client.get(HISTORY_URL, params={"variant": "invalid"}).status_code == 422
    assert client.get(HISTORY_URL, params={"market_type": "black"}).status_code == 422


# --------------------------------------------------------------------------- #
#  Migración Alembic 0004 -> 0005 (upgrade, check y downgrade)
# --------------------------------------------------------------------------- #
def test_alembic_0005_upgrade_check_and_downgrade(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'history_migration.db'}"
    env = {"DATABASE_URL": db_url, "PATH": os.environ.get("PATH", "")}

    up_0004 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "0004_normalize_schema_and_market_type"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert up_0004.returncode == 0, up_0004.stderr

    up_head = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert up_head.returncode == 0, up_head.stderr

    check = subprocess.run(
        [sys.executable, "-m", "alembic", "check"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert check.returncode == 0, check.stderr
    assert "No new upgrade operations detected" in (check.stdout + check.stderr)

    engine = create_engine(db_url)
    with engine.connect() as conn:
        insp = inspect(conn)
        assert "currency_history" in insp.get_table_names()
        indexes = {idx["name"] for idx in insp.get_indexes("currency_history")}
        assert "ix_currency_history_lookup" in indexes
        assert "ix_currency_history_recorded_at" in indexes
        assert not insp.get_unique_constraints("currency_history")

    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0004_normalize_schema_and_market_type"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert down.returncode == 0, down.stderr

    with engine.connect() as conn:
        assert "currency_history" not in inspect(conn).get_table_names()
