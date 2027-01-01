"""Issue #27: eliminar el N+1 en ``calculate_live_changes``.

Estos tests fijan el contrato:

- El número de consultas SELECT es **constante (1)** (JOIN único sobre la clave
  de 5 ejes) e independiente de la cantidad de monedas.
- El ROC calculado por moneda es correcto (valor previo de su 5-tupla) y
  degrada a ``0.0`` cuando no hay valor previo en la BD.
"""
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.models.bd_currency import Base, Currency
from api.db import session as db_session
from api.db import seed as db_seed
from api.db.repositories import currency_repository
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c


@pytest.fixture
def seeded_session_factory(monkeypatch):
    """SessionLocal ligado a una BD SQLite en memoria con valores previos."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", factory)

    seed = factory()
    try:
        catalog = db_seed.ensure_reference_catalog(seed)
        seed.add_all([
            Currency(
                country_code="VE",
                currency_id=catalog.currency_ids["USD"],
                platform_id=catalog.platform_ids[c.BCV_NAME],
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_OFFICIAL,
                value=100.0,
            ),
            Currency(
                country_code="VE",
                currency_id=catalog.currency_ids["EUR"],
                platform_id=catalog.platform_ids[c.BCV_NAME],
                variant=c.VARIANT_NA,
                market_type=c.MARKET_TYPE_OFFICIAL,
                value=200.0,
            ),
            Currency(
                country_code="VE",
                currency_id=catalog.currency_ids["USDT"],
                platform_id=catalog.platform_ids[c.BINANCE_NAME],
                variant=c.VARIANT_BUY,
                market_type=c.MARKET_TYPE_PARALLEL,
                value=40.0,
            ),
        ])
        seed.commit()
    finally:
        seed.close()

    return engine, factory


def _count_selects(engine):
    """Cuenta las sentencias SELECT ejecutadas contra el engine."""
    counter = {"selects": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["selects"] += 1

    return counter


@pytest.mark.asyncio
async def test_calculate_live_changes_issues_single_query(seeded_session_factory):
    """Con N monedas se ejecuta una sola consulta JOIN (no N)."""
    engine, _ = seeded_session_factory

    service = DollarService()
    live = [
        service.createCurrency("USD", "Dólar", 110.0, c.BCV_NAME, market_type=c.MARKET_TYPE_OFFICIAL),
        service.createCurrency("EUR", "Euro", 200.0, c.BCV_NAME, market_type=c.MARKET_TYPE_OFFICIAL),
        service.createCurrency("USDT", "Tether", 50.0, c.BINANCE_NAME, variant=c.VARIANT_BUY, market_type=c.MARKET_TYPE_PARALLEL),
    ]

    counter = _count_selects(engine)
    await service.calculate_live_changes(live)

    assert counter["selects"] == 1


@pytest.mark.asyncio
async def test_calculate_live_changes_computes_roc_per_currency(seeded_session_factory):
    """El ROC por moneda usa su valor previo; sin base previa degrada a 0.0."""
    _ = seeded_session_factory

    service = DollarService()
    live = [
        service.createCurrency("USD", "Dólar", 110.0, c.BCV_NAME, market_type=c.MARKET_TYPE_OFFICIAL),
        service.createCurrency("EUR", "Euro", 150.0, c.BCV_NAME, market_type=c.MARKET_TYPE_OFFICIAL),
        service.createCurrency("USDT", "Tether", 50.0, c.BINANCE_NAME, variant=c.VARIANT_BUY, market_type=c.MARKET_TYPE_PARALLEL),
        service.createCurrency("BTC", "Bitcoin", 999.0, c.YADIO_NAME, market_type=c.MARKET_TYPE_PARALLEL),
    ]

    result = await service.calculate_live_changes(live)
    changes = {(cur.code, cur.platform): cur.change for cur in result}

    assert changes[("USD", c.BCV_NAME)] == pytest.approx(10.0)
    assert changes[("EUR", c.BCV_NAME)] == pytest.approx(-25.0)
    assert changes[("USDT", c.BINANCE_NAME)] == pytest.approx(25.0)
    assert changes[("BTC", c.YADIO_NAME)] == 0.0
