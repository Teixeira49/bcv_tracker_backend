"""Tolerancia a fallos parciales (HTTP 207) y reintento interno en update-currencies."""
import asyncio
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

import api.controller.venezuela_controller as ctrl
import api.main as main
from api.core.errors.exceptions import SourceEmptyError, SourceParsingError, SourceTimeoutError
from api.utils.constants.constants import Constants as c


client = TestClient(main.app, raise_server_exceptions=False)
svc = ctrl.dollar_service
UPDATE = f"{c.API_V1_STR}/venezuela/update-currencies"


def test_partial_failure_returns_207_and_persists_successful_markets(monkeypatch):
    """Si una fuente falla y otra responde, persiste la exitosa y devuelve 207."""
    bcv_currency = svc.createCurrency("USD", "Dolar", 50.0, c.BCV_NAME)
    monkeypatch.setattr(
        svc,
        "get_raw_bcv_currencies",
        AsyncMock(return_value={"date": "2026-12-26", "currencies": [bcv_currency]}),
    )
    airtm_mock = AsyncMock(side_effect=SourceEmptyError(c.AIRTM_NAME))
    monkeypatch.setattr(svc, "get_raw_airtm_currencies", airtm_mock)
    save_mock = AsyncMock(return_value={"message": "ok", "updated_count": 1})
    monkeypatch.setattr(svc, "save_currencies_to_db_async", save_mock)
    save_date_mock = AsyncMock()
    monkeypatch.setattr(svc, "save_platform_date_async", save_date_mock)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    resp = client.put(UPDATE, json={"markets": {"bcv": "todas", "airtm": "todas"}})

    assert resp.status_code == 207
    body = resp.json()
    assert body["status"] == c.STATUS_PARTIAL_MSG
    data = body["data"]
    assert data["updated_count"] == 1
    assert data["succeeded_markets"] == ["bcv"]
    assert len(data["failed_markets"]) == 1
    assert data["failed_markets"][0]["market"] == "airtm"
    assert c.AIRTM_NAME in data["failed_markets"][0]["error"]
    save_mock.assert_awaited_once_with([bcv_currency])
    save_date_mock.assert_awaited_once_with(c.BCV_NAME, "2026-12-26")
    # 1 intento inicial + 1 reintento interno
    assert airtm_mock.await_count == 1 + c.SOURCE_MAX_RETRIES


def test_all_sources_fail_returns_502_without_saving(monkeypatch):
    """Si todas las fuentes fallan, responde 502 y no intenta persistir."""
    monkeypatch.setattr(
        svc,
        "get_raw_airtm_currencies",
        AsyncMock(side_effect=SourceEmptyError(c.AIRTM_NAME)),
    )
    monkeypatch.setattr(
        svc,
        "get_raw_exchange_monitor_currencies",
        AsyncMock(side_effect=SourceParsingError(c.EXCHANGE_MONITOR_NAME, detail="bad float")),
    )
    save_mock = AsyncMock()
    monkeypatch.setattr(svc, "save_currencies_to_db_async", save_mock)
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    resp = client.put(UPDATE, json={"markets": {"airtm": "todas", "exchange_monitor": "own+monitor"}})

    assert resp.status_code == 502
    save_mock.assert_not_awaited()
    msg = resp.json()["message"]
    assert "airtm" in msg
    assert "exchange_monitor" in msg


def test_single_source_timeout_preserves_408(monkeypatch):
    """Si la única fuente solicitada da timeout, conserva 408 y no reintenta."""
    airtm_mock = AsyncMock(side_effect=SourceTimeoutError(c.AIRTM_NAME))
    monkeypatch.setattr(svc, "get_raw_airtm_currencies", airtm_mock)
    save_mock = AsyncMock()
    monkeypatch.setattr(svc, "save_currencies_to_db_async", save_mock)
    sleep_mock = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep_mock)

    resp = client.put(UPDATE, json={"markets": {"airtm": "todas"}})

    assert resp.status_code == 408
    save_mock.assert_not_awaited()
    assert airtm_mock.await_count == 1
    sleep_mock.assert_not_awaited()


def test_unhandled_internal_exception_is_sanitized_in_207(monkeypatch):
    """Excepciones internas no controladas no filtran str(exc) al cliente."""
    bcv_currency = svc.createCurrency("USD", "Dolar", 50.0, c.BCV_NAME)
    monkeypatch.setattr(
        svc,
        "get_raw_bcv_currencies",
        AsyncMock(return_value={"date": "2026-12-26", "currencies": [bcv_currency]}),
    )
    monkeypatch.setattr(
        svc,
        "get_raw_airtm_currencies",
        AsyncMock(side_effect=RuntimeError("secret sql path /var/lib/db")),
    )
    monkeypatch.setattr(
        svc,
        "save_currencies_to_db_async",
        AsyncMock(return_value={"message": "ok", "updated_count": 1}),
    )
    monkeypatch.setattr(svc, "save_platform_date_async", AsyncMock())
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())

    resp = client.put(UPDATE, json={"markets": {"bcv": "todas", "airtm": "todas"}})

    assert resp.status_code == 207
    body = resp.json()
    assert body["data"]["failed_markets"] == [
        {"market": "airtm", "error": c.INTERNAL_ERROR_MSG}
    ]
    assert "secret sql path" not in resp.text


def test_internal_retry_recovers_and_returns_200(monkeypatch):
    """Si una fuente falla una vez y luego responde, el reintento evita el 207."""
    airtm_currency = svc.createCurrency("USD", "Dolar-Buy", 100.0, c.AIRTM_NAME)
    airtm_mock = AsyncMock(side_effect=[SourceEmptyError(c.AIRTM_NAME), [airtm_currency]])
    monkeypatch.setattr(svc, "get_raw_airtm_currencies", airtm_mock)
    save_mock = AsyncMock(return_value={"message": "ok", "updated_count": 1})
    monkeypatch.setattr(svc, "save_currencies_to_db_async", save_mock)
    sleep_mock = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", sleep_mock)

    resp = client.put(UPDATE, json={"markets": {"airtm": "todas"}})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == c.STATUS_OK_MSG
    data = body["data"]
    assert data["updated_count"] == 1
    assert data["succeeded_markets"] == ["airtm"]
    assert data["failed_markets"] == []
    assert airtm_mock.await_count == 2
    sleep_mock.assert_awaited_once_with(c.SOURCE_RETRY_DELAY)
