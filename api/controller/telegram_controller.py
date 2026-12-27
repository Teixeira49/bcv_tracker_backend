"""Controller webhook para recibir updates del bot de Telegram."""

import hmac
import os
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status

from api.core.logging.logger import get_logger
from api.core.response.response_wrapper import api_response
from api.core.telegram import TelegramBotClient
from api.models.schemas import BaseResponse, ErrorResponse

logger = get_logger("telegram")

router = APIRouter(prefix="/telegram", tags=["Telegram"])
telegram_client = TelegramBotClient()

WELCOME_MESSAGE = (
    "¡Hola! Soy el bot de DolarTracker.\n"
    "El webhook ya está conectado correctamente. "
    "Pronto podrás consultar las tasas desde aquí."
)


async def verify_telegram_webhook_secret(request: Request) -> None:
    """Valida ``X-Telegram-Bot-Api-Secret-Token`` en modo *fail-closed*."""
    expected_secret = (os.getenv("TELEGRAM_WEBHOOK_SECRET") or "").strip()
    header_secret = (request.headers.get("X-Telegram-Bot-Api-Secret-Token") or "").strip()

    if not expected_secret or not header_secret or not hmac.compare_digest(
        header_secret, expected_secret
    ):
        logger.warning("Petición rechazada en /telegram/webhook: secret token inválido o ausente.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Webhook secret de Telegram inválido o ausente.",
        )


def _extract_command(text: str) -> Optional[str]:
    """Extrae el comando normalizado (ej. ``'/start'``) de un mensaje de texto."""
    stripped = text.strip()
    if not stripped:
        return None
    first_token = stripped.split()[0]
    if not first_token.startswith("/"):
        return None
    return first_token.split("@", 1)[0].lower()


@router.post(
    "/webhook",
    summary="Recibe updates del bot de Telegram vía webhook",
    description="Endpoint invocado por Telegram Bot API para procesar mensajes entrantes. Valida `X-Telegram-Bot-Api-Secret-Token` en modo *fail-closed* y responde al comando mínimo `/start`.",
    dependencies=[Depends(verify_telegram_webhook_secret)],
    response_model=BaseResponse[dict],
    status_code=status.HTTP_200_OK,
    responses={
        200: {"model": BaseResponse[dict], "description": "Update procesado"},
        401: {"model": ErrorResponse, "description": "Secret token de webhook inválido o ausente"},
    },
)
async def telegram_webhook(request: Request):
    """Procesa un update entrante de Telegram y responde al comando ``/start``."""
    try:
        payload = await request.json()
    except Exception:
        return api_response({"handled": False, "command": None})

    if not isinstance(payload, dict):
        return api_response({"handled": False, "command": None})

    handled = False
    command: Optional[str] = None
    message = payload.get("message")
    if isinstance(message, dict):
        chat = message.get("chat") or {}
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        text = message.get("text")
        if chat_id is not None and isinstance(text, str):
            command = _extract_command(text)
            if command == "/start":
                await telegram_client.send_message(chat_id, WELCOME_MESSAGE)
                handled = True

    return api_response({"handled": handled, "command": command})
