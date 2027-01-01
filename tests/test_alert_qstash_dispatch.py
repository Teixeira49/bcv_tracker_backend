from api.db import session as db_session
"""Tests para Issue #149: despacho asíncrono de alertas vía QStash y envío paralelo."""

import asyncio
import json
import logging
import time
from typing import Any, Dict, List
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import api.core.auth.write_auth as write_auth
from api.core.alerts import (
    AlertChannel,
    AlertDispatcher,
    AlertEvent,
    AlertLoggingHandler,
    ResendEmailAlertChannel,
    TelegramAlertChannel,
    alert_dispatcher,
    dispatch_alert,
    internal_alert_dispatch_var,
)
from api.core.alerts import dispatcher as dispatcher_module
import api.main as main
from api.models.bd_currency import Base
from api.services import settings_service
from api.utils.constants.constants import Constants as c
from api.utils.constants.tags_metadata import tags_metadata

pytestmark = pytest.mark.auth_enforced

client = TestClient(main.app, raise_server_exceptions=False)
DISPATCH_ENDPOINT = f"{c.API_V1_STR}/internal/alerts/dispatch"


@pytest.fixture
def isolated_alerts_db(monkeypatch):
    """BD SQLite en memoria compartida entre hilos para tests de alertas."""
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    monkeypatch.setattr(db_session, "SessionLocal", TestingSessionLocal)
    alert_dispatcher.reset_cooldowns()
    try:
        yield TestingSessionLocal
    finally:
        alert_dispatcher.reset_cooldowns()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def _make_event(**overrides: Any) -> AlertEvent:
    data: Dict[str, Any] = {
        "source": "BCV",
        "error_type": "SourceUnavailableError",
        "message": "Portal no disponible",
        "severity": "error",
        "endpoint": "GET /api/v1/venezuela/bcv",
        "details": {"status": 502},
        "timestamp": "2026-12-28T02:30:00-04:00",
        "request_id": "req-qstash-149",
    }
    data.update(overrides)
    return AlertEvent(**data)


def _seed_both_channels(
    *, email_cooldown: int = 300, tg_cooldown: int = 300
) -> None:
    settings_service.upsert_setting(
        "alerts.email",
        {
            "email": "ops@example.com",
            "min_severity": "error",
            "cooldown_seconds": email_cooldown,
        },
        enabled=True,
    )
    settings_service.upsert_setting(
        "alerts.telegram",
        {
            "chat_id": "999888777",
            "min_severity": "error",
            "cooldown_seconds": tg_cooldown,
        },
        enabled=True,
    )


def test_internal_dispatch_requires_valid_auth_and_documents_openapi(
    isolated_alerts_db, monkeypatch
):
    """Sin firma ni Bearer válido responde 401; OpenAPI registra tag y 401/429."""
    monkeypatch.delenv("QSTASH_CURRENT_SIGNING_KEY", raising=False)
    monkeypatch.delenv("QSTASH_NEXT_SIGNING_KEY", raising=False)
    monkeypatch.setenv("UPDATE_API_KEY", "secret-key-149")

    payload = _make_event().to_payload()

    res_missing = client.post(DISPATCH_ENDPOINT, json=payload)
    assert res_missing.status_code == 401
    assert res_missing.json()["status"] == c.STATUS_ERROR_MSG

    res_bad_bearer = client.post(
        DISPATCH_ENDPOINT,
        json=payload,
        headers={"Authorization": "Bearer wrong"},
    )
    assert res_bad_bearer.status_code == 401

    monkeypatch.setenv("QSTASH_CURRENT_SIGNING_KEY", "sig_curr")
    monkeypatch.setenv("QSTASH_NEXT_SIGNING_KEY", "sig_next")

    class FailingReceiver:
        def __init__(self, current_signing_key: str, next_signing_key: str):
            pass

        def verify(self, *, signature: str, body: str):
            raise ValueError("Invalid signature")

    monkeypatch.setattr(write_auth, "Receiver", FailingReceiver)
    res_bad_sig = client.post(
        DISPATCH_ENDPOINT,
        json=payload,
        headers={"Upstash-Signature": "invalid.jwt.sig"},
    )
    assert res_bad_sig.status_code == 401

    assert any(tag["name"] == "Internal | Alerts" for tag in tags_metadata)
    main.app.openapi_schema = None
    schema = main.app.openapi()
    op = schema["paths"][DISPATCH_ENDPOINT]["post"]
    assert op["tags"] == ["Internal | Alerts"]
    assert "401" in op["responses"]
    assert "429" in op["responses"]


