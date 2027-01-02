"""Tests para Issue #170: clasificación de errores, provider_health y alertas consolidadas."""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.main as main
from api.core.alerts.dispatcher import AlertDispatcher
from api.core.errors.exceptions import (
    SourceEmptyError,
    SourceParsingError,
    SourceTimeoutError,
    SourceUnavailableError,
)
from api.models.bd_currency import Base, Currency
from api.models.bd_provider_health import ProviderHealth
from api.schemas.market_request import MarketMode, MarketName, MarketSelection
from api.services import provider_health_service
from api.services.dollar_services import DollarService

client = TestClient(main.app, raise_server_exceptions=False)
_TEST_API_KEY = "test-providers-key"
_AUTH_HEADERS = {"Authorization": f"Bearer {_TEST_API_KEY}"}


def _make_session():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _http_status_error(code: int, url: str = "https://example.com") -> SourceUnavailableError:
    req = httpx.Request("GET", url)
    resp = httpx.Response(code, request=req)
    http_err = httpx.HTTPStatusError(f"HTTP {code}", request=req, response=resp)
    err = SourceUnavailableError("test", detail=f"HTTP {code}")
    err.__cause__ = http_err
    return err


def test_classify_provider_error_categories():
    assert provider_health_service.classify_provider_error(_http_status_error(403))[:2] == (
        "blocked",
        403,
    )
    assert provider_health_service.classify_provider_error(_http_status_error(429))[:2] == (
        "rate_limited",
        429,
    )
    assert provider_health_service.classify_provider_error(_http_status_error(451))[:2] == (
        "geoblocked",
        451,
    )
    assert provider_health_service.classify_provider_error(_http_status_error(503))[:2] == (
        "provider_down",
        503,
    )
    assert provider_health_service.classify_provider_error(SourceTimeoutError("BCV"))[:2] == (
        "timeout",
        None,
    )
    assert provider_health_service.classify_provider_error(SourceParsingError("BCV"))[:2] == (
        "parse_error",
        None,
    )
    assert provider_health_service.classify_provider_error(SourceEmptyError("Binance"))[:2] == (
        "empty_data",
        None,
    )
    assert provider_health_service.classify_provider_error(RuntimeError("boom"))[:2] == (
        "unknown",
        None,
    )


def test_same_run_two_providers_different_causes_single_consolidated_alert():
    db = _make_session()
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)

    res = provider_health_service.record_update_outcomes(
        [
            provider_health_service.ProviderOutcome(
                market_key="binance", ok=False, error=_http_status_error(403)
            ),
            provider_health_service.ProviderOutcome(
                market_key="bcv", ok=False, error=SourceParsingError("BCV", detail="DOM cambió")
            ),
        ],
        cooldown_seconds=3600,
        now=now,
        session=db,
    )

    assert len(res.alert_items) == 2
    event = provider_health_service.build_consolidated_failure_event(res.alert_items)
    assert "Binance" in event.message
    assert "blocked" in event.message
    assert "HTTP 403" in event.message
    assert "Banco Central de Venezuela" in event.message
    assert "parse_error" in event.message
    db.close()


def test_same_run_two_providers_same_cause_both_included():
    db = _make_session()
    now = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)

    res = provider_health_service.record_update_outcomes(
        [
            provider_health_service.ProviderOutcome(
                market_key="binance", ok=False, error=_http_status_error(429)
            ),
            provider_health_service.ProviderOutcome(
                market_key="bybit", ok=False, error=_http_status_error(429)
            ),
        ],
        cooldown_seconds=3600,
        now=now,
        session=db,
    )

    assert {item["market_key"] for item in res.alert_items} == {"binance", "bybit"}
    event = provider_health_service.build_consolidated_failure_event(res.alert_items)
    assert "Binance" in event.message
    assert "Bybit" in event.message
    db.close()


