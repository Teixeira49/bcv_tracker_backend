#!/usr/bin/env python3
"""Sincroniza de forma idempotente los cronjobs de DolarTracker en Upstash QStash.

Reemplaza al antiguo workflow programado de GitHub Actions, ejecutando los 6
disparos diarios en zona horaria ``America/Caracas`` contra
``PUT /api/v1/venezuela/update-currencies`` con reintentos automáticos y firma
criptográfica de QStash.

Uso:
    python scripts/sync_qstash_schedules.py --dry-run
    python scripts/sync_qstash_schedules.py
    python scripts/sync_qstash_schedules.py --list
    python scripts/sync_qstash_schedules.py --delete
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any, Dict, List

from dotenv import load_dotenv
from qstash import QStash

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from api.utils.constants.constants import Constants as c

UPDATE_ENDPOINT_PATH = f"{c.API_V1_STR}/venezuela/update-currencies"
DEFAULT_RETRIES = 3

# Mercados refrescados en todas las corridas (el BCV se agrega solo a medianoche).
BASE_MARKETS: Dict[str, str] = {
    "yadio": "todas",
    "binance": "ambas",
    "bybit": "ambas",
    "okx": "ambas",
    "bitget": "ambas",
    "airtm": "todas",
    "dolarapi": "todas",
    "exchange_monitor": "own+monitor",
}

SCHEDULE_DEFINITIONS: List[Dict[str, Any]] = [
    {
        "schedule_id": "dolartracker-scrape-midnight-bcv",
        "cron": "CRON_TZ=America/Caracas 0 0 * * *",
        "include_bcv": True,
    },
    {
        "schedule_id": "dolartracker-scrape-0300",
        "cron": "CRON_TZ=America/Caracas 0 3 * * *",
        "include_bcv": False,
    },
    {
        "schedule_id": "dolartracker-scrape-0700",
        "cron": "CRON_TZ=America/Caracas 0 7 * * *",
        "include_bcv": False,
    },
    {
        "schedule_id": "dolartracker-scrape-1045",
        "cron": "CRON_TZ=America/Caracas 45 10 * * *",
        "include_bcv": False,
    },
    {
        "schedule_id": "dolartracker-scrape-1415",
        "cron": "CRON_TZ=America/Caracas 15 14 * * *",
        "include_bcv": False,
    },
    {
        "schedule_id": "dolartracker-scrape-1900",
        "cron": "CRON_TZ=America/Caracas 0 19 * * *",
        "include_bcv": False,
    },
]


def build_schedules(base_url: str) -> List[Dict[str, Any]]:
    """Construye la especificación completa de los 6 schedules de QStash."""
    clean_base = base_url.strip().rstrip("/")
    if not clean_base.lower().startswith(("http://", "https://")):
        raise ValueError(
            "BACKEND_BASE_URL debe incluir el esquema http:// o https://"
        )
    destination = f"{clean_base}{UPDATE_ENDPOINT_PATH}"

    specs: List[Dict[str, Any]] = []
    for item in SCHEDULE_DEFINITIONS:
        markets = (
            {"bcv": "todas", **BASE_MARKETS}
            if item["include_bcv"]
            else dict(BASE_MARKETS)
        )
        specs.append(
            {
                "schedule_id": item["schedule_id"],
                "cron": item["cron"],
                "destination": destination,
                "method": "PUT",
                "retries": DEFAULT_RETRIES,
                "headers": {"Content-Type": "application/json"},
                "payload": {"markets": markets},
            }
        )
    return specs


def sync_schedules(
    client: Any,
    base_url: str,
    dry_run: bool = False,
) -> List[str]:
    """Crea o actualiza de forma idempotente los 6 schedules en QStash."""
    specs = build_schedules(base_url)
    synced_ids: List[str] = []

    for spec in specs:
        if dry_run:
            print(
                f"[DRY-RUN] {spec['schedule_id']} | {spec['cron']} | "
                f"{spec['method']} {spec['destination']} | "
                f"retries={spec['retries']} | body={json.dumps(spec['payload'])}"
            )
            synced_ids.append(spec["schedule_id"])
            continue

        schedule_id = client.schedule.create(
            schedule_id=spec["schedule_id"],
            destination=spec["destination"],
            cron=spec["cron"],
            method=spec["method"],
            body=json.dumps(spec["payload"]),
            headers=spec["headers"],
            retries=spec["retries"],
        )
        print(f"Sincronizado schedule: {schedule_id} ({spec['cron']})")
        synced_ids.append(schedule_id)

    return synced_ids


def list_schedules(client: Any) -> List[Any]:
    """Lista los schedules actualmente registrados en QStash."""
    schedules = client.schedule.list()
    if not schedules:
        print("No hay schedules registrados en QStash.")
        return []

    for sched in schedules:
        sid = getattr(sched, "schedule_id", None) or str(sched)
        cron = getattr(sched, "cron", "")
        dest = getattr(sched, "destination", "")
        print(f"- {sid} | {cron} | {dest}")
    return schedules


def delete_schedules(client: Any) -> List[str]:
    """Elimina de QStash los schedules gestionados por DolarTracker."""
    managed_ids = {item["schedule_id"] for item in SCHEDULE_DEFINITIONS}
    existing_ids = {
        getattr(s, "schedule_id", None) for s in client.schedule.list()
    }
    to_delete = [
        item["schedule_id"]
        for item in SCHEDULE_DEFINITIONS
        if item["schedule_id"] in existing_ids
    ]

    if not to_delete:
        print(
            "No se encontraron schedules gestionados para eliminar "
            f"({len(managed_ids)} definidos)."
        )
        return []

    deleted_ids: List[str] = []
    for schedule_id in to_delete:
        client.schedule.delete(schedule_id)
        print(f"Eliminado schedule: {schedule_id}")
        deleted_ids.append(schedule_id)
    return deleted_ids


def _require_env(name: str) -> str:
    value = (os.getenv(name) or "").strip()
    if not value:
        raise RuntimeError(f"Falta la variable de entorno requerida: {name}")
    return value


def parse_args(argv: List[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Sincroniza los cronjobs de DolarTracker en Upstash QStash."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Muestra los schedules que se crearían sin llamar a la API de QStash.",
    )
    mode.add_argument(
        "--list",
        action="store_true",
        help="Lista los schedules actualmente registrados en QStash.",
    )
    mode.add_argument(
        "--delete",
        action="store_true",
        help="Elimina de QStash los schedules gestionados por este script.",
    )
    return parser.parse_args(argv)


def main(argv: List[str] | None = None) -> int:
    load_dotenv(dotenv_path=REPO_ROOT / ".env")
    args = parse_args(argv)

    if args.dry_run:
        base_url = (os.getenv("BACKEND_BASE_URL") or "").strip() or "https://example.com"
        sync_schedules(client=None, base_url=base_url, dry_run=True)
        return 0

    token = _require_env("QSTASH_TOKEN")
    qstash_url = (os.getenv("QSTASH_URL") or "").strip() or None
    client = QStash(token, base_url=qstash_url)

    if args.list:
        list_schedules(client)
        return 0

    if args.delete:
        delete_schedules(client)
        return 0

    base_url = _require_env("BACKEND_BASE_URL")
    sync_schedules(client=client, base_url=base_url, dry_run=False)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