def test_internal_dispatch_with_valid_signature_and_bearer_returns_200(
    isolated_alerts_db, monkeypatch
):
    """Upstash-Signature y Bearer válidos devuelven 200 con resultados por canal."""
    monkeypatch.setenv("QSTASH_CURRENT_SIGNING_KEY", "sig_curr")
    monkeypatch.setenv("QSTASH_NEXT_SIGNING_KEY", "sig_next")
    monkeypatch.setenv("UPDATE_API_KEY", "secret-key-149")

    captured_sig: Dict[str, str] = {}

    class ValidReceiver:
        def __init__(self, current_signing_key: str, next_signing_key: str):
            captured_sig["curr"] = current_signing_key
            captured_sig["next"] = next_signing_key

        def verify(self, *, signature: str, body: str):
            captured_sig["sig"] = signature
            captured_sig["body"] = body

    monkeypatch.setattr(write_auth, "Receiver", ValidReceiver)
    monkeypatch.setattr(
        alert_dispatcher,
        "deliver_now",
        AsyncMock(return_value={"alerts.email": True, "alerts.telegram": True}),
    )

    raw_body = json.dumps(_make_event().to_payload())
    res_sig = client.post(
        DISPATCH_ENDPOINT,
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "Upstash-Signature": "valid.qstash.jwt",
        },
    )
    assert res_sig.status_code == 200
    assert res_sig.json() == {
        "status": c.STATUS_OK_MSG,
        "message": c.STATUS_OK_DEATILS,
        "data": {"results": {"alerts.email": True, "alerts.telegram": True}},
        "meta": None,
    }
    assert captured_sig == {
        "curr": "sig_curr",
        "next": "sig_next",
        "sig": "valid.qstash.jwt",
        "body": raw_body,
    }

    res_bearer = client.post(
        DISPATCH_ENDPOINT,
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer secret-key-149",
        },
    )
    assert res_bearer.status_code == 200
    assert res_bearer.json()["data"]["results"] == {
        "alerts.email": True,
        "alerts.telegram": True,
    }


@pytest.mark.asyncio
async def test_qstash_publish_path_pre_cooldown_and_shared_client(
    isolated_alerts_db, monkeypatch
):
    """dispatch() publica en QStash con httpx async compartido y aplica cooldown previo."""
    monkeypatch.setenv("QSTASH_TOKEN", "qstash_tok_123")
    monkeypatch.setenv("QSTASH_URL", "https://qstash.example.test/")
    monkeypatch.setenv("BACKEND_BASE_URL", "https://api.example.test/")
    _seed_both_channels(email_cooldown=300, tg_cooldown=60)

    published_requests: List[Dict[str, Any]] = []

    def qstash_handler(request: httpx.Request) -> httpx.Response:
        published_requests.append(
            {
                "method": request.method,
                "url": str(request.url),
                "auth": request.headers.get("authorization"),
                "upstash_method": request.headers.get("upstash-method"),
                "body": json.loads(request.content.decode("utf-8")),
            }
        )
        return httpx.Response(202, json={"messageId": "msg_1"})

    now = [1000.0]
    email_ch = ResendEmailAlertChannel()
    email_ch.send = AsyncMock(return_value=True)  # type: ignore[method-assign]
    tg_ch = TelegramAlertChannel()
    tg_ch.send = AsyncMock(return_value=True)  # type: ignore[method-assign]

    dispatcher = AlertDispatcher(channels=[email_ch, tg_ch], clock=lambda: now[0])

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(qstash_handler)
    ) as shared_client:
        dispatcher.set_shared_client(shared_client)

        first = await dispatcher.dispatch(_make_event())
        assert first == {"alerts.email": True, "alerts.telegram": True}
        assert len(published_requests) == 1
        assert (
            published_requests[0]["url"]
            == f"https://qstash.example.test/v2/publish/https://api.example.test{DISPATCH_ENDPOINT}"
        )
        assert published_requests[0]["method"] == "POST"
        assert published_requests[0]["auth"] == "Bearer qstash_tok_123"
        assert published_requests[0]["upstash_method"] == "POST"
        assert published_requests[0]["body"]["source"] == "BCV"
        assert published_requests[0]["body"]["request_id"] == "req-qstash-149"

        # No envió directo a canales (delegado a QStash)
        email_ch.send.assert_not_awaited()
        tg_ch.send.assert_not_awaited()

        # Ráfaga dentro del cooldown: 0 llamadas a QStash (protege cuota diaria)
        now[0] = 1020.0
        suppressed = await dispatcher.dispatch(_make_event())
        assert suppressed == {"alerts.email": False, "alerts.telegram": False}
        assert len(published_requests) == 1

        # A los 70s: Telegram (60s) ya expiró, Email (300s) sigue en cooldown -> publica
        now[0] = 1070.0
        partial_ok = await dispatcher.dispatch(_make_event())
        assert partial_ok == {"alerts.email": False, "alerts.telegram": True}
        assert len(published_requests) == 2

        # Otra fuente distinta sí publica inmediatamente
        other_src = await dispatcher.dispatch(_make_event(source="Yadio.io"))
        assert other_src == {"alerts.email": True, "alerts.telegram": True}
        assert len(published_requests) == 3

        dispatcher.set_shared_client(None)


