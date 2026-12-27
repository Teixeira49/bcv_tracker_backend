"""Comandos, parsing y formateo HTML para el bot de Telegram de DolarTracker."""

import html
from typing import Dict, List, Optional, Tuple

from api.core.logging.logger import get_logger
from api.models.market_request import MarketMode, MarketName, MarketSelection, PLATFORM_BY_MARKET
from api.services.dollar_services import DollarService
from api.utils.constants.constants import Constants as c

logger = get_logger("telegram")

MAX_TELEGRAM_MESSAGE_LENGTH = 4000

BOT_COMMANDS: List[Dict[str, str]] = [
    {"command": "tasas", "description": "Ver resumen de todas las tasas"},
    {"command": "dolar", "description": "Ver tasas del dólar por fuente"},
    {"command": "mercado", "description": "Consultar un mercado (ej: /mercado bcv)"},
    {"command": "help", "description": "Mostrar ayuda y lista de comandos"},
    {"command": "start", "description": "Iniciar el bot y ver la guía rápida"},
]

MARKET_ALIASES: Dict[str, MarketName] = {
    "bcv": MarketName.BCV,
    "yadio": MarketName.YADIO,
    "binance": MarketName.BINANCE,
    "bybit": MarketName.BYBIT,
    "okx": MarketName.OKX,
    "bitget": MarketName.BITGET,
    "airtm": MarketName.AIRTM,
    "dolarapi": MarketName.DOLARAPI,
    "exchangemonitor": MarketName.EXCHANGE_MONITOR,
    "exchange_monitor": MarketName.EXCHANGE_MONITOR,
    "exchange-monitor": MarketName.EXCHANGE_MONITOR,
}

VALID_MARKET_NAMES: Tuple[str, ...] = (
    "airtm",
    "bcv",
    "binance",
    "bitget",
    "bybit",
    "dolarapi",
    "exchangemonitor",
    "okx",
    "yadio",
)

_CRYPTO_PLATFORMS = frozenset({
    c.BINANCE_NAME,
    c.BYBIT_NAME,
    c.OKX_NAME,
    c.BITGET_NAME,
})

_VARIANT_LABELS: Dict[str, str] = {
    "buy": "Compra",
    "sell": "Venta",
    "average": "Promedio",
    "oficial": "Oficial",
    "paralelo": "Paralelo",
}

_VALID_MARKETS_INLINE = ", ".join(f"<code>{name}</code>" for name in VALID_MARKET_NAMES)

WELCOME_MESSAGE = (
    "<b>¡Hola! Soy el bot de DolarTracker.</b>\n\n"
    "Consulta las tasas almacenadas en base de datos de forma rápida con estos comandos:\n"
    "• /tasas — Resumen de todas las tasas por fuente\n"
    "• /dolar — Tasas del dólar (USD/USDT) por fuente\n"
    "• <code>/mercado &lt;nombre&gt;</code> — Consultar una fuente específica (ej: <code>/mercado bcv</code>)\n"
    "• /help — Ver la ayuda completa y los mercados disponibles"
)

HELP_MESSAGE = (
    "<b>Comandos disponibles en DolarTracker</b>\n\n"
    "• /tasas — Resumen completo de todas las fuentes\n"
    "• /dolar — Tasas del dólar por mercado (USD / USDT)\n"
    "• <code>/mercado &lt;nombre&gt;</code> — Tasas de una fuente puntual\n"
    "• /help — Mostrar esta ayuda\n"
    "• /start — Mensaje de bienvenida y guía rápida\n\n"
    f"<b>Mercados válidos:</b> {_VALID_MARKETS_INLINE}\n"
    "<b>Ejemplo:</b> <code>/mercado bcv</code> o <code>/mercado exchangemonitor</code>"
)

FALLBACK_MESSAGE = (
    "No reconocí ese comando o mensaje.\n"
    "Usa /help para ver la guía completa o /tasas para consultar el resumen actual."
)

_MERCADO_USAGE_MESSAGE = (
    "Debes indicar un mercado válido.\n"
    f"<b>Mercados disponibles:</b> {_VALID_MARKETS_INLINE}\n"
    "<b>Ejemplos:</b> <code>/mercado bcv</code>, <code>/mercado binance</code>, "
    "<code>/mercado exchangemonitor</code>"
)

_READ_ERROR_MESSAGE = (
    "⚠️ No se pudieron consultar las tasas en este momento. "
    "Intenta nuevamente en unos minutos."
)

_TRUNCATION_NOTE = (
    "\n\n... y más resultados. Usa <code>/mercado &lt;nombre&gt;</code> "
    "para ver una fuente específica."
)


def parse_command(text: str) -> Tuple[Optional[str], str]:
    """Extrae ``(comando_normalizado, argumentos)`` de un mensaje de texto."""
    stripped = (text or "").strip()
    if not stripped:
        return None, ""
    parts = stripped.split(None, 1)
    first_token = parts[0]
    if first_token.startswith("/"):
        command = first_token.split("@", 1)[0].lower()
        args = parts[1].strip() if len(parts) > 1 else ""
        return command, args
    return None, stripped


