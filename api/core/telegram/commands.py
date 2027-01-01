"""Comandos, teclados inline, paginación y formateo HTML para el bot de Telegram."""

from dataclasses import dataclass
import asyncio
import html
from typing import Any, Awaitable, Callable, Dict, List, Optional, Protocol, Tuple

from api.core.logging.logger import get_logger
from api.core.telegram.admin import is_admin_chat_id
from api.schemas.market_request import MarketMode, MarketName, MarketSelection, PLATFORM_BY_MARKET
from api.utils.constants.constants import Constants as c


class RateReaderProtocol(Protocol):
    """Contrato estructural mínimo para consultar tasas desde ``TelegramCommandHandler``."""

    async def read_from_selection(self, selection: MarketSelection) -> List[Dict[str, Any]]: ...


HealthSnapshotLoader = Callable[[], Dict[str, Any]]
_default_rate_reader_factory: Optional[Callable[[], RateReaderProtocol]] = None
_default_health_snapshot_loader: Optional[HealthSnapshotLoader] = None


def set_default_command_dependencies(
    *,
    rate_reader_factory: Optional[Callable[[], RateReaderProtocol]] = None,
    health_snapshot_loader: Optional[HealthSnapshotLoader] = None,
) -> None:
    """Registra fábricas por defecto desde el Composition Root (cero imports hacia ``services/``)."""
    global _default_rate_reader_factory, _default_health_snapshot_loader
    if rate_reader_factory is not None:
        _default_rate_reader_factory = rate_reader_factory
    if health_snapshot_loader is not None:
        _default_health_snapshot_loader = health_snapshot_loader

logger = get_logger("telegram")

MAX_TELEGRAM_MESSAGE_LENGTH = 4000
RATES_ALL_PAGE_SIZE = 3
RATES_USD_PAGE_SIZE = 4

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

_CANONICAL_MARKET_KEY: Dict[MarketName, str] = {
    MarketName.BCV: "bcv",
    MarketName.YADIO: "yadio",
    MarketName.BINANCE: "binance",
    MarketName.BYBIT: "bybit",
    MarketName.OKX: "okx",
    MarketName.BITGET: "bitget",
    MarketName.AIRTM: "airtm",
    MarketName.DOLARAPI: "dolarapi",
    MarketName.EXCHANGE_MONITOR: "exchangemonitor",
}

_MARKET_BUTTON_LABELS: Tuple[Tuple[str, str], ...] = (
    ("bcv", "🏛️ BCV"),
    ("yadio", "💱 Yadio"),
    ("dolarapi", "📊 DolarAPI"),
    ("binance", "🟡 Binance"),
    ("bybit", "⚫ Bybit"),
    ("okx", "⚪ OKX"),
    ("bitget", "🔵 Bitget"),
    ("airtm", "🟦 Airtm"),
    ("exchangemonitor", "📈 Exch. Monitor"),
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
}

_MARKET_TYPE_LABELS: Dict[str, str] = {
    "official": "Oficial",
    "parallel": "Paralelo",
}

_VALID_MARKETS_INLINE = ", ".join(f"<code>{name}</code>" for name in VALID_MARKET_NAMES)

WELCOME_MESSAGE = (
    "🇻🇪 <b>DolarTracker | Monitor Cambiario</b>\n\n"
    "Consulta las tasas almacenadas en base de datos desde los botones o usando comandos:\n"
    "• /tasas — Resumen paginado de todas las fuentes\n"
    "• /dolar — Tasas del dólar (USD / USDT) por fuente\n"
    "• <code>/mercado &lt;nombre&gt;</code> — Consultar una fuente puntual (ej: <code>/mercado bcv</code>)\n"
    "• /help — Ver la ayuda completa y los mercados disponibles"
)

HELP_MESSAGE = (
    "🇻🇪 <b>DolarTracker | Ayuda y Comandos</b>\n\n"
    "• /tasas — Resumen paginado de todas las fuentes\n"
    "• /dolar — Tasas del dólar por mercado (USD / USDT)\n"
    "• <code>/mercado &lt;nombre&gt;</code> — Tasas de una fuente puntual\n"
    "• /help — Mostrar esta ayuda\n"
    "• /start — Menú principal y guía rápida\n\n"
    f"<b>Mercados válidos:</b> {_VALID_MARKETS_INLINE}\n"
    "<b>Ejemplo:</b> <code>/mercado bcv</code> o usa el botón <b>🏦 Elegir mercado</b>."
)

MARKETS_MENU_MESSAGE = (
    "🏦 <b>DolarTracker | Selecciona un mercado</b>\n\n"
    "Elige una fuente para consultar sus tasas guardadas:"
)