def test_cooldown_survives_cold_start_and_alerts_only_new_provider():
    db = _make_session()
    t0 = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)

    # Simula corrida 1 -> falla binance (403)
    res1 = provider_health_service.record_update_outcomes(
        [
            provider_health_service.ProviderOutcome(
                market_key="binance", ok=False, error=_http_status_error(403)
            )
        ],
        cooldown_seconds=3600,
        now=t0,
        session=db,
    )
    assert [i["market_key"] for i in res1.alert_items] == ["binance"]

    # Simula cold start (nueva instancia de AlertDispatcher)
    _fresh_dispatcher = AlertDispatcher(channels=[])
    assert _fresh_dispatcher._last_sent == {}

    # Corrida 2 (15 min después) -> binance sigue en 403 y cae bybit (403)
    res2 = provider_health_service.record_update_outcomes(
        [
            provider_health_service.ProviderOutcome(
                market_key="binance", ok=False, error=_http_status_error(403)
            ),
            provider_health_service.ProviderOutcome(
                market_key="bybit", ok=False, error=_http_status_error(403)
            ),
        ],
        cooldown_seconds=3600,
        now=t0 + timedelta(minutes=15),
        session=db,
    )
    assert [i["market_key"] for i in res2.alert_items] == ["bybit"]

    # Corrida 3 (61 min después) -> cooldown vencido para binance
    res3 = provider_health_service.record_update_outcomes(
        [
            provider_health_service.ProviderOutcome(
                market_key="binance", ok=False, error=_http_status_error(403)
            )
        ],
        cooldown_seconds=3600,
        now=t0 + timedelta(minutes=61),
        session=db,
    )
    assert [i["market_key"] for i in res3.alert_items] == ["binance"]
    db.close()


def test_category_change_bypasses_cooldown():
    db = _make_session()
    t0 = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)

    # 2 timeouts consecutivos para cruzar umbral transitorio y disparar alerta
    provider_health_service.record_update_outcomes(
        [provider_health_service.ProviderOutcome(market_key="bcv", ok=False, error=SourceTimeoutError("BCV"))],
        cooldown_seconds=3600,
        transient_threshold=2,
        now=t0,
        session=db,
    )
    res_alert = provider_health_service.record_update_outcomes(
        [provider_health_service.ProviderOutcome(market_key="bcv", ok=False, error=SourceTimeoutError("BCV"))],
        cooldown_seconds=3600,
        transient_threshold=2,
        now=t0 + timedelta(minutes=10),
        session=db,
    )
    assert [i["category"] for i in res_alert.alert_items] == ["timeout"]

    # 5 min después (dentro del cooldown) cambia de timeout -> blocked (403)
    res_change = provider_health_service.record_update_outcomes(
        [provider_health_service.ProviderOutcome(market_key="bcv", ok=False, error=_http_status_error(403))],
        cooldown_seconds=3600,
        transient_threshold=2,
        now=t0 + timedelta(minutes=15),
        session=db,
    )
    assert len(res_change.alert_items) == 1
    assert res_change.alert_items[0]["category"] == "blocked"
    assert res_change.alert_items[0]["reason"] == "category_changed"
    db.close()


def test_transient_threshold_and_recovery_flow():
    db = _make_session()
    t0 = datetime(2026, 12, 29, 10, 0, tzinfo=timezone.utc)

    # 1er timeout: degraded, no alerta todavía
    res1 = provider_health_service.record_update_outcomes(
        [provider_health_service.ProviderOutcome(market_key="yadio", ok=False, error=SourceTimeoutError("Yadio"))],
        cooldown_seconds=3600,
        transient_threshold=2,
        now=t0,
        session=db,
    )
    assert res1.alert_items == []
    assert db.get(ProviderHealth, "yadio").status == "degraded"

    # 2do timeout consecutivo: down y alerta
    res2 = provider_health_service.record_update_outcomes(
        [provider_health_service.ProviderOutcome(market_key="yadio", ok=False, error=SourceTimeoutError("Yadio"))],
        cooldown_seconds=3600,
        transient_threshold=2,
        now=t0 + timedelta(minutes=15),
        session=db,
    )
    assert len(res2.alert_items) == 1
    assert db.get(ProviderHealth, "yadio").status == "down"

    # Recuperación: resetea estado y emite recovered_items
    res3 = provider_health_service.record_update_outcomes(
        [provider_health_service.ProviderOutcome(market_key="yadio", ok=True, latency_ms=120)],
        cooldown_seconds=3600,
        transient_threshold=2,
        now=t0 + timedelta(minutes=30),
        session=db,
    )
    assert len(res3.recovered_items) == 1
    event = provider_health_service.build_recovery_event(res3.recovered_items)
    assert event.message.startswith("✅ Recuperado:")
    row = db.get(ProviderHealth, "yadio")
    assert row.status == "ok"
    assert row.consecutive_failures == 0
    assert row.last_alerted_at is None
    assert row.last_latency_ms == 120
    db.close()


