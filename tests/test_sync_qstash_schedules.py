"""Issue #107: validación del script idempotente scripts/sync_qstash_schedules.py."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from api.schemas.market_request import DB_MODES, MarketSelection
from api.utils.constants.constants import Constants as c
from scripts import sync_qstash_schedules as sync_script


def test_build_schedules_structure_and_bcv_only_at_midnight():
    """Los 6 schedules tienen IDs únicos, TZ America/Caracas y BCV solo a medianoche."""
    specs = sync_script.build_schedules("https://api.example.com/")

    assert len(specs) == 6
    ids = [s["schedule_id"] for s in specs]
    assert len(set(ids)) == 6

    bcv_schedules = [s for s in specs if "bcv" in s["payload"]["markets"]]
    assert len(bcv_schedules) == 1
    assert bcv_schedules[0]["schedule_id"] == "dolartracker-scrape-midnight-bcv"
    assert bcv_schedules[0]["cron"] == "CRON_TZ=America/Caracas 0 0 * * *"

    for spec in specs:
        assert spec["cron"].startswith("CRON_TZ=America/Caracas ")
        assert spec["method"] == "PUT"
        assert spec["retries"] == 3
        assert spec["headers"] == {"Content-Type": "application/json"}
        assert spec["destination"] == (
            f"https://api.example.com{c.API_V1_STR}/venezuela/update-currencies"
        )

        # Valida contra el contrato real de MarketSelection sin modos bd-*
        selection = MarketSelection.model_validate(spec["payload"])
        active = selection.active()
        assert active
        assert all(mode not in DB_MODES for mode in active.values())


def test_build_schedules_requires_http_scheme():
    """Rechaza BACKEND_BASE_URL sin esquema http:// o https://."""
    with pytest.raises(ValueError, match="http://"):
        sync_script.build_schedules("api.example.com")


def test_sync_schedules_calls_qstash_create_six_times():
    """sync_schedules invoca client.schedule.create 6 veces con los parámetros esperados."""
    fake_client = MagicMock()
    fake_client.schedule.create.side_effect = lambda **kw: kw["schedule_id"]

    ids = sync_script.sync_schedules(
        client=fake_client,
        base_url="https://api.example.com",
        dry_run=False,
    )

    assert len(ids) == 6
    assert fake_client.schedule.create.call_count == 6

    first_call_kwargs = fake_client.schedule.create.call_args_list[0].kwargs
    assert first_call_kwargs["schedule_id"] == "dolartracker-scrape-midnight-bcv"
    assert first_call_kwargs["method"] == "PUT"
    assert first_call_kwargs["retries"] == 3
    assert first_call_kwargs["headers"] == {"Content-Type": "application/json"}
    assert first_call_kwargs["destination"] == (
        f"https://api.example.com{c.API_V1_STR}/venezuela/update-currencies"
    )
    parsed_body = json.loads(first_call_kwargs["body"])
    assert parsed_body["markets"]["bcv"] == "todas"


def test_dry_run_cli_succeeds_without_qstash_token(monkeypatch, capsys):
    """--dry-run termina con código 0 sin requerir QSTASH_TOKEN."""
    monkeypatch.delenv("QSTASH_TOKEN", raising=False)
    monkeypatch.delenv("BACKEND_BASE_URL", raising=False)

    exit_code = sync_script.main(["--dry-run"])
    out = capsys.readouterr().out

    assert exit_code == 0
    assert out.count("[DRY-RUN]") == 6
    assert "dolartracker-scrape-midnight-bcv" in out


def test_delete_schedules_only_deletes_existing_managed_ids():
    """delete_schedules elimina solo los IDs gestionados que existan en QStash."""
    fake_client = MagicMock()
    fake_client.schedule.list.return_value = [
        SimpleNamespace(schedule_id="dolartracker-scrape-0300"),
        SimpleNamespace(schedule_id="unrelated-schedule"),
    ]

    deleted = sync_script.delete_schedules(fake_client)

    assert deleted == ["dolartracker-scrape-0300"]
    fake_client.schedule.delete.assert_called_once_with("dolartracker-scrape-0300")


def test_main_forwards_optional_qstash_url(monkeypatch):
    """Si QSTASH_URL está definida, se pasa como base_url al cliente QStash."""
    monkeypatch.setenv("QSTASH_TOKEN", "test-token")
    monkeypatch.setenv("QSTASH_URL", "https://qstash-eu-central-1.upstash.io")

    fake_client = MagicMock()
    fake_client.schedule.list.return_value = []
    qstash_ctor = MagicMock(return_value=fake_client)
    monkeypatch.setattr(sync_script, "QStash", qstash_ctor)

    exit_code = sync_script.main(["--list"])

    assert exit_code == 0
    qstash_ctor.assert_called_once_with(
        "test-token",
        base_url="https://qstash-eu-central-1.upstash.io",
    )
