"""Tests para Issue #156: inclusión del id real de BD en Currency.to_dict()."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.main as main
from api.models.bd_currency import Base, Currency
from api.schemas.schemas import CurrencySchema
from api.db import session as db_session
from api.db import seed as db_seed
from api.db.repositories import currency_repository
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c


SAVED_CURRENCIES_URL = f"{c.API_V1_STR}/venezuela/saved-currencies"


@pytest.fixture
def isolated_db(monkeypatch):
    """BD SQLite en memoria con ``SessionLocal`` parcheado en servicios."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", factory)
    return engine, factory


def test_saved_currencies_endpoint_returns_real_db_id(isolated_db):
    """POST /api/v1/venezuela/saved-currencies devuelve el id entero real de BD."""
    _, factory = isolated_db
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

    session = factory()
    try:
        persisted = session.query(Currency).one()
        expected_id = persisted.id
    finally:
        session.close()

    assert isinstance(expected_id, int)

    client = TestClient(main.app)
    res = client.post(SAVED_CURRENCIES_URL, json={"markets": {"bcv": "bd-todas"}})

    assert res.status_code == 200
    items = res.json()["data"]
    assert len(items) == 1
    assert items[0]["id"] == expected_id
    assert isinstance(items[0]["id"], int)


def test_transient_currency_to_dict_keeps_id_none():
    """Una instancia Currency en memoria (sin persistir en BD) mantiene id=None."""
    service = DollarService()
    transient = service.createCurrency(
        "USD",
        "Dólar",
        50.25,
        c.BCV_NAME,
        variant=c.VARIANT_NA,
        market_type=c.MARKET_TYPE_OFFICIAL,
        source_date="2026-12-28",
    )

    payload = transient.to_dict()
    assert payload["id"] is None

    validated = CurrencySchema(**payload)
    assert validated.id is None
