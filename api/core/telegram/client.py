"""Cliente HTTP asíncrono directo para la Bot API de Telegram (vía ``httpx``)."""

from typing import Any, Dict, List, Optional, Union

import httpx

from api.core.config.config import get_settings
from api.core.logging.logger import get_logger
from api.utils.constants.constants import Constants as c

logger = get_logger("telegram")


class TelegramBotClient:
    """Wrapper minimalista para enviar mensajes y configurar webhooks de Telegram."""

    API_BASE_URL = "https://api.telegram.org"

    def __init__(
        self,
        token: Optional[str] = None,
        client: Optional[httpx.AsyncClient] = None,
        timeout: float = c.HTTP_TIMEOUT,
    ):
        self._token = token
        self._client = client
        self._shared_client: Optional[httpx.AsyncClient] = None
        self._timeout = timeout

    def set_shared_client(self, client: Optional[httpx.AsyncClient]) -> None:
        """Registra o limpia el ``httpx.AsyncClient`` compartido a nivel de app."""
        self._shared_client = client

    def _resolve_token(self) -> str:
        if self._token is not None:
            return self._token.strip()
        return (get_settings().TELEGRAM_BOT_TOKEN or "").strip()

    async def _post(
        self,
        method: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Optional[Dict[str, Any]]:
        """Ejecuta una llamada a ``https://api.telegram.org/bot<TOKEN>/<method>``.

        Nunca registra la URL completa ni el token en los logs para evitar
        filtrar credenciales ante errores de red o HTTP.
        """
        token = self._resolve_token()
        if not token:
            logger.warning(
                "Operación Telegram '%s' omitida: TELEGRAM_BOT_TOKEN no configurado.",
                method,
            )
            return None

        url = f"{self.API_BASE_URL}/bot{token}/{method}"
        body = payload or {}
        try:
            if self._client is not None:
                response = await self._client.post(url, json=body)
            elif self._shared_client is not None and not getattr(
                self._shared_client, "is_closed", False
            ):
                response = await self._shared_client.post(
                    url, json=body, timeout=self._timeout
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.post(url, json=body)

            if not (200 <= response.status_code < 300):
                logger.warning(
                    "Telegram API '%s' devolvió HTTP %s.",
                    method,
                    response.status_code,
                )
                return None

            data = response.json()
            if not data.get("ok"):
                logger.warning(
                    "Telegram API '%s' devolvió ok=false (%s).",
                    method,
                    data.get("description", "sin detalle"),
                )
                return None
            return data
        except Exception as exc:
            # No se loggea str(exc) porque httpx puede incluir la URL con el bot token.
            logger.warning(
                "Error llamando a Telegram API '%s': %s.",
                method,
                type(exc).__name__,
            )
            return None

    async def send_message(
        self,
        chat_id: Union[int, str],
        text: str,
        parse_mode: Optional[str] = None,
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Envía un mensaje de texto a un chat de Telegram."""
        payload: Dict[str, Any] = {"chat_id": chat_id, "text": text}
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return (await self._post("sendMessage", payload)) is not None

    async def edit_message_text(
        self,
        chat_id: Union[int, str],
        message_id: int,
        text: str,
        parse_mode: Optional[str] = None,
        reply_markup: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Edita un mensaje existente del bot (p. ej. al navegar botones inline)."""
        payload: Dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
        }
        if parse_mode:
            payload["parse_mode"] = parse_mode
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        return (await self._post("editMessageText", payload)) is not None

    async def answer_callback_query(
        self,
        callback_query_id: str,
        text: Optional[str] = None,
        show_alert: bool = False,
    ) -> bool:
        """Responde a un ``callback_query`` para quitar el indicador de carga en Telegram."""
        payload: Dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        if show_alert:
            payload["show_alert"] = True
        return (await self._post("answerCallbackQuery", payload)) is not None

    async def set_webhook(
        self,
        url: str,
        secret_token: Optional[str] = None,
        allowed_updates: Optional[List[str]] = None,
    ) -> bool:
        """Registra la URL del webhook, secret token y tipos de update en Telegram."""
        payload: Dict[str, Any] = {"url": url}
        if secret_token:
            payload["secret_token"] = secret_token
        if allowed_updates is not None:
            payload["allowed_updates"] = list(allowed_updates)
        return (await self._post("setWebhook", payload)) is not None

    async def get_webhook_info(self) -> Optional[Dict[str, Any]]:
        """Obtiene el estado actual del webhook configurado en Telegram."""
        data = await self._post("getWebhookInfo", {})
        return data.get("result") if data else None

    async def delete_webhook(self) -> bool:
        """Elimina el webhook configurado en Telegram."""
        return (await self._post("deleteWebhook", {})) is not None

    async def set_my_commands(self, commands: List[Dict[str, str]]) -> bool:
        """Registra los comandos visibles en el menú nativo del bot."""
        return (await self._post("setMyCommands", {"commands": commands})) is not None