def test_loopback_deliver_now_does_not_self_suppress_on_warm_instance(
    isolated_alerts_db, monkeypatch
):
    """Tras publicar a QStash (stamping _last_sent), el webhook en la misma instancia NO se auto-suprime."""
    monkeypatch.setenv("QSTASH_TOKEN", "qstash_tok_123")
    monkeypatch.setenv("QSTASH_URL", "https://qstash.example.test")
    monkeypatch.setenv("BACKEND_BASE_URL", "https://api.example.test")
    monkeypatch.setenv("UPDATE_API_KEY", "secret-key-149")
    monkeypatch.setenv("RESEND_API_KEY", "re_test_123")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:tg_tok")
    _seed_both_channels(email_cooldown=300, tg_cooldown=300)

    captured_calls: List[str] = []

    def multi_transport(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        captured_calls.append(url)
        if "qstash.example.test" in url:
            return httpx.Response(202, json={"messageId": "msg_warm_1"})
        if "api.resend.com" in url:
            return httpx.Response(200, json={"id": "email_warm_1"})
        if "api.telegram.org" in url:
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
        raise AssertionError(f"Unexpected URL: {url}")

    async def _run_publish_phase() -> Dict[str, bool]:
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(multi_transport)
        ) as shared:
            alert_dispatcher.set_shared_client(shared)
            try:
                return await alert_dispatcher.dispatch(_make_event())
            finally:
                alert_dispatcher.set_shared_client(None)

    queued = asyncio.run(_run_publish_phase())
    assert queued == {"alerts.email": True, "alerts.telegram": True}
    # _last_sent ya quedó marcado en el singleton warm alert_dispatcher
    assert len(alert_dispatcher._last_sent) == 2

    # 50ms después QStash llama al webhook en la misma instancia: debe entregar a ambos canales
    async def _invoke_webhook():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(multi_transport)
        ) as shared:
            alert_dispatcher.set_shared_client(shared)
            try:
                res = client.post(
                    DISPATCH_ENDPOINT,
                    json=_make_event().to_payload(),
                    headers={"Authorization": "Bearer secret-key-149"},
                )
                return res
            finally:
                alert_dispatcher.set_shared_client(None)

    res = asyncio.run(_invoke_webhook())
    assert res.status_code == 200
    assert res.json()["data"]["results"] == {
        "alerts.email": True,
        "alerts.telegram": True,
    }
    assert any("api.resend.com" in u for u in captured_calls)
    assert any("api.telegram.org" in u for u in captured_calls)


