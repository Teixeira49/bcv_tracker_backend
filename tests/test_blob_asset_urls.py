"""Tests para Issue #75: URLs públicas de Vercel Blob para plataformas, monedas y países."""

import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.main as main
from api.models.bd_currency import Base, Country, CurrencyType, Platform
from api.db import session as db_session
from api.db import seed as db_seed
from api.db.repositories import currency_repository
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c


REPO_ROOT = Path(__file__).resolve().parent.parent
BLOB_BASE = c.ASSETS_BASE_URL


@pytest.fixture
def isolated_blob_db(monkeypatch):
    """BD SQLite en memoria con ``SessionLocal`` parcheado."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", factory)
    return engine, factory


def test_all_asset_constants_point_to_vercel_blob():
    """Ninguna constante de logo/icono/bandera apunta a hosts de terceros heredados."""
    platform_urls = {
        c.BCV_SLUG: c.BCV_LOGO_URL,
        c.YADIO_SLUG: c.YADIO_LOGO_URL,
        c.BINANCE_SLUG: c.BINANCE_LOGO_URL,
        c.BYBIT_SLUG: c.BYBIT_LOGO_URL,
        c.OKX_SLUG: c.OKX_LOGO_URL,
        c.BITGET_SLUG: c.BITGET_LOGO_URL,
        c.AIRTM_SLUG: c.AIRTM_LOGO_URL,
        c.DOLARAPI_SLUG: c.DOLARAPI_LOGO_URL,
        c.EXCHANGE_MONITOR_SLUG: c.EXCHANGE_MONITOR_LOGO_URL,
    }
    assert len(platform_urls) == 9
    for slug, url in platform_urls.items():
        assert url == f"{BLOB_BASE}/platforms/{slug}.png"

    expected_codes = {"VES", "USD", "EUR", "CNY", "TRY", "RUB", "BTC", "USDT", "USDC"}
    assert set(c.CURRENCY_ICON_URLS.keys()) == expected_codes
    for code, url in c.CURRENCY_ICON_URLS.items():
        assert url == f"{BLOB_BASE}/currencies/{code.lower()}.png"

    assert c.COUNTRY_FLAG_URLS == {"VE": f"{BLOB_BASE}/countries/ve.svg"}


def test_ensure_reference_catalog_seeds_blob_urls(isolated_blob_db):
    """ensure_reference_catalog rellena logo_url, icon_url y flag_url con Vercel Blob."""
    _, factory = isolated_blob_db
    session = factory()
    try:
        db_seed.ensure_reference_catalog(session)
        session.commit()

        platforms = session.query(Platform).all()
        assert len(platforms) == 9
        for plat in platforms:
            assert plat.logo_url == f"{BLOB_BASE}/platforms/{plat.slug}.png"

        currency_types = session.query(CurrencyType).all()
        assert len(currency_types) == 9
        for ct in currency_types:
            assert ct.icon_url == f"{BLOB_BASE}/currencies/{ct.code.lower()}.png"

        ve = session.query(Country).filter_by(code="VE").one()
        assert ve.flag_url == f"{BLOB_BASE}/countries/ve.svg"
    finally:
        session.close()


def test_saved_currencies_and_history_expose_blob_urls(isolated_blob_db):
    """saved-currencies y history devuelven platform_img, currency_icon y country_flag."""
    service = DollarService()
    currency_repository.save_currencies_to_db([
        service.createCurrency(
            "USD",
            "Dólar",
            50.25,
            c.BCV_NAME,
            variant=c.VARIANT_NA,
            market_type=c.MARKET_TYPE_OFFICIAL,
            source_date="2026-12-28",
        )
    ])

    client = TestClient(main.app)
    saved = client.post(
        f"{c.API_V1_STR}/venezuela/saved-currencies",
        json={"markets": {"bcv": "bd-todas"}},
    )
    assert saved.status_code == 200
    item = saved.json()["data"][0]
    assert item["platform_img"] == f"{BLOB_BASE}/platforms/bcv.png"
    assert item["currency_icon"] == f"{BLOB_BASE}/currencies/usd.png"
    assert item["country_flag"] == f"{BLOB_BASE}/countries/ve.svg"

    hist = client.get(f"{c.API_V1_STR}/venezuela/history?code=USD&platform=bcv")
    assert hist.status_code == 200
    hitem = hist.json()["data"][0]
    assert hitem["platform_img"] == f"{BLOB_BASE}/platforms/bcv.png"
    assert hitem["currency_icon"] == f"{BLOB_BASE}/currencies/usd.png"
    assert hitem["country_flag"] == f"{BLOB_BASE}/countries/ve.svg"


def test_alembic_0006_upgrade_and_downgrade_cycle(tmp_path):
    """Migración 0006 actualiza y revierte URLs limpiamente sobre SQLite."""
    db_file = tmp_path / "test_0006.db"
    env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_file}"}

    def _run_alembic(*args):
        res = subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"alembic {args} failed:\n{res.stdout}\n{res.stderr}"

    _run_alembic("upgrade", "0005_add_currency_history_table")
    _run_alembic("upgrade", "0006_update_blob_asset_urls")

    engine = create_engine(f"sqlite:///{db_file}")
    with engine.connect() as conn:
        bcv_logo = conn.execute(text("SELECT logo_url FROM platforms WHERE slug='bcv'")).scalar_one()
        usd_icon = conn.execute(text("SELECT icon_url FROM currency_types WHERE code='USD'")).scalar_one()
        ve_flag = conn.execute(text("SELECT flag_url FROM countries WHERE code='VE'")).scalar_one()
        assert bcv_logo == f"{BLOB_BASE}/platforms/bcv.png"
        assert usd_icon == f"{BLOB_BASE}/currencies/usd.png"
        assert ve_flag == f"{BLOB_BASE}/countries/ve.svg"

    _run_alembic("downgrade", "0005_add_currency_history_table")
    with engine.connect() as conn:
        bcv_logo = conn.execute(text("SELECT logo_url FROM platforms WHERE slug='bcv'")).scalar_one()
        usd_icon = conn.execute(text("SELECT icon_url FROM currency_types WHERE code='USD'")).scalar_one()
        ve_flag = conn.execute(text("SELECT flag_url FROM countries WHERE code='VE'")).scalar_one()
        assert "encrypted-tbn0.gstatic.com" in bcv_logo
        assert usd_icon is None
        assert ve_flag is None

    _run_alembic("upgrade", "head")
    engine.dispose()
