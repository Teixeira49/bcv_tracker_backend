"""Tests del rate-limit de ventana deslizante para endpoints de escritura (issue #13)."""

from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

import api.controller.venezuela_controller as ctrl
import api.main as main
from api.core.auth import rate_limit as rl_module
from api.utils.constants.constants import Constants as c


client = TestClient(main.app, raise_server_exceptions=False)
svc = ctrl.dollar_service
UPDATE = f"{c.API_V1_STR}/venezuela/update-currencies"


def _stub_update(monkeypatch):
    monkeypatch.setattr(
        svc,
        "update_from_selection",
        AsyncMock(
            return_value={
                "message": "ok",
                "updated_count": 0,
                "succeeded_markets": [],
                "failed_markets": [],
            }
        ),
    )


def test_write_rate_limit_blocks_after_max_requests(monkeypatch):
    """Permite max_requests y rechaza la siguiente con 429 + Retry-After + ErrorResponse."""
    _stub_update(monkeypatch)
    headers = {"X-Forwarded-For": "203.0.113.10"}

    for _ in range(c.WRITE_RATE_LIMIT_MAX_REQUESTS):
        resp = client.put(UPDATE, json={"markets": {}}, headers=headers)
        assert resp.status_code == 200

    blocked = client.put(UPDATE, json={"markets": {}}, headers=headers)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.json() == {
        "status": c.STATUS_ERROR_MSG,
        "message": c.WRITE_RATE_LIMIT_EXCEEDED_MSG,
    }


def test_write_rate_limit_isolates_clients_by_ip(monkeypatch):
    """Agotar el cupo de una IP no bloquea a otra IP distinta."""
    _stub_update(monkeypatch)
    ip_a = {"X-Forwarded-For": "203.0.113.11, 10.0.0.1"}
    ip_b = {"X-Forwarded-For": "203.0.113.12"}

    for _ in range(c.WRITE_RATE_LIMIT_MAX_REQUESTS):
        assert client.put(UPDATE, json={"markets": {}}, headers=ip_a).status_code == 200

    assert client.put(UPDATE, json={"markets": {}}, headers=ip_a).status_code == 429
    assert client.put(UPDATE, json={"markets": {}}, headers=ip_b).status_code == 200


def test_write_rate_limit_recovers_after_window_expires(monkeypatch):
    """Al expirar la ventana deslizante, el cliente vuelve a poder escribir."""
    _stub_update(monkeypatch)
    clock = {"now": 1000.0}
    monkeypatch.setattr(rl_module.time, "monotonic", lambda: clock["now"])
    headers = {"X-Forwarded-For": "203.0.113.13"}

    for _ in range(c.WRITE_RATE_LIMIT_MAX_REQUESTS):
        assert client.put(UPDATE, json={"markets": {}}, headers=headers).status_code == 200

    assert client.put(UPDATE, json={"markets": {}}, headers=headers).status_code == 429

    clock["now"] += c.WRITE_RATE_LIMIT_WINDOW_SECONDS + 1
    assert client.put(UPDATE, json={"markets": {}}, headers=headers).status_code == 200
