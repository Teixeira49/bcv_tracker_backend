"""Issue #191: verifica que DollarService delega persistencia y lecturas al CurrencyRepository inyectado."""

import asyncio
from typing import Any, Dict, List, Optional, Tuple

import pytest

from api.db import session as db_session
from api.models.bd_currency import Currency
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c


class FakeCurrencyRepository:
    """Repositorio doble de prueba que registra llamadas sin abrir sesiones ORM."""

    def __init__(
        self,
        saved_rows: Optional[List[Currency]] = None,
        latest_values: Optional[Dict[Tuple[str, str, str, str, str], float]] = None,
    ) -> None:
        self.saved_rows = saved_rows or []
        self.latest_values = latest_values or {}
        self.save_calls: List[List[Currency]] = []
        self.fetch_calls: List[Dict[str, Any]] = []
        self.latest_calls: List[List[Currency]] = []

    def save_currencies(self, currencies: List[Currency]) -> None:
        self.save_calls.append(list(currencies))

    def fetch_saved_currencies(
        self,
        platforms: Optional[List[str]] = None,
        *,
        dollar_only: bool = False,
        country_code: Optional[str] = None,
        session: Any = None,
    ) -> List[Currency]:
        self.fetch_calls.append(
            {
                "platforms": platforms,
                "dollar_only": dollar_only,
                "country_code": country_code,
                "session": session,
            }
        )
        return list(self.saved_rows)

    def get_latest_values_by_keys(
        self, currencies: List[Currency]
    ) -> Dict[Tuple[str, str, str, str, str], float]:
        self.latest_calls.append(list(currencies))
        return dict(self.latest_values)


def _forbid_session_local() -> Any:
    raise AssertionError(
        "SessionLocal must not be called when fake repository is injected"
    )


def _make_currency(service: DollarService, value: float = 110.0) -> Currency:
    cur = service.createCurrency(
        code="USD",
        name="Dólar",
        value=value,
        platform=c.BCV_NAME,
        variant=c.VARIANT_NA,
        market_type=c.MARKET_TYPE_OFFICIAL,
        country_code=c.DEFAULT_COUNTRY_CODE,
    )
    cur.id = 42
    return cur


def test_dollar_service_delegates_save_and_reads_to_injected_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(db_session, "SessionLocal", _forbid_session_local)

    helper_service = DollarService()
    sample = _make_currency(helper_service, value=110.0)
    key = (
        c.DEFAULT_COUNTRY_CODE,
        "USD",
        c.BCV_NAME,
        c.VARIANT_NA,
        c.MARKET_TYPE_OFFICIAL,
    )
    fake_repo = FakeCurrencyRepository(
        saved_rows=[sample],
        latest_values={key: 100.0},
    )
    service = DollarService(currency_repository=fake_repo)  # type: ignore[arg-type]

    save_result = asyncio.run(service.save_currencies_to_db_async([sample]))
    assert save_result["updated_count"] == 1
    assert fake_repo.save_calls == [[sample]]

    saved_rows = asyncio.run(service.getSavedCurrencies(platforms=[c.BCV_NAME]))
    assert len(saved_rows) == 1
    assert saved_rows[0]["id"] == 42
    assert saved_rows[0]["code"] == "USD"
    assert fake_repo.fetch_calls == [
        {
            "platforms": [c.BCV_NAME],
            "dollar_only": False,
            "country_code": None,
            "session": None,
        }
    ]

    processed = asyncio.run(service.calculate_live_changes([sample]))
    assert fake_repo.latest_calls == [[sample]]
    assert processed[0].change == pytest.approx(10.0)


def test_save_currencies_to_db_async_empty_skips_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(db_session, "SessionLocal", _forbid_session_local)

    fake_repo = FakeCurrencyRepository()
    service = DollarService(currency_repository=fake_repo)  # type: ignore[arg-type]

    result = asyncio.run(service.save_currencies_to_db_async([]))
    assert result["updated_count"] == 0
    assert fake_repo.save_calls == []