@pytest.mark.asyncio
async def test_qstash_failure_and_timeout_fallback_to_direct_parallel_delivery(
    isolated_alerts_db, monkeypatch
):
    """Ante error HTTP, red o timeout de QStash, cae a deliver_now() en paralelo y registra cooldown."""
    monkeypatch.setenv("QSTASH_TOKEN", "qstash_tok_123")
    monkeypatch.setenv("QSTASH_URL", "https://qstash.example.test")
    monkeypatch.setenv("BACKEND_BASE_URL", "https://api.example.test")
    monkeypatch.setenv("QSTASH_PUBLISH_TIMEOUT_SECONDS", "0.05")
    _seed_both_channels(email_cooldown=300, tg_cooldown=300)

    def failing_qstash(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": "qstash down"})

    now = [2000.0]
    email_ch = ResendEmailAlertChannel()
    email_ch.send = AsyncMock(return_value=True)  # type: ignore[method-assign]
    tg_ch = TelegramAlertChannel()
    tg_ch.send = AsyncMock(return_value=True)  # type: ignore[method-assign]

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(failing_qstash)
    ) as fail_client:
        dispatcher = AlertDispatcher(
            channels=[email_ch, tg_ch],
            clock=lambda: now[0],
            publish_client=fail_client,
        )
        res = await dispatcher.dispatch(_make_event())

    assert res == {"alerts.email": True, "alerts.telegram": True}
    assert email_ch.send.await_count == 1
    assert tg_ch.send.await_count == 1

    # Tras el fallback exitoso, una ráfaga repetida sigue respetando cooldown
    now[0] = 2010.0
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(failing_qstash)
    ) as fail_client:
        dispatcher._publish_client = fail_client
        suppressed = await dispatcher.dispatch(_make_event())
    assert suppressed == {"alerts.email": False, "alerts.telegram": False}
    assert email_ch.send.await_count == 1
    assert tg_ch.send.await_count == 1

    # Caso timeout al publicar en QStash: no bloquea más allá de QSTASH_PUBLISH_TIMEOUT_SECONDS
    async def slow_qstash(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(0.5)
        return httpx.Response(202, json={"messageId": "late"})

    email_ch2 = ResendEmailAlertChannel()
    email_ch2.send = AsyncMock(return_value=True)  # type: ignore[method-assign]
    tg_ch2 = TelegramAlertChannel()
    tg_ch2.send = AsyncMock(return_value=True)  # type: ignore[method-assign]

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(slow_qstash)
    ) as slow_client:
        dispatcher2 = AlertDispatcher(
            channels=[email_ch2, tg_ch2],
            publish_client=slow_client,
        )
        t0 = time.monotonic()
        res_timeout = await dispatcher2.dispatch(_make_event())
        elapsed = time.monotonic() - t0

    assert elapsed < 0.3
    assert res_timeout == {"alerts.email": True, "alerts.telegram": True}


@pytest.mark.asyncio
async def test_missing_qstash_config_falls_back_to_notify(
    isolated_alerts_db, monkeypatch
):
    """Sin QSTASH_TOKEN o BACKEND_BASE_URL (local/tests), despacha directo con notify()."""
    monkeypatch.delenv("QSTASH_TOKEN", raising=False)
    monkeypatch.delenv("BACKEND_BASE_URL", raising=False)
    _seed_both_channels(email_cooldown=300, tg_cooldown=300)

    email_ch = ResendEmailAlertChannel()
    email_ch.send = AsyncMock(return_value=True)  # type: ignore[method-assign]
    tg_ch = TelegramAlertChannel()
    tg_ch.send = AsyncMock(return_value=True)  # type: ignore[method-assign]

    dispatcher = AlertDispatcher(channels=[email_ch, tg_ch])
    res = await dispatcher.dispatch(_make_event())

    assert res == {"alerts.email": True, "alerts.telegram": True}
    email_ch.send.assert_awaited_once()
    tg_ch.send.assert_awaited_once()


