#!/usr/bin/env python3
"""Registra o consulta el webhook del bot de Telegram para DolarTracker.

Uso:
    python scripts/register_telegram_webhook.py --dry-run
    python scripts/register_telegram_webhook.py
    python scripts/register_telegram_webhook.py --info
    python scripts/register_telegram_webhook.py --delete
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from typing import List

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from api.core.telegram import BOT_COMMANDS, TelegramBotClient

WEBHOOK_PATH = "/telegram/webhook"
DEFAULT_ALLOWED_UPDATES = ["message", "callback_query"]


def build_webhook_url(base_url: str) -> str:
    """Construye la URL pública completa del webhook de Telegram."""
    clean_base = base_url.strip().rstrip("/")
    if not clean_base.lower().startswith(("http://", "https://")):
        raise ValueError(
            "BACKEND_BASE_URL debe incluir el esquema http:// o https://"
        )
    return f"{clean_base}{WEBHOOK_PATH}"


def _require_env(name: str) -> str:
    value = (os.getenv(name) or "").strip()
    if not value:
        raise RuntimeError(f"Falta la variable de entorno requerida: {name}")
    return value


def parse_args(argv: List[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Gestiona el webhook de Telegram para DolarTracker."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Muestra la URL del webhook que se registraría sin llamar a Telegram.",
    )
    mode.add_argument(
        "--info",
        action="store_true",
        help="Consulta el estado actual del webhook registrado en Telegram.",
    )
    mode.add_argument(
        "--delete",
        action="store_true",
        help="Elimina el webhook configurado en Telegram.",
    )
    mode.add_argument(
        "--commands",
        action="store_true",
        help="Registra únicamente el menú nativo de comandos (setMyCommands) en Telegram.",
    )
    return parser.parse_args(argv)


async def _run_async(args: argparse.Namespace) -> int:
    if args.dry_run:
        base_url = (os.getenv("BACKEND_BASE_URL") or "").strip() or "https://example.com"
        webhook_url = build_webhook_url(base_url)
        has_secret = bool((os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip())
        commands_list = ", ".join(f"/{item['command']}" for item in BOT_COMMANDS)
        allowed_str = ",".join(DEFAULT_ALLOWED_UPDATES)
        print(
            f"[DRY-RUN] POST setWebhook -> url={webhook_url} "
            f"(secret_token={'configured' if has_secret else 'missing'}, "
            f"allowed_updates={allowed_str})"
        )
        print(
            f"[DRY-RUN] POST setMyCommands -> {len(BOT_COMMANDS)} comandos ({commands_list})"
        )
        return 0

    token = _require_env("TELEGRAM_BOT_TOKEN")
    client = TelegramBotClient(token=token)

    if args.info:
        info = await client.get_webhook_info()
        if info is None:
            print("No se pudo obtener información del webhook.", file=sys.stderr)
            return 1
        print(json.dumps(info, indent=2, ensure_ascii=False))
        return 0

    if args.delete:
        ok = await client.delete_webhook()
        if not ok:
            print("No se pudo eliminar el webhook.", file=sys.stderr)
            return 1
        print("Webhook eliminado correctamente.")
        return 0

    if args.commands:
        ok = await client.set_my_commands(BOT_COMMANDS)
        if not ok:
            print("No se pudieron registrar los comandos en Telegram.", file=sys.stderr)
            return 1
        print(f"Menú nativo de comandos registrado correctamente ({len(BOT_COMMANDS)} comandos).")
        return 0

    secret = _require_env("TELEGRAM_WEBHOOK_SECRET")
    base_url = _require_env("BACKEND_BASE_URL")
    webhook_url = build_webhook_url(base_url)

    ok = await client.set_webhook(
        url=webhook_url,
        secret_token=secret,
        allowed_updates=DEFAULT_ALLOWED_UPDATES,
    )
    if not ok:
        print("No se pudo registrar el webhook en Telegram.", file=sys.stderr)
        return 1

    commands_ok = await client.set_my_commands(BOT_COMMANDS)
    if not commands_ok:
        print(
            "Webhook registrado, pero no se pudo actualizar el menú nativo (setMyCommands).",
            file=sys.stderr,
        )
        return 1

    print(
        f"Webhook y menú nativo registrados correctamente: {webhook_url} "
        f"({len(BOT_COMMANDS)} comandos)."
    )
    return 0


def main(argv: List[str] | None = None) -> int:
    load_dotenv(dotenv_path=REPO_ROOT / ".env")
    args = parse_args(argv)
    return asyncio.run(_run_async(args))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
