"""Issue #48: eliminar el N+1 en save_currencies_to_db.

Estos tests fijan el contrato:

- Con el catálogo de referencia cacheado por engine, el número de consultas
  SELECT es **constante (1)** e independiente de la cantidad de monedas.
- El upsert se mantiene: se actualizan las filas existentes (con ROC vs su valor
  previo) y se insertan las nuevas (con ``change = 0.0``).
"""
import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from api.models.bd_currency import Base, Currency, CurrencyType, Platform
from api.db import session as db_session
from api.db import seed as db_seed
from api.db.repositories import currency_repository
from api.utils.constants.constants import Constants as c


@pytest.fixture
def in_memory_db(monkeypatch):
    """SessionLocal ligado a una BD SQLite en memoria compartida."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", factory)
    return engine, factory


def _make(code, name, platform, value):
    return Currency(
        code=code,
        name=name,
        platform=platform,
        value=value,
        market_type=c.MARKET_TYPE_OFFICIAL,
    )


def _count_selects(engine):
    counter = {"selects": 0}

    @event.listens_for(engine, "before_cursor_execute")
    def _before(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            counter["selects"] += 1

    return counter


def test_single_select_regardless_of_count(in_memory_db):
    """Con N monedas se ejecuta una sola consulta de existencia (no N)."""
    engine, _ = in_memory_db

    # Semilla: una fila existente para USD/BCV (calienta catálogo para el engine).
    currency_repository.save_currencies_to_db([_make("USD", "Dólar", c.BCV_NAME, 100.0)])

    counter = _count_selects(engine)
    currency_repository.save_currencies_to_db([
        _make("USD", "Dólar", c.BCV_NAME, 110.0),   # update
        _make("EUR", "Euro", c.BCV_NAME, 50.0),      # insert
        _make("CNY", "Yuan", c.BCV_NAME, 7.0),       # insert
    ])

    assert counter["selects"] == 1


def test_upsert_updates_and_inserts_with_roc(in_memory_db):
    """Actualiza la fila existente (ROC vs valor previo) e inserta las nuevas."""
    _, factory = in_memory_db

    currency_repository.save_currencies_to_db([_make("USD", "Dólar", c.BCV_NAME, 100.0)])

    currency_repository.save_currencies_to_db([
        _make("USD", "Dólar", c.BCV_NAME, 110.0),   # 100 -> 110 = +10%
        _make("EUR", "Euro", c.BCV_NAME, 50.0),      # nuevo -> change 0.0
    ])

    check = factory()
    try:
        usd = (
            check.query(Currency)
            .join(Currency.currency_type)
            .join(Currency.platform_entity)
            .filter(CurrencyType.code == "USD", Platform.name == c.BCV_NAME)
            .one()
        )
        eur = (
            check.query(Currency)
            .join(Currency.currency_type)
            .join(Currency.platform_entity)
            .filter(CurrencyType.code == "EUR", Platform.name == c.BCV_NAME)
            .one()
        )
        assert usd.value == 110.0
        assert usd.change == pytest.approx(10.0)
        assert eur.value == 50.0
        assert eur.change == 0.0
    finally:
        check.close()