@pytest.mark.asyncio
async def test_parallel_channel_delivery_timing_and_fault_isolation(
    isolated_alerts_db, monkeypatch
):
    """Canales lentos corren en paralelo (asyncio.gather) con aislamiento de fallos y timeout."""
    monkeypatch.setenv("ALERT_DELIVERY_TIMEOUT_SECONDS", "0.25")
    _seed_both_channels(email_cooldown=0, tg_cooldown=0)
    settings_service.upsert_setting(
        "alerts.custom",
        {"min_severity": "error", "cooldown_seconds": 0},
        enabled=True,
    )

    class SlowChannel(AlertChannel):
        def __init__(self, topic_name: str, delay: float, outcome: bool = True):
            self.topic = topic_name
            self._delay = delay
            self._outcome = outcome

        async def send(self, event: AlertEvent, config: Dict[str, Any]) -> bool:
            await asyncio.sleep(self._delay)
            return self._outcome

    dispatcher = AlertDispatcher(
        channels=[
            SlowChannel("alerts.email", 0.12, True),
            SlowChannel("alerts.telegram", 0.12, True),
            SlowChannel("alerts.custom", 0.12, True),
        ]
    )

    t0 = time.monotonic()
    res = await dispatcher.deliver_now(_make_event())
    elapsed = time.monotonic() - t0

    assert res == {
        "alerts.email": True,
        "alerts.telegram": True,
        "alerts.custom": True,
    }
    # 3 canales x 0.12s en paralelo debe tomar ~0.12s, nunca >= 0.36s
    assert elapsed < 0.24

    # Aislamiento de fallos/timeouts: 1 falla con excepción, 1 hace timeout, 1 responde True
    class ExplodingChannel(AlertChannel):
        topic = "alerts.email"

        async def send(self, event: AlertEvent, config: Dict[str, Any]) -> bool:
            raise RuntimeError("boom")

    dispatcher_isolated = AlertDispatcher(
        channels=[
            ExplodingChannel(),
            SlowChannel("alerts.telegram", 0.6, True),
            SlowChannel("alerts.custom", 0.02, True),
        ],
        delivery_timeout=0.08,
    )
    res_isolated = await dispatcher_isolated.deliver_now(_make_event())
    assert res_isolated == {
        "alerts.email": False,
        "alerts.telegram": False,
        "alerts.custom": True,
    }


def test_internal_dispatch_loop_guard_prevents_recursive_qstash_dispatch(
    isolated_alerts_db, monkeypatch
):
    """Errores logueados dentro de /internal/alerts/dispatch no re-disparan dispatch_alert."""
    monkeypatch.setenv("UPDATE_API_KEY", "secret-key-149")
    monkeypatch.setenv("QSTASH_TOKEN", "qstash_tok_123")
    monkeypatch.setenv("BACKEND_BASE_URL", "https://api.example.test")
    _seed_both_channels(email_cooldown=0, tg_cooldown=0)

    recursive_calls: List[AlertEvent] = []
    orig_dispatch_alert = dispatcher_module.dispatch_alert

    async def spy_dispatch_alert(event: AlertEvent) -> Dict[str, bool]:
        recursive_calls.append(event)
        return await orig_dispatch_alert(event)

    monkeypatch.setattr(dispatcher_module, "dispatch_alert", spy_dispatch_alert)

    test_logger = logging.getLogger(f"{c.LOGGER_NAMESPACE}.test_loop_guard")
    test_logger.setLevel(logging.DEBUG)
    test_logger.propagate = False
    handler = AlertLoggingHandler(dispatcher=None)
    test_logger.addHandler(handler)

    async def noisy_deliver_now(event: AlertEvent) -> Dict[str, bool]:
        # Log ERROR desde logger externo a dolartracker.alerts dentro del endpoint interno
        test_logger.error("Fallo simulado de BD durante entrega interna")
        return {"alerts.email": False, "alerts.telegram": False}

    monkeypatch.setattr(alert_dispatcher, "deliver_now", noisy_deliver_now)

    try:
        res = client.post(
            DISPATCH_ENDPOINT,
            json=_make_event().to_payload(),
            headers={"Authorization": "Bearer secret-key-149"},
        )
        assert res.status_code == 200
        assert recursive_calls == []

        # Verificación directa de la guardia ContextVar sobre dispatch_alert
        token = internal_alert_dispatch_var.set(True)
        try:
            guard_result = asyncio.run(dispatch_alert(_make_event()))
            assert guard_result == {}
        finally:
            internal_alert_dispatch_var.reset(token)
    finally:
        test_logger.removeHandler(handler)