FALLBACK_MESSAGE = (
    "No reconocí ese comando o mensaje.\n"
    "Usa /help para ver la guía completa, /tasas para ver el resumen o selecciona una opción abajo."
)

_MERCADO_USAGE_MESSAGE = (
    "Debes indicar un mercado válido o elegir uno desde los botones:\n"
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


@dataclass(frozen=True)
class BotReply:
    """Respuesta estructurada del bot con texto HTML, teclado inline y toast opcional."""

    text: str
    reply_markup: Optional[Dict[str, Any]] = None
    callback_toast: Optional[str] = None


def _btn(text: str, callback_data: str) -> Dict[str, str]:
    return {"text": text, "callback_data": callback_data}


def build_main_menu_keyboard(is_admin: bool = False) -> Dict[str, Any]:
    """Teclado inline principal de DolarTracker (botón de salud solo para admins)."""
    rows = [
        [_btn("📊 Todas las tasas", "rates:all:1"), _btn("💵 Dólar por fuente", "rates:usd:1")],
        [_btn("🏦 Elegir mercado", "menu:markets"), _btn("❓ Ayuda", "menu:help")],
    ]
    if is_admin:
        rows.append([_btn("🩺 Salud proveedores", "admin:health")])
    return {"inline_keyboard": rows}


def build_admin_health_keyboard() -> Dict[str, Any]:
    """Teclado inline exclusivo de administrador para refrescar salud de proveedores."""
    return {
        "inline_keyboard": [
            [_btn("🔄 Refrescar", "admin:health"), _btn("⬅️ Menú", "menu:home")],
        ]
    }


def format_providers_health_message(snapshot: Dict[str, Any]) -> str:
    """Formatea el snapshot de ``provider_health`` en HTML compacto para Telegram."""
    badge_by_status = {
        "ok": "🟢",
        "degraded": "🟡",
        "down": "🔴",
        "unknown": "⚪",
    }
    overall = str(snapshot.get("overall_status") or "unknown").lower()
    overall_badge = badge_by_status.get(overall, "⚪")
    stale = bool(snapshot.get("stale"))
    last_updated = html.escape(str(snapshot.get("last_updated_at") or "nunca"))

    lines = [
        "🩺 <b>DolarTracker | Salud de proveedores</b>",
        f"Estado global: {overall_badge} <b>{html.escape(overall.upper())}</b>"
        + (" • ⚠️ <b>STALE</b>" if stale else ""),
        f"Última actualización: <code>{last_updated}</code>",
        "",
    ]

    for item in snapshot.get("providers", []):
        st = str(item.get("status") or "unknown").lower()
        badge = badge_by_status.get(st, "⚪")
        name = html.escape(str(item.get("provider") or item.get("market_key") or "N/D"))
        extras: List[str] = []
        if item.get("last_error_category") and st != "ok":
            extras.append(html.escape(str(item["last_error_category"])))
        if item.get("last_http_status") and st != "ok":
            extras.append(f"HTTP {item['last_http_status']}")
        failures = int(item.get("consecutive_failures") or 0)
        if failures > 0:
            extras.append(f"fallos={failures}")
        latency = item.get("last_latency_ms")
        if isinstance(latency, int) and st == "ok":
            extras.append(f"{latency}ms")
        suffix = f" ({', '.join(extras)})" if extras else ""
        lines.append(f"{badge} <b>{name}</b>: {html.escape(st)}{suffix}")

    return "\n".join(lines)[:MAX_TELEGRAM_MESSAGE_LENGTH]


def build_markets_keyboard() -> Dict[str, Any]:
    """Teclado inline con los 9 mercados disponibles agrupados en filas de 3."""
    rows: List[List[Dict[str, str]]] = []
    current_row: List[Dict[str, str]] = []
    for alias, label in _MARKET_BUTTON_LABELS:
        current_row.append(_btn(label, f"mkt:{alias}"))
        if len(current_row) == 3:
            rows.append(current_row)
            current_row = []
    if current_row:
        rows.append(current_row)
    rows.append([_btn("📊 Todas las tasas", "rates:all:1"), _btn("⬅️ Menú", "menu:home")])
    return {"inline_keyboard": rows}


def build_pagination_keyboard(prefix: str, page: int, total_pages: int) -> Dict[str, Any]:
    """Teclado inline con controles de paginación y regreso al menú."""
    rows: List[List[Dict[str, str]]] = []
    if total_pages > 1:
        nav_row: List[Dict[str, str]] = []
        if page > 1:
            nav_row.append(_btn("◀️ Anterior", f"{prefix}:{page - 1}"))
        nav_row.append(_btn(f"📄 {page}/{total_pages}", f"{prefix}:{page}"))
        if page < total_pages:
            nav_row.append(_btn("Siguiente ▶️", f"{prefix}:{page + 1}"))
        rows.append(nav_row)

    rows.append([
        _btn("🔄 Actualizar", f"{prefix}:{page}"),
        _btn("🏦 Mercados", "menu:markets"),
        _btn("⬅️ Menú", "menu:home"),
    ])
    return {"inline_keyboard": rows}


def build_market_detail_keyboard(market_key: str) -> Dict[str, Any]:
    """Teclado inline para refrescar un mercado o volver a otros menús."""
    return {
        "inline_keyboard": [
            [_btn("🔄 Actualizar", f"mkt:{market_key}"), _btn("🏦 Otros mercados", "menu:markets")],
            [_btn("📊 Todas las tasas", "rates:all:1"), _btn("⬅️ Menú", "menu:home")],
        ]
    }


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


def _format_market_type(market_type: Optional[str]) -> str:
    """Traduce el eje de mercado (``official``/``parallel``) a una etiqueta legible."""
    if not market_type:
        return ""
    key = str(market_type).strip().lower()
    if key in ("", "na"):
        return ""
    return _MARKET_TYPE_LABELS.get(key, key)


def _format_rate_line(row: dict) -> str:
    """Formatea una fila de tasa individual en HTML seguro y fácil de copiar."""
    code = str(row.get("code") or "").strip().upper() or "N/A"
    variant_label = _format_variant(row.get("variant"))
    market_label = _format_market_type(row.get("market_type"))
    qualifier = variant_label or market_label
    label = f"{code} ({qualifier})" if qualifier else code

    value = row.get("value")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        value_str = f"<code>Bs. {float(value):,.2f}</code>"
    else:
        value_str = html.escape(str(value or "N/D"))

    change = row.get("change")
    if isinstance(change, (int, float)) and not isinstance(change, bool) and change != 0:
        trend = "📈" if change > 0 else "📉"
        sign = "+" if change > 0 else ""
        change_str = f"  {trend} {sign}{float(change):.2f}%"
    else:
        change_str = ""

    return f"• <b>{html.escape(label)}</b>: {value_str}{change_str}"


def _group_rows_by_platform(rows: List[dict]) -> Dict[str, List[dict]]:
    grouped: Dict[str, List[dict]] = {}
    for row in rows:
        platform = str(row.get("platform") or "Otras fuentes").strip() or "Otras fuentes"
        grouped.setdefault(platform, []).append(row)
    return grouped


def _extract_latest_update_label(rows: List[dict]) -> Optional[str]:
    timestamps = [
        str(row["updateDate"]).strip()
        for row in rows
        if isinstance(row.get("updateDate"), str) and row["updateDate"].strip()
    ]
    if not timestamps:
        return None
    latest = max(timestamps)
    if len(latest) >= 16 and "T" in latest[:11]:
        return latest[:16].replace("T", " ")
    return latest[:19]


def _render_grouped_lines(
    header: str,
    grouped: Dict[str, List[dict]],
    footer: Optional[str] = None,
) -> str:
    """Renderiza plataformas y líneas dentro de ``MAX_TELEGRAM_MESSAGE_LENGTH``."""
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
    if footer and len(rendered) + len(footer) <= MAX_TELEGRAM_MESSAGE_LENGTH:
        return f"{rendered}{footer}"
    return rendered


def format_rates_message(title: str, rows: List[dict], empty_message: str) -> str:
    """Agrupa filas por plataforma y construye un mensaje HTML acotado."""
    if not rows:
        return empty_message
    return _render_grouped_lines(f"<b>{html.escape(title)}</b>", _group_rows_by_platform(rows))


def format_paginated_rates_message(
    title: str,
    rows: List[dict],
    empty_message: str,
    page: int = 1,
    page_size: int = RATES_ALL_PAGE_SIZE,
) -> Tuple[str, int, int]:
    """Formatea tasas agrupadas y paginadas por plataforma respetando el límite HTML."""
    if not rows:
        return empty_message, 1, 1

    grouped = _group_rows_by_platform(rows)
    platforms = list(grouped.keys())
    effective_size = max(1, page_size)
    total_pages = max(1, (len(platforms) + effective_size - 1) // effective_size)
    safe_page = max(1, min(page, total_pages))

    start = (safe_page - 1) * effective_size
    page_platforms = platforms[start : start + effective_size]
    page_grouped = {platform: grouped[platform] for platform in page_platforms}
    page_rows = [row for platform in page_platforms for row in grouped[platform]]

    page_suffix = f" (Página {safe_page}/{total_pages})" if total_pages > 1 else ""
    header = f"<b>{html.escape(title)}{html.escape(page_suffix)}</b>"

    latest_ts = _extract_latest_update_label(page_rows)
    footer = f"\n\n🕒 <i>Actualizado: {html.escape(latest_ts)}</i>" if latest_ts else None

    rendered = _render_grouped_lines(header, page_grouped, footer=footer)
    return rendered, safe_page, total_pages


def _parse_page_arg(raw_page: str) -> int:
    try:
        return max(1, int(raw_page))
    except (TypeError, ValueError):
        return 1


class TelegramCommandHandler:
    """Despacha comandos y callbacks del bot usando dependencias inyectadas."""

    def __init__(
        self,
        dollar_service: Optional[RateReaderProtocol] = None,
        health_snapshot_loader: Optional[HealthSnapshotLoader] = None,
    ):
        if dollar_service is None and _default_rate_reader_factory is not None:
            dollar_service = _default_rate_reader_factory()
        self._dollar_service = dollar_service
        self._health_snapshot_loader = health_snapshot_loader

    def set_dollar_service(self, dollar_service: RateReaderProtocol) -> None:
        """Actualiza la instancia compartida de lectura de tasas."""
        self._dollar_service = dollar_service

    def set_health_snapshot_loader(
        self, loader: Optional[HealthSnapshotLoader]
    ) -> None:
        """Actualiza el callback de lectura de salud de proveedores."""
        self._health_snapshot_loader = loader

    async def _read_markets(
        self, markets: Dict[MarketName, MarketMode]
    ) -> Tuple[Optional[List[dict]], Optional[str]]:
        if self._dollar_service is None:
            logger.warning("TelegramCommandHandler sin servicio de tasas configurado")
            return None, _READ_ERROR_MESSAGE
        try:
            rows = await self._dollar_service.read_from_selection(
                MarketSelection(markets=markets)
            )
            return rows, None
        except Exception as exc:
            logger.warning("Error consultando tasas para Telegram: %s", type(exc).__name__)
            return None, _READ_ERROR_MESSAGE

    async def _build_all_rates_reply(
        self, page: int = 1, toast: Optional[str] = None
    ) -> BotReply:
        markets = {m: MarketMode.DB_ALL for m in MarketName}
        rows, err = await self._read_markets(markets)
        if err:
            return BotReply(err, build_main_menu_keyboard(), callback_toast="Error consultando BD")

        text, safe_page, total_pages = format_paginated_rates_message(
            "📊 DolarTracker | Resumen de tasas",
            rows or [],
            "No hay tasas almacenadas en base de datos en este momento.",
            page=page,
            page_size=RATES_ALL_PAGE_SIZE,
        )
        markup = (
            build_pagination_keyboard("rates:all", safe_page, total_pages)
            if rows
            else build_main_menu_keyboard()
        )
        return BotReply(text, markup, callback_toast=toast)

    async def _build_dollar_rates_reply(
        self, page: int = 1, toast: Optional[str] = None
    ) -> BotReply:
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
            return BotReply(err, build_main_menu_keyboard(), callback_toast="Error consultando BD")

        filtered = [
            row
            for row in (rows or [])
            if row.get("platform") not in _CRYPTO_PLATFORMS
            or str(row.get("code") or "").upper() == "USDT"
        ]
        text, safe_page, total_pages = format_paginated_rates_message(
            "💵 DolarTracker | Dólar por fuente",
            filtered,
            "No hay tasas del dólar almacenadas en base de datos en este momento.",
            page=page,
            page_size=RATES_USD_PAGE_SIZE,
        )
        markup = (
            build_pagination_keyboard("rates:usd", safe_page, total_pages)
            if filtered
            else build_main_menu_keyboard()
        )
        return BotReply(text, markup, callback_toast=toast)

    async def _build_market_reply(
        self, market: MarketName, toast: Optional[str] = None
    ) -> BotReply:
        rows, err = await self._read_markets({market: MarketMode.DB_ALL})
        if err:
            return BotReply(err, build_markets_keyboard(), callback_toast="Error consultando BD")

        platform_name = PLATFORM_BY_MARKET[market]
        canonical_key = _CANONICAL_MARKET_KEY[market]
        text, _, _ = format_paginated_rates_message(
            f"🏦 DolarTracker | {platform_name}",
            rows or [],
            f"No hay tasas almacenadas para {html.escape(platform_name)} en este momento.",
            page=1,
            page_size=1,
        )
        return BotReply(text, build_market_detail_keyboard(canonical_key), callback_toast=toast)

    async def _build_admin_health_reply(
        self, toast: Optional[str] = None
    ) -> BotReply:
        loader = (
            self._health_snapshot_loader
            if self._health_snapshot_loader is not None
            else _default_health_snapshot_loader
        )
        if loader is None:
            return BotReply(
                "⚠️ No se pudo consultar el estado de salud en este momento.",
                build_admin_health_keyboard(),
                callback_toast="Error consultando salud",
            )
        try:
            snapshot = await asyncio.to_thread(loader)
        except Exception:
            logger.exception("Error consultando salud de proveedores desde Telegram")
            return BotReply(
                "⚠️ No se pudo consultar el estado de salud en este momento.",
                build_admin_health_keyboard(),
                callback_toast="Error consultando salud",
            )
        return BotReply(
            format_providers_health_message(snapshot),
            build_admin_health_keyboard(),
            callback_toast=toast,
        )

    async def handle_message(
        self, text: str, chat_id: Any = None
    ) -> Tuple[Optional[str], BotReply]:
        """Procesa un comando o mensaje y retorna ``(command, BotReply)``."""
        command, args = parse_command(text)
        is_admin = await is_admin_chat_id(chat_id)

        if command == "/start":
            return "/start", BotReply(
                WELCOME_MESSAGE, build_main_menu_keyboard(is_admin=is_admin)
            )

        if command == "/help":
            return "/help", BotReply(
                HELP_MESSAGE, build_main_menu_keyboard(is_admin=is_admin)
            )

        if command == "/tasas":
            return "/tasas", await self._build_all_rates_reply(page=1)

        if command == "/dolar":
            return "/dolar", await self._build_dollar_rates_reply(page=1)

        if command == "/mercado":
            target = args.split()[0].lower() if args else ""
            market = MARKET_ALIASES.get(target)
            if market is None:
                return "/mercado", BotReply(_MERCADO_USAGE_MESSAGE, build_markets_keyboard())
            return "/mercado", await self._build_market_reply(market)

        if command == "/salud" and is_admin:
            return "/salud", await self._build_admin_health_reply()

        return command, BotReply(
            FALLBACK_MESSAGE, build_main_menu_keyboard(is_admin=is_admin)
        )

    async def handle_text(self, text: str, chat_id: Any = None) -> Tuple[Optional[str], str]:
        """Wrapper compatible que retorna únicamente ``(command, html_reply)``."""
        command, reply = await self.handle_message(text, chat_id=chat_id)
        return command, reply.text

    async def handle_callback(
        self, callback_data: str, chat_id: Any = None
    ) -> Tuple[str, BotReply]:
        """Resuelve ``callback_data`` bajo lista blanca estricta sin reflejar el input."""
        raw = (callback_data or "").strip()
        is_admin = await is_admin_chat_id(chat_id)

        if raw == "menu:home":
            return "menu:home", BotReply(
                WELCOME_MESSAGE, build_main_menu_keyboard(is_admin=is_admin)
            )

        if raw == "menu:markets":
            return "menu:markets", BotReply(MARKETS_MENU_MESSAGE, build_markets_keyboard())

        if raw == "menu:help":
            return "menu:help", BotReply(
                HELP_MESSAGE, build_main_menu_keyboard(is_admin=is_admin)
            )

        if raw == "admin:health":
            if not is_admin:
                return "callback:unknown", BotReply(
                    FALLBACK_MESSAGE,
                    build_main_menu_keyboard(is_admin=False),
                    callback_toast="Opción no disponible",
                )
            return "admin:health", await self._build_admin_health_reply(
                toast="Salud actualizada"
            )

        if raw.startswith("rates:all:"):
            page = _parse_page_arg(raw.split(":", 2)[2])
            return "rates:all", await self._build_all_rates_reply(
                page=page, toast="Tasas actualizadas"
            )

        if raw.startswith("rates:usd:"):
            page = _parse_page_arg(raw.split(":", 2)[2])
            return "rates:usd", await self._build_dollar_rates_reply(
                page=page, toast="Tasas del dólar actualizadas"
            )

        if raw.startswith("mkt:"):
            alias = raw.split(":", 1)[1].strip().lower()
            market = MARKET_ALIASES.get(alias)
            if market is not None:
                canonical = _CANONICAL_MARKET_KEY[market]
                return f"mkt:{canonical}", await self._build_market_reply(
                    market, toast=f"{PLATFORM_BY_MARKET[market]} actualizado"
                )

        return "callback:unknown", BotReply(
            WELCOME_MESSAGE,
            build_main_menu_keyboard(is_admin=is_admin),
            callback_toast="Opción no disponible",
        )