def _format_variant(variant: Optional[str]) -> str:
    """Traduce el identificador interno de variante a una etiqueta legible."""
    if not variant:
        return ""
    key = str(variant).strip().lower()
    if key in ("", "na"):
        return ""
    return _VARIANT_LABELS.get(key, key)


def _format_rate_line(row: dict) -> str:
    """Formatea una fila de tasa individual en HTML seguro para Telegram."""
    code = str(row.get("code") or "").strip().upper() or "N/A"
    variant_label = _format_variant(row.get("variant"))
    label = f"{code} ({variant_label})" if variant_label else code

    value = row.get("value")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value_str = f"Bs. {float(value):,.2f}"
    else:
        value_str = html.escape(str(value or "N/D"))

    change = row.get("change")
    if isinstance(change, (int, float)) and not isinstance(change, bool) and change != 0:
        sign = "+" if change > 0 else ""
        change_str = f" ({sign}{float(change):.2f}%)"
    else:
        change_str = ""

    return f"• <b>{html.escape(label)}</b>: {value_str}{change_str}"


def format_rates_message(title: str, rows: List[dict], empty_message: str) -> str:
    """Agrupa filas por plataforma y construye un mensaje HTML acotado."""
    if not rows:
        return empty_message

    grouped: Dict[str, List[dict]] = {}
    for row in rows:
        platform = str(row.get("platform") or "Otras fuentes").strip() or "Otras fuentes"
        grouped.setdefault(platform, []).append(row)

    header = f"<b>{html.escape(title)}</b>"
    budget = MAX_TELEGRAM_MESSAGE_LENGTH - len(_TRUNCATION_NOTE)
    lines: List[str] = [header]
    current_length = len(header)
    truncated = False

    for platform, platform_rows in grouped.items():
        platform_header = f"\n<b>{html.escape(platform)}</b>"
        first_line = _format_rate_line(platform_rows[0])
        min_block_len = len(platform_header) + 1 + len(first_line)
        if current_length + 1 + min_block_len > budget:
            truncated = True
            break

        lines.append(platform_header)
        current_length += 1 + len(platform_header)

        for row in platform_rows:
            rate_line = _format_rate_line(row)
            if current_length + 1 + len(rate_line) > budget:
                truncated = True
                break
            lines.append(rate_line)
            current_length += 1 + len(rate_line)

        if truncated:
            break

    rendered = "\n".join(lines)
    if truncated:
        return f"{rendered}{_TRUNCATION_NOTE}"
    return rendered


class TelegramCommandHandler:
    """Despacha comandos del bot consultando ``DollarService`` desde BD."""

    def __init__(self, dollar_service: Optional[DollarService] = None):
        self._dollar_service = dollar_service or DollarService()

    async def _read_markets(
        self, markets: Dict[MarketName, MarketMode]
    ) -> Tuple[Optional[List[dict]], Optional[str]]:
        try:
            rows = await self._dollar_service.read_from_selection(
                MarketSelection(markets=markets)
            )
            return rows, None
        except Exception as exc:
            logger.warning("Error consultando tasas para Telegram: %s", type(exc).__name__)
            return None, _READ_ERROR_MESSAGE

    async def handle_text(self, text: str) -> Tuple[Optional[str], str]:
        """Procesa un texto entrante y retorna ``(command, html_reply)``."""
        command, args = parse_command(text)

        if command == "/start":
            return "/start", WELCOME_MESSAGE

        if command == "/help":
            return "/help", HELP_MESSAGE

        if command == "/tasas":
            markets = {m: MarketMode.DB_ALL for m in MarketName}
            rows, err = await self._read_markets(markets)
            if err:
                return "/tasas", err
            reply = format_rates_message(
                "📊 Resumen de tasas (DolarTracker)",
                rows or [],
                "No hay tasas almacenadas en base de datos en este momento.",
            )
            return "/tasas", reply

        if command == "/dolar":
            dollar_only_markets = {
                MarketName.BCV,
                MarketName.YADIO,
                MarketName.AIRTM,
                MarketName.DOLARAPI,
            }
            markets = {
                m: (MarketMode.DB_DOLLAR if m in dollar_only_markets else MarketMode.DB_ALL)
                for m in MarketName
            }
            rows, err = await self._read_markets(markets)
            if err:
                return "/dolar", err
            filtered = [
                row
                for row in (rows or [])
                if row.get("platform") not in _CRYPTO_PLATFORMS
                or str(row.get("code") or "").upper() == "USDT"
            ]
            reply = format_rates_message(
                "💵 Tasas del dólar por fuente",
                filtered,
                "No hay tasas del dólar almacenadas en base de datos en este momento.",
            )
            return "/dolar", reply

        if command == "/mercado":
            target = args.split()[0].lower() if args else ""
            market = MARKET_ALIASES.get(target)
            if market is None:
                return "/mercado", _MERCADO_USAGE_MESSAGE

            rows, err = await self._read_markets({market: MarketMode.DB_ALL})
            if err:
                return "/mercado", err
            platform_name = PLATFORM_BY_MARKET[market]
            reply = format_rates_message(
                f"🏦 Tasas de {platform_name}",
                rows or [],
                f"No hay tasas almacenadas para {html.escape(platform_name)} en este momento.",
            )
            return "/mercado", reply

        return command, FALLBACK_MESSAGE