@pytest.mark.asyncio
async def test_update_from_selection_partial_failure_real_alert(monkeypatch):
    service = DollarService()
    db = _make_session()
    orig_record = provider_health_service.record_update_outcomes
    dispatched_events = []

    async def _fake_dispatch(event):
        dispatched_events.append(event)
        return {"alerts.telegram": True}

    async def _fake_live_market(market, mode):
        if market == MarketName.BINANCE:
            raise _http_status_error(403)
        return [service.createCurrency("USD", "Dólar", 100.0, "BCV")], "2026-12-29"

    monkeypatch.setattr("api.services.dollar_services.dispatch_alert", _fake_dispatch)
    monkeypatch.setattr(service, "_live_market_with_retry", _fake_live_market)
    monkeypatch.setattr(
        service,
        "save_currencies_to_db_async",
        AsyncMock(return_value={"message": "ok", "updated_count": 1}),
    )
    monkeypatch.setattr(
        provider_health_service,
        "record_update_outcomes",
        lambda outcomes: orig_record(outcomes, cooldown_seconds=3600, session=db),
    )

    selection = MarketSelection(
        markets={
            MarketName.BCV: MarketMode.LIVE_ALL,
            MarketName.BINANCE: MarketMode.BOTH,
        }
    )
    result = await service.update_from_selection(selection)

    assert result["succeeded_markets"] == ["bcv"]
    assert len(result["failed_markets"]) == 1
    assert len(dispatched_events) == 1
    assert dispatched_events[0].source == "provider_health"
    assert "Binance" in dispatched_events[0].message
    assert "blocked" in dispatched_events[0].message
    db.close()


@pytest.mark.auth_enforced
def test_health_providers_requires_auth(monkeypatch):
    monkeypatch.setenv("UPDATE_API_KEY", _TEST_API_KEY)
    res = client.get("/health/providers")
    assert res.status_code == 401


@pytest.mark.auth_enforced
def test_health_providers_returns_snapshot_and_notifies_if_unhealthy(monkeypatch):
    monkeypatch.setenv("UPDATE_API_KEY", _TEST_API_KEY)
    db = _make_session()
    now = datetime.now(timezone.utc)
    for market in MarketName:
        db.add(
            ProviderHealth(
                market_key=market.value,
                status="down" if market == MarketName.BINANCE else "ok",
                consecutive_failures=2 if market == MarketName.BINANCE else 0,
                last_error_category="blocked" if market == MarketName.BINANCE else None,
                last_http_status=403 if market == MarketName.BINANCE else None,
                updated_at=now,
            )
        )
    db.commit()

    orig_snapshot = provider_health_service.get_providers_health_snapshot
    monkeypatch.setattr(
        provider_health_service,
        "get_providers_health_snapshot",
        lambda stale_after_hours=6: orig_snapshot(
            stale_after_hours=stale_after_hours, now=now, session=db
        ),
    )
    dispatched = []

    async def _fake_dispatch(event):
        dispatched.append(event)
        return {"alerts.telegram": True}

    monkeypatch.setattr("api.controller.health_controller.dispatch_alert", _fake_dispatch)

    res = client.get("/health/providers?notify_if_unhealthy=true", headers=_AUTH_HEADERS)
    assert res.status_code == 200
    body = res.json()
    assert body["overall_status"] == "down"
    assert body["stale"] is False
    assert body["notified"] is True
    assert len(body["providers"]) == len(MarketName)
    assert len(dispatched) == 1
    assert "Binance" in dispatched[0].message
    db.close()


@pytest.mark.auth_enforced
def test_health_providers_marks_stale_and_notifies(monkeypatch):
    monkeypatch.setenv("UPDATE_API_KEY", _TEST_API_KEY)
    db = _make_session()
    old_time = datetime.now(timezone.utc) - timedelta(hours=10)
    for market in MarketName:
        db.add(ProviderHealth(market_key=market.value, status="ok", updated_at=old_time))
    db.commit()

    orig_snapshot = provider_health_service.get_providers_health_snapshot
    monkeypatch.setattr(
        provider_health_service,
        "get_providers_health_snapshot",
        lambda stale_after_hours=6: orig_snapshot(
            stale_after_hours=stale_after_hours, session=db
        ),
    )
    dispatched = []

    async def _fake_dispatch(event):
        dispatched.append(event)
        return {"alerts.telegram": True}

    monkeypatch.setattr("api.controller.health_controller.dispatch_alert", _fake_dispatch)

    res = client.get(
        "/health/providers?notify_if_unhealthy=true&stale_after_hours=6",
        headers=_AUTH_HEADERS,
    )
    assert res.status_code == 200
    body = res.json()
    assert body["overall_status"] == "ok"
    assert body["stale"] is True
    assert body["notified"] is True
    assert len(dispatched) == 1
    assert "stale=true" in dispatched[0].message
    db.close()
