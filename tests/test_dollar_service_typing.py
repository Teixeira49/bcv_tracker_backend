"""Issue #23: verifica que los type hints clave de DollarService coincidan con la salida real."""

from typing import Any, Dict, List, Optional, Tuple, get_type_hints

from api.models.bd_currency import Currency
from api.services.dollar_services import DollarService, RawDatedRates, SerializedDatedRates


def test_raw_bcv_and_exchange_monitor_return_raw_dated_rates():
    assert get_type_hints(DollarService.get_raw_bcv_currencies)["return"] is RawDatedRates
    assert (
        get_type_hints(DollarService.get_raw_exchange_monitor_currencies)["return"]
        is RawDatedRates
    )


def test_serialized_dated_methods_return_serialized_dated_rates():
    assert get_type_hints(DollarService.getCurrenciesByBCV)["return"] is SerializedDatedRates
    assert (
        get_type_hints(DollarService.getCurrenciesByExchangeMonitor)["return"]
        is SerializedDatedRates
    )
    assert get_type_hints(DollarService.get_stored_bcv_data)["return"] is SerializedDatedRates


def test_market_helpers_and_selection_return_types():
    assert (
        get_type_hints(DollarService._live_market)["return"]
        == Tuple[List[Currency], Optional[str]]
    )
    assert (
        get_type_hints(DollarService._live_market_with_retry)["return"]
        == Tuple[List[Currency], Optional[str]]
    )
    assert get_type_hints(DollarService.update_from_selection)["return"] == Dict[str, Any]
    assert get_type_hints(DollarService.read_from_selection)["return"] == List[Dict[str, Any]]
    assert get_type_hints(DollarService.save_platform_date_async)["return"] is type(None)
