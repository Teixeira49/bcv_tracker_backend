"""Issue #20: parseo del HTML del BCV con un fixture HTML grabado.

El core del BCV es scraping frágil sobre el HTML del portal oficial
(``getCurrenciesByBCV`` / ``getDollarValueByBCV`` en
``api/services/dollar_services.py``). Estos tests fijan el contrato de parseo
usando un fixture HTML grabado (``tests/fixtures/bcv_rates.html``): si el parseo
o los selectores (``ScrappingTags``) cambian y rompen la extracción, fallan.
"""
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c


FIXTURE = (Path(__file__).parent / "fixtures" / "bcv_rates.html").read_bytes()


@pytest.mark.asyncio
async def test_getCurrenciesByBCV_parses_date_and_all_currencies():
    """Extrae la fecha de vigencia y las 5 divisas publicadas (USD, EUR, CNY, TRY, RUB)."""
    service = DollarService()
    service.client.get_content = AsyncMock(return_value=FIXTURE)

    result = await service.getCurrenciesByBCV()

    assert result["date"] == "2026-07-24T00:00:00-04:00"
    by_code = {c_["code"]: c_ for c_ in result["currencies"]}
    assert set(by_code) == {"USD", "EUR", "CNY", "TRY", "RUB"}
    # Valor con coma decimal y ceros de relleno -> float limpio.
    assert by_code["USD"]["value"] == 782.74
    assert by_code["EUR"]["value"] == 850.12
    # El nombre limpio canónico por código (Opción A).
    assert by_code["USD"]["name"] == "Dólar"
    assert by_code["EUR"]["name"] == "Euro"
    assert by_code["USD"]["market_type"] == c.MARKET_TYPE_OFFICIAL
    assert by_code["USD"]["source_date"] == "2026-07-24T00:00:00-04:00"
    # Todas quedan atribuidas al BCV con su logo.
    assert all(item["platform"] == c.BCV_NAME for item in result["currencies"])
    assert all(item["platform_img"] == c.BCV_LOGO_URL for item in result["currencies"])


@pytest.mark.asyncio
async def test_getDollarValueByBCV_parses_only_usd():
    """El endpoint del dólar aísla el bloque id='dolar' y devuelve solo USD."""
    service = DollarService()
    service.client.get_content = AsyncMock(return_value=FIXTURE)

    dollar = await service.getDollarValueByBCV()

    assert dollar["code"] == "USD"
    assert dollar["value"] == 782.74
    assert dollar["platform"] == c.BCV_NAME
    assert dollar["platform_img"] == c.BCV_LOGO_URL


@pytest.mark.asyncio
async def test_getCurrenciesByBCV_without_date_element_degrades_to_none():
    """Si falta el elemento de fecha, ``date`` es None y las divisas se parsean igual."""
    service = DollarService()
    html_sin_fecha = FIXTURE.replace(b"date-display-single", b"otra-clase")
    service.client.get_content = AsyncMock(return_value=html_sin_fecha)

    result = await service.getCurrenciesByBCV()

    assert result["date"] is None
    assert len(result["currencies"]) == 5


@pytest.mark.asyncio
async def test_getCurrenciesByBCV_parses_thousands_separator():
    """Tasas >= 1.000 con punto de miles y coma decimal (ej. EUR '1.012,83000642')."""
    service = DollarService()
    html_miles = FIXTURE.replace(b"850,12000000", b"1.012,83000642")
    service.client.get_content = AsyncMock(return_value=html_miles)

    result = await service.getCurrenciesByBCV()

    by_code = {c_["code"]: c_ for c_ in result["currencies"]}
    assert by_code["EUR"]["value"] == 1012.83000642


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("782,74", 782.74),
        (" 1.012,83000642 ", 1012.83000642),
        ("1.234.567,89", 1234567.89),
        ("1.061.15", 1061.15),
        ("1.234.567.89", 1234567.89),
        ("1,061.15", 1061.15),
        ("782.74", 782.74),
        ("0", 0.0),
    ],
)
def test_formatCuValue_handles_local_and_dot_formats(raw, expected):
    """Soporta coma decimal con miles, múltiples puntos, coma de miles y enteros."""
    from api.utils.helpers.helper import Helper

    assert Helper().formatCuValue(raw) == expected


def test_formatCuValue_invalid_string_raises_value_error():
    """Cadenas no numéricas siguen lanzando ValueError."""
    from api.utils.helpers.helper import Helper

    with pytest.raises(ValueError):
        Helper().formatCuValue("N/A")


@pytest.mark.parametrize("raw", ["NaN", "nan", "Infinity", "-inf"])
def test_formatCuValue_rejects_non_finite_values(raw):
    """Rechaza valores NaN e infinitos para evitar datos corruptos o errores JSON."""
    from api.utils.helpers.helper import Helper

    with pytest.raises(ValueError):
        Helper().formatCuValue(raw)


def test_exchange_monitor_currency_parses_thousands_dot_rate():
    """Exchange Monitor devuelve tasas >= 1.000 con punto de miles (ej. '1.061.15')."""
    service = DollarService()
    item = {
        c.EM_KEY_ID: f"{c.EM_ID_PREFIX}em",
        c.EM_KEY_NAME: "EM",
        c.EM_KEY_NAME_LARGE: "Exchange Monitor",
        c.EM_KEY_RATE: "1.061.15",
    }

    cur = service._build_exchange_monitor_currency(item)

    assert cur.value == 1061.15
    assert cur.platform == c.EXCHANGE_MONITOR_NAME


def test_bcv_uses_lxml_parser_constant():
    """Issue #45: el parser configurado para BeautifulSoup es lxml."""
    assert c.F_HTML == "lxml"
