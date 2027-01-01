"""Controller webhook para recibir updates del bot de Telegram."""

import hmac
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status

from api.controller.venezuela_controller import dollar_service
from api.core.config.config import get_settings
from api.core.dependencies import (
    get_telegram_client,
    get_telegram_command_handler,
)
from api.core.logging.logger import get_logger
from api.core.response.response_wrapper import api_response
from api.core.telegram import TelegramBotClient, TelegramCommandHandler
from api.core.telegram.commands import WELCOME_MESSAGE
from api.schemas.schemas import BaseResponse, ErrorResponse

logger = get_logger("telegram")

router = APIRouter(prefix="/telegram", tags=["Telegram"])
telegram_client = TelegramBotClient()
command_handler = TelegramCommandHandler(dollar_service=dollar_service)


async def verify_telegram_webhook_secret(request: Request) -> None:
    """Valida ``X-Telegram-Bot-Api-Secret-Token`` en modo *fail-closed*."""
    expected_secret = (get_settings().TELEGRAM_WEBHOOK_SECRET or "").strip()
    header_secret = (request.headers.get("X-Telegram-Bot-Api-Secret-Token") or "").strip()

    if not expected_secret or not header_secret or not hmac.compare_digest(
        header_secret, expected_secret
    ):
        logger.warning("Petición rechazada en /telegram/webhook: secret token inválido o ausente.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Webhook secret de Telegram inválido o ausente.",
        )


@router.post(
    "/webhook",
    summary="Recibe updates del bot de Telegram vía webhook",
    description="Endpoint invocado por Telegram Bot API para procesar mensajes y `callback_query` entrantes. Valida `X-Telegram-Bot-Api-Secret-Token` en modo *fail-closed* y responde con formato HTML y teclados inline interactivos.",
    dependencies=[Depends(verify_telegram_webhook_secret)],
    response_model=BaseResponse[dict],
    status_code=status.HTTP_200_OK,
    responses={
        200: {"model": BaseResponse[dict], "description": "Update procesado"},
        401: {"model": ErrorResponse, "description": "Secret token de webhook inválido o ausente"},
    },
)
async def telegram_webhook(
    request: Request,
    tg_client: TelegramBotClient = Depends(get_telegram_client),
    handler: TelegramCommandHandler = Depends(get_telegram_command_handler),
):
    """Procesa updates entrantes de Telegram (mensajes y ``callback_query``)."""
    try:
        payload = await request.json()
    except Exception:
        return api_response({"handled": False, "command": None})

    if not isinstance(payload, dict):
        return api_response({"handled": False, "command": None})

    callback_query = payload.get("callback_query")
    if isinstance(callback_query, dict):
        callback_id = callback_query.get("id")
        data = callback_query.get("data")
        cb_message = callback_query.get("message")
        chat = cb_message.get("chat") if isinstance(cb_message, dict) else None
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        message_id = cb_message.get("message_id") if isinstance(cb_message, dict) else None

        if chat_id is not None and isinstance(data, str) and data.strip():
            action, bot_reply = await handler.handle_callback(data, chat_id=chat_id)
            if isinstance(message_id, int):
                await tg_client.edit_message_text(
                    chat_id,
                    message_id,
                    bot_reply.text,
                    parse_mode="HTML",
                    reply_markup=bot_reply.reply_markup,
                )
            else:
                await tg_client.send_message(
                    chat_id,
                    bot_reply.text,
                    parse_mode="HTML",
                    reply_markup=bot_reply.reply_markup,
                )
            if callback_id:
                await tg_client.answer_callback_query(
                    str(callback_id), text=bot_reply.callback_toast
                )
            return api_response({"handled": True, "command": action})

        if callback_id:
            await tg_client.answer_callback_query(str(callback_id))
        return api_response({"handled": False, "command": None})

    handled = False
    command: Optional[str] = None
    message = payload.get("message")
    if isinstance(message, dict):
        chat = message.get("chat") or {}
        chat_id = chat.get("id") if isinstance(chat, dict) else None
        text = message.get("text")
        if chat_id is not None and isinstance(text, str) and text.strip():
            command, bot_reply = await handler.handle_message(text, chat_id=chat_id)
            await tg_client.send_message(
                chat_id,
                bot_reply.text,
                parse_mode="HTML",
                reply_markup=bot_reply.reply_markup,
            )
            handled = True

    return api_response({"handled": handled, "command": command})
