"""Tests de esquema normalizado, migración 0004 y contrato Option A (issues #73 y #74)."""
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.main as main
from api.models.bd_currency import Base, Country, Currency, CurrencyType, Platform
from api.schemas.schemas import CurrencySchema
from api.db import session as db_session
from api.db import seed as db_seed
from api.db.repositories import currency_repository
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c


REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def normalized_db(monkeypatch):
    """BD SQLite en memoria con esquema normalizado completo y SessionLocal parcheado."""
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
#  Estructura de tablas y constraints CHECK / UNIQUE
# --------------------------------------------------------------------------- #
def test_normalized_tables_exist_and_platform_dates_removed(normalized_db):
    engine, _ = normalized_db
    tables = set(inspect(engine).get_table_names())
    assert {"currency_types", "countries", "platforms", "currencies", "app_settings"}.issubset(tables)
    assert "platform_dates" not in tables


def test_check_constraints_reject_invalid_enums(normalized_db):
    _, factory = normalized_db
    session = factory()
    try:
        catalog = db_seed.ensure_reference_catalog(session)
        session.commit()

        # asset_type inválido
        session.add(CurrencyType(code="XRP", name="Ripple", asset_type="token"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # variant inválido (ej. 'oficial' ya no pertenece a variant)
        session.add(
            Currency(
                country_code="VE",
                currency_id=catalog.currency_ids["USD"],
                platform_id=catalog.platform_ids[c.DOLARAPI_NAME],
                variant="oficial",
                market_type=c.MARKET_TYPE_OFFICIAL,
                value=100.0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        # market_type inválido
        session.add(
            Currency(
                country_code="VE",
                currency_id=catalog.currency_ids["USD"],
                platform_id=catalog.platform_ids[c.DOLARAPI_NAME],
                variant=c.VARIANT_NA,
                market_type="black",
                value=100.0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    finally:
        session.close()


def test_five_tuple_allows_dolarapi_official_and_parallel_and_multi_country(normalized_db):
    _, factory = normalized_db
    service = DollarService()

    currency_repository.save_currencies_to_db([
        service.createCurrency(
            "USD", "Dólar", 100.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_OFFICIAL
        ),
        service.createCurrency(
            "USD", "Dólar", 120.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_PARALLEL
        ),
        service.createCurrency(
            "USDT", "Tether", 1100.0, c.BINANCE_NAME, variant=c.VARIANT_BUY, market_type=c.MARKET_TYPE_PARALLEL, country_code="AR"
        ),
        service.createCurrency(
            "USDT", "Tether", 130.0, c.BINANCE_NAME, variant=c.VARIANT_BUY, market_type=c.MARKET_TYPE_PARALLEL, country_code="VE"
        ),
    ])
    # Segunda corrida actualiza cada serie contra sí misma sin colisiones
    currency_repository.save_currencies_to_db([
        service.createCurrency(
            "USD", "Dólar", 110.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_OFFICIAL
        ),
        service.createCurrency(
            "USD", "Dólar", 150.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_PARALLEL
        ),
    ])

    dolarapi_rows = service._fetch_saved_for_platform(c.DOLARAPI_NAME)
    by_market = {row["market_type"]: row for row in dolarapi_rows}
    assert set(by_market) == {c.MARKET_TYPE_OFFICIAL, c.MARKET_TYPE_PARALLEL}
    assert by_market[c.MARKET_TYPE_OFFICIAL]["value"] == 110.0
    assert by_market[c.MARKET_TYPE_OFFICIAL]["change"] == pytest.approx(10.0)
    assert by_market[c.MARKET_TYPE_PARALLEL]["value"] == 150.0
    assert by_market[c.MARKET_TYPE_PARALLEL]["change"] == pytest.approx(25.0)


@pytest.mark.asyncio
async def test_live_roc_keys_by_five_tuple(normalized_db):
    _ = normalized_db
    service = DollarService()

    currency_repository.save_currencies_to_db([
        service.createCurrency(
            "USD", "Dólar", 100.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_OFFICIAL
        ),
        service.createCurrency(
            "USD", "Dólar", 200.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_PARALLEL
        ),
    ])

    live = await service.calculate_live_changes([
        service.createCurrency(
            "USD", "Dólar", 110.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_OFFICIAL
        ),
        service.createCurrency(
            "USD", "Dólar", 180.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_PARALLEL
        ),
    ])
    by_market = {cur.market_type: cur.change for cur in live}
    assert by_market[c.MARKET_TYPE_OFFICIAL] == pytest.approx(10.0)
    assert by_market[c.MARKET_TYPE_PARALLEL] == pytest.approx(-10.0)


# --------------------------------------------------------------------------- #
#  Zero N+1 (joinedload) y resolución de logo desde Platform.logo_url
# --------------------------------------------------------------------------- #
@pytest.mark.asyncio
async def test_db_reads_issue_single_joined_query_and_resolve_platform_logo(normalized_db):
    engine, factory = normalized_db
    service = DollarService()

    currency_repository.save_currencies_to_db([
        service.createCurrency("USD", "Dólar", 50.0, c.BCV_NAME, market_type=c.MARKET_TYPE_OFFICIAL, source_date="2026-12-28"),
        service.createCurrency("EUR", "Euro", 55.0, c.BCV_NAME, market_type=c.MARKET_TYPE_OFFICIAL, source_date="2026-12-28"),
        service.createCurrency("CNY", "Yuan", 7.0, c.BCV_NAME, market_type=c.MARKET_TYPE_OFFICIAL, source_date="2026-12-28"),
        service.createCurrency("USDT", "Tether", 60.0, c.BINANCE_NAME, variant=c.VARIANT_BUY, market_type=c.MARKET_TYPE_PARALLEL),
        service.createCurrency("USDC", "USD Coin", 59.0, c.BINANCE_NAME, variant=c.VARIANT_SELL, market_type=c.MARKET_TYPE_PARALLEL),
    ])

    # Cambiamos logo_url en BD para confirmar que se resuelve desde Platform y no de Constants
    custom_logo = "https://blob.example.com/bcv-custom.png"
    with factory() as session:
        bcv = session.query(Platform).filter(Platform.name == c.BCV_NAME).one()
        bcv.logo_url = custom_logo
        session.commit()

    counter = _count_selects(engine)
    rows = await service.getSavedCurrencies()
    assert counter["selects"] == 1
    assert len(rows) == 5

    bcv_rows = [r for r in rows if r["platform"] == c.BCV_NAME]
    assert all(r["platform_img"] == custom_logo for r in bcv_rows)

    stored_bcv = await service.get_stored_bcv_data()
    assert stored_bcv["date"] == "2026-12-28"
    assert len(stored_bcv["currencies"]) == 3


# --------------------------------------------------------------------------- #
#  Serialización JSON: market_type='na' -> null
# --------------------------------------------------------------------------- #
def test_market_type_na_serializes_as_null_in_json():
    service = DollarService()
    cur = service.createCurrency("USD", "Dólar", 100.0, c.BCV_NAME, market_type=c.MARKET_TYPE_NA)

    serialized = service.serialize_with_image(cur)
    assert serialized["market_type"] is None

    schema = CurrencySchema(**serialized)
    assert schema.model_dump()["market_type"] is None

    official = service.createCurrency("USD", "Dólar", 100.0, c.BCV_NAME, market_type=c.MARKET_TYPE_OFFICIAL)
    assert service.serialize_with_image(official)["market_type"] == "official"


def test_saved_currencies_endpoint_returns_null_when_market_type_na(normalized_db, monkeypatch):
    _ = normalized_db
    service = DollarService()
    currency_repository.save_currencies_to_db([
        service.createCurrency("USD", "Dólar", 100.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_NA),
        service.createCurrency("USD", "Dólar", 105.0, c.DOLARAPI_NAME, variant=c.VARIANT_NA, market_type=c.MARKET_TYPE_OFFICIAL),
    ])

    client = TestClient(main.app)
    resp = client.post(f"{c.API_V1_STR}/venezuela/saved-currencies", json={"markets": {"dolarapi": "bd-todas"}})
    assert resp.status_code == 200
    items = resp.json()["data"]
    assert len(items) == 2
    assert {item["market_type"] for item in items} == {None, "official"}


# --------------------------------------------------------------------------- #
#  Migración Alembic 0003 -> 0004 (backfill + check + downgrade)
# --------------------------------------------------------------------------- #
def test_alembic_0004_backfill_check_and_downgrade(tmp_path):
    db_url = f"sqlite:///{tmp_path / 'normalize_backfill.db'}"
    env = {"DATABASE_URL": db_url, "PATH": os.environ.get("PATH", "")}

    up_0003 = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "0003_add_app_settings_table"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert up_0003.returncode == 0, up_0003.stderr

    engine = create_engine(db_url)
    with engine.begin() as conn:
        for row_id, code, name, platform, variant, value in [
            (1, "USD", "Dolar", c.BCV_NAME, "na", 50.0),
            (2, "EUR", "Euro", c.BCV_NAME, "na", 54.0),
            (3, "USDT", "Tether-Buy", c.BINANCE_NAME, "buy", 60.0),
            (4, "USDT", "Tether-Sell", c.BINANCE_NAME, "sell", 62.0),
            (5, "USD", "Oficial", c.DOLARAPI_NAME, "oficial", 50.5),
            (6, "USD", "Paralelo", c.DOLARAPI_NAME, "paralelo", 61.5),
            (7, "em", "Exchange Monitor", c.EXCHANGE_MONITOR_NAME, "na", 63.0),
            (8, "average", "Promedio", c.EXCHANGE_MONITOR_NAME, "na", 58.0),
        ]:
            conn.execute(
                text(
                    'INSERT INTO currencies (id, code, name, platform, variant, value, change, "createDate", "updateDate") '
                    "VALUES (:id, :code, :name, :platform, :variant, :value, 0.0, '2026-12-27', '2026-12-27')"
                ),
                {"id": row_id, "code": code, "name": name, "platform": platform, "variant": variant, "value": value},
            )
        conn.execute(
            text(
                'INSERT INTO platform_dates (platform, date, "createDate", "updateDate") '
                "VALUES (:p, :d, '2026-12-27', '2026-12-27')"
            ),
            {"p": c.BCV_NAME, "d": "2026-12-27T00:00:00-04:00"},
        )
        conn.execute(
            text(
                'INSERT INTO platform_dates (platform, date, "createDate", "updateDate") '
                "VALUES (:p, :d, '2026-12-27', '2026-12-27')"
            ),
            {"p": c.EXCHANGE_MONITOR_NAME, "d": "2026-12-27 12:00:00"},
        )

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

    with engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert "platform_dates" not in tables
        assert {"currency_types", "countries", "platforms", "currencies"}.issubset(tables)

        rows = conn.execute(
            text(
                "SELECT cur.id, cur.country_code, ct.code, ct.name, p.name, "
                "cur.variant, cur.market_type, cur.value, cur.source_date "
                "FROM currencies cur "
                "JOIN currency_types ct ON cur.currency_id = ct.id "
                "JOIN platforms p ON cur.platform_id = p.id "
                "ORDER BY cur.id"
            )
        ).fetchall()

    by_id = {row[0]: row[1:] for row in rows}
    assert len(by_id) == 8
    assert by_id[1] == ("VE", "USD", "Dólar", c.BCV_NAME, "na", "official", 50.0, "2026-12-27T00:00:00-04:00")
    assert by_id[3] == ("VE", "USDT", "Tether", c.BINANCE_NAME, "buy", "parallel", 60.0, None)
    assert by_id[5] == ("VE", "USD", "Dólar", c.DOLARAPI_NAME, "na", "official", 50.5, None)
    assert by_id[6] == ("VE", "USD", "Dólar", c.DOLARAPI_NAME, "na", "parallel", 61.5, None)
    assert by_id[7] == ("VE", "USD", "Dólar", c.EXCHANGE_MONITOR_NAME, "na", "parallel", 63.0, "2026-12-27 12:00:00")
    assert by_id[8] == ("VE", "USD", "Dólar", c.EXCHANGE_MONITOR_NAME, "average", "parallel", 58.0, "2026-12-27 12:00:00")

    # Downgrade revierte exactamente a 0003 restaurando platform_dates y columnas legacy
    down = subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0003_add_app_settings_table"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert down.returncode == 0, down.stderr

    with engine.connect() as conn:
        tables_after = set(inspect(conn).get_table_names())
        assert "platform_dates" in tables_after
        assert "platforms" not in tables_after
        restored = conn.execute(
            text("SELECT id, code, platform, variant FROM currencies ORDER BY id")
        ).fetchall()
        restored_dates = dict(conn.execute(text("SELECT platform, date FROM platform_dates")).fetchall())

    assert len(restored) == 8
    restored_by_id = {r[0]: (r[1], r[2], r[3]) for r in restored}
    assert restored_by_id[5] == ("USD", c.DOLARAPI_NAME, "oficial")
    assert restored_by_id[6] == ("USD", c.DOLARAPI_NAME, "paralelo")
    assert restored_by_id[7] == ("em", c.EXCHANGE_MONITOR_NAME, "na")
    assert restored_by_id[8] == ("average", c.EXCHANGE_MONITOR_NAME, "na")
    assert restored_dates[c.BCV_NAME] == "2026-12-27T00:00:00-04:00"
    assert restored_dates[c.EXCHANGE_MONITOR_NAME] == "2026-12-27 12:00:00"
