"""Issue #107: autenticación de escritura en PUT /update-currencies (QStash + Bearer)."""

import json
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

import api.controller.venezuela_controller as ctrl
from api.core import dependencies
import api.core.auth.write_auth as write_auth
import api.main as main
from api.utils.constants.constants import Constants as c

pytestmark = pytest.mark.auth_enforced

client = TestClient(main.app)
svc = dependencies.dollar_service
UPDATE = f"{c.API_V1_STR}/venezuela/update-currencies"
ONLY_BCV = {"markets": {"bcv": "todas"}}


def _mock_successful_update(monkeypatch):
    monkeypatch.setattr(
        svc,
        "get_raw_bcv_currencies",
        AsyncMock(
            return_value={
                "date": None,
                "currencies": [svc.createCurrency("USD", "Dolar", 1.0, c.BCV_NAME)],
            }
        ),
    )
    monkeypatch.setattr(
        svc,
        "save_currencies_to_db_async",
        AsyncMock(return_value={"message": "ok", "updated_count": 1}),
    )


def test_update_without_headers_returns_401_when_keys_unset(monkeypatch):
    """Sin credenciales y sin claves en env (fail-closed) responde 401 con ErrorResponse."""
    monkeypatch.delenv("QSTASH_CURRENT_SIGNING_KEY", raising=False)
    monkeypatch.delenv("QSTASH_NEXT_SIGNING_KEY", raising=False)
    monkeypatch.delenv("UPDATE_API_KEY", raising=False)

    res = client.put(UPDATE, json=ONLY_BCV)
    body = res.json()

    assert res.status_code == 401
    assert set(body.keys()) == {"status", "message"}
    assert body["status"] == c.STATUS_ERROR_MSG


def test_update_without_headers_returns_401_when_keys_set(monkeypatch):
    """Incluso con claves configuradas, una petición sin headers recibe 401."""
    monkeypatch.setenv("QSTASH_CURRENT_SIGNING_KEY", "sig_curr")
    monkeypatch.setenv("QSTASH_NEXT_SIGNING_KEY", "sig_next")
    monkeypatch.setenv("UPDATE_API_KEY", "super-secret-key")

    res = client.put(UPDATE, json=ONLY_BCV)
    body = res.json()

    assert res.status_code == 401
    assert set(body.keys()) == {"status", "message"}
    assert body["status"] == c.STATUS_ERROR_MSG


def test_update_with_valid_bearer_token_returns_200(monkeypatch):
    """Authorization: Bearer <UPDATE_API_KEY> válido autoriza la escritura."""
    monkeypatch.setenv("UPDATE_API_KEY", "super-secret-key")
    _mock_successful_update(monkeypatch)

    res = client.put(
        UPDATE,
        json=ONLY_BCV,
        headers={"Authorization": "Bearer super-secret-key"},
    )

    assert res.status_code == 200
    assert res.json()["data"]["updated_count"] == 1


def test_update_with_invalid_bearer_token_returns_401(monkeypatch):
    """Authorization: Bearer incorrecto se rechaza con 401."""
    monkeypatch.setenv("UPDATE_API_KEY", "super-secret-key")

    res = client.put(
        UPDATE,
        json=ONLY_BCV,
        headers={"Authorization": "Bearer wrong-key"},
    )

    assert res.status_code == 401
    assert set(res.json().keys()) == {"status", "message"}


def test_update_with_valid_qstash_signature_returns_200(monkeypatch):
    """Upstash-Signature válida pasa el raw body exacto a Receiver.verify y responde 200."""
    monkeypatch.setenv("QSTASH_CURRENT_SIGNING_KEY", "sig_curr")
    monkeypatch.setenv("QSTASH_NEXT_SIGNING_KEY", "sig_next")
    _mock_successful_update(monkeypatch)

    captured = {}

    class FakeReceiver:
        def __init__(self, current_signing_key: str, next_signing_key: str):
            captured["current_key"] = current_signing_key
            captured["next_key"] = next_signing_key

        def verify(self, *, signature: str, body: str):
            captured["signature"] = signature
            captured["body"] = body

    monkeypatch.setattr(write_auth, "Receiver", FakeReceiver)

    raw_payload = json.dumps(ONLY_BCV)
    res = client.put(
        UPDATE,
        content=raw_payload,
        headers={
            "Content-Type": "application/json",
            "Upstash-Signature": "jwt.qstash.sig",
        },
    )

    assert res.status_code == 200
    assert captured == {
        "current_key": "sig_curr",
        "next_key": "sig_next",
        "signature": "jwt.qstash.sig",
        "body": raw_payload,
    }


def test_update_with_invalid_qstash_signature_returns_401(monkeypatch):
    """Cuando Receiver.verify falla, el endpoint rechaza con 401."""
    monkeypatch.setenv("QSTASH_CURRENT_SIGNING_KEY", "sig_curr")
    monkeypatch.setenv("QSTASH_NEXT_SIGNING_KEY", "sig_next")

    class FailingReceiver:
        def __init__(self, current_signing_key: str, next_signing_key: str):
            pass

        def verify(self, *, signature: str, body: str):
            raise ValueError("Invalid signature")

    monkeypatch.setattr(write_auth, "Receiver", FailingReceiver)

    res = client.put(
        UPDATE,
        json=ONLY_BCV,
        headers={"Upstash-Signature": "bad.signature"},
    )

    assert res.status_code == 401
    assert set(res.json().keys()) == {"status", "message"}


def test_update_with_qstash_signature_and_missing_keys_returns_401(monkeypatch):
    """Si llega Upstash-Signature pero faltan signing keys en env, falla cerrado con 401."""
    monkeypatch.delenv("QSTASH_CURRENT_SIGNING_KEY", raising=False)
    monkeypatch.delenv("QSTASH_NEXT_SIGNING_KEY", raising=False)

    res = client.put(
        UPDATE,
        json=ONLY_BCV,
        headers={"Upstash-Signature": "jwt.qstash.sig"},
    )

    assert res.status_code == 401
    assert set(res.json().keys()) == {"status", "message"}


def test_openapi_documents_401_for_update_currencies():
    """El esquema OpenAPI de PUT /update-currencies documenta la respuesta 401."""
    schema = main.app.openapi()
    put_op = schema["paths"][UPDATE]["put"]
    assert "401" in put_op["responses"]
