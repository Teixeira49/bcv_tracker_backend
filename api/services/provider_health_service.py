"""Clasificación de errores, estado persistente y alertas consolidadas por proveedor (issue #170)."""

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx
from sqlalchemy.orm import Session

from api.core.alerts.models import AlertEvent
from api.core.errors.exceptions import (
    ExternalSourceError,
    SourceEmptyError,
    SourceParsingError,
    SourceTimeoutError,
    SourceUnavailableError,
)
from api.core.logging.logger import get_logger
from api.models.bd_provider_health import ProviderHealth
from api.schemas.market_request import MarketName, PLATFORM_BY_MARKET
from api.services import settings_service
from api.services.bd_service import SessionLocal

logger = get_logger("services.provider_health")

HARD_ERROR_CATEGORIES = frozenset(
    {"blocked", "rate_limited", "geoblocked", "parse_error"}
)
DEFAULT_TRANSIENT_FAILURE_THRESHOLD = 2
DEFAULT_COOLDOWN_SECONDS = 300
DEFAULT_STALE_AFTER_HOURS = 6
MAX_ERROR_MESSAGE_LENGTH = 500


@dataclass(frozen=True)
class ProviderOutcome:
    """Resultado de consultar un proveedor individual durante una actualización."""

    market_key: str
    ok: bool
    latency_ms: Optional[int] = None
    error: Optional[BaseException] = None
    error_message: Optional[str] = None


@dataclass(frozen=True)
class HealthRecordResult:
    """Resultado consolidado de persistir outcomes y evaluar cooldown en BD."""

    alert_items: List[Dict[str, Any]]
    recovered_items: List[Dict[str, Any]]
    states: List[Dict[str, Any]]


def _ensure_aware_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Normaliza ``datetime`` a UTC con ``tzinfo`` (compatible con SQLite y PostgreSQL)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _truncate_message(message: str) -> str:
    cleaned = (message or "").strip()
    if len(cleaned) <= MAX_ERROR_MESSAGE_LENGTH:
        return cleaned
    return cleaned[: MAX_ERROR_MESSAGE_LENGTH - 3] + "..."


def _iter_exception_chain(exc: BaseException, max_depth: int = 5) -> List[BaseException]:
    """Recorre ``exc``, ``__cause__`` y ``__context__`` sin caer en ciclos."""
    chain: List[BaseException] = []
    seen = set()
    current: Optional[BaseException] = exc
    while current is not None and id(current) not in seen and len(chain) < max_depth:
        seen.add(id(current))
        chain.append(current)
        next_exc = current.__cause__ if current.__cause__ is not None else current.__context__
        current = next_exc
    return chain


def classify_provider_error(exc: BaseException) -> Tuple[str, Optional[int], str]:
    """Clasifica una excepción de proveedor en ``(category, http_status, summary)``.

    Categorías:
    - ``blocked``: HTTP 403
    - ``rate_limited``: HTTP 429
    - ``geoblocked``: HTTP 451
    - ``provider_down``: HTTP 5xx, errores de conexión/red o ``SourceUnavailableError``
    - ``timeout``: ``SourceTimeoutError`` o ``httpx.TimeoutException``
    - ``parse_error``: ``SourceParsingError``
    - ``empty_data``: ``SourceEmptyError``
    - ``unknown``: cualquier otra excepción
    """
    summary = _truncate_message(
        exc.message if isinstance(exc, ExternalSourceError) else (str(exc) or type(exc).__name__)
    )
    chain = _iter_exception_chain(exc)

    for item in chain:
        if isinstance(item, (SourceTimeoutError, httpx.TimeoutException)):
            return "timeout", None, summary
        if isinstance(item, httpx.HTTPStatusError):
            status_code = item.response.status_code if item.response is not None else None
            if status_code == 403:
                return "blocked", 403, summary
            if status_code == 429:
                return "rate_limited", 429, summary
            if status_code == 451:
                return "geoblocked", 451, summary
            if status_code is not None and 500 <= status_code <= 599:
                return "provider_down", status_code, summary
            return "unknown", status_code, summary

    for item in chain:
        if isinstance(item, SourceParsingError):
            return "parse_error", None, summary
        if isinstance(item, SourceEmptyError):
            return "empty_data", None, summary
        if isinstance(item, httpx.RequestError):
            return "provider_down", None, summary

    if isinstance(exc, SourceUnavailableError):
        return "provider_down", None, summary

    return "unknown", None, summary


def _failure_threshold_for(category: str, transient_threshold: int) -> int:
    """Los errores duros alertan al 1er fallo; los transitorios respetan el umbral."""
    if category in HARD_ERROR_CATEGORIES:
        return 1
    return max(1, int(transient_threshold))


def _resolve_cooldown_seconds(session: Optional[Session] = None) -> int:
    """Obtiene ``cooldown_seconds`` desde ``app_settings`` (default 300s)."""
    for topic in ("alerts.telegram", "alerts.email"):
        try:
            setting = settings_service.get_setting(topic, session=session)
        except Exception:
            continue
        if not setting or not setting.get("enabled"):
            continue
        config = setting.get("config") or {}
        raw_cooldown = config.get("cooldown_seconds")
        if raw_cooldown is None:
            continue
        try:
            return max(0, int(raw_cooldown))
        except (TypeError, ValueError):
            continue
    return DEFAULT_COOLDOWN_SECONDS


def _display_name(market_key: str) -> str:
    """Devuelve el nombre legible de plataforma para ``market_key``."""
    try:
        market = MarketName(market_key)
        return PLATFORM_BY_MARKET.get(market, market_key)
    except ValueError:
        return market_key


@contextmanager
def _session_scope(session: Optional[Session] = None, *, commit: bool = False):
    owns_session = session is None
    db = session if session is not None else SessionLocal()
    try:
        yield db
        if owns_session and commit:
            db.commit()
    except Exception:
        if owns_session and commit:
            db.rollback()
        raise
    finally:
        if owns_session:
            db.close()


def record_update_outcomes(
    outcomes: Sequence[ProviderOutcome],
    *,
    cooldown_seconds: Optional[int] = None,
    transient_threshold: int = DEFAULT_TRANSIENT_FAILURE_THRESHOLD,
    now: Optional[datetime] = None,
    session: Optional[Session] = None,
) -> HealthRecordResult:
    """Persiste en lote los resultados en ``provider_health`` y evalúa alertas/recuperaciones."""
    if not outcomes:
        return HealthRecordResult(alert_items=[], recovered_items=[], states=[])

    current_time = _ensure_aware_utc(now) or datetime.now(timezone.utc)
    alert_items: List[Dict[str, Any]] = []
    recovered_items: List[Dict[str, Any]] = []
    states: List[Dict[str, Any]] = []

    with _session_scope(session, commit=True) as db:
        effective_cooldown = (
            max(0, int(cooldown_seconds))
            if cooldown_seconds is not None
            else _resolve_cooldown_seconds(session=db)
        )
        market_keys = [outcome.market_key for outcome in outcomes]
        existing_rows = {
            row.market_key: row
            for row in db.query(ProviderHealth)
            .filter(ProviderHealth.market_key.in_(market_keys))
            .all()
        }

        for outcome in outcomes:
            row = existing_rows.get(outcome.market_key)
            if row is None:
                row = ProviderHealth(
                    market_key=outcome.market_key,
                    status="ok",
                    consecutive_failures=0,
                    updated_at=current_time,
                )
                db.add(row)
                existing_rows[outcome.market_key] = row

            if outcome.ok:
                was_alerted = row.last_alerted_at is not None
                previous_category = row.last_alerted_category or row.last_error_category
                previous_failures = int(row.consecutive_failures or 0)

                row.status = "ok"
                row.consecutive_failures = 0
                row.last_ok_at = current_time
                row.last_alerted_at = None
                row.last_alerted_category = None
                row.last_latency_ms = outcome.latency_ms
                row.updated_at = current_time

                if was_alerted:
                    recovered_items.append(
                        {
                            "market_key": outcome.market_key,
                            "provider": _display_name(outcome.market_key),
                            "previous_category": previous_category,
                            "previous_failures": previous_failures,
                            "latency_ms": outcome.latency_ms,
                        }
                    )
            else:
                if outcome.error is not None:
                    category, http_status, summary = classify_provider_error(outcome.error)
                else:
                    category = "unknown"
                    http_status = None
                    summary = _truncate_message(outcome.error_message or "Error desconocido")

                if outcome.error_message:
                    summary = _truncate_message(outcome.error_message)

                new_failures = int(row.consecutive_failures or 0) + 1
                threshold = _failure_threshold_for(category, transient_threshold)
                meets_threshold = new_failures >= threshold

                row.consecutive_failures = new_failures
                row.last_error_at = current_time
                row.last_error_category = category
                row.last_http_status = http_status
                row.last_error_message = summary
                row.last_latency_ms = outcome.latency_ms
                row.status = "down" if meets_threshold else "degraded"
                row.updated_at = current_time

                if meets_threshold:
                    last_alerted_at = _ensure_aware_utc(row.last_alerted_at)
                    category_changed = (
                        row.last_alerted_category is not None
                        and row.last_alerted_category != category
                    )
                    cooldown_elapsed = (
                        last_alerted_at is not None
                        and (current_time - last_alerted_at).total_seconds() >= effective_cooldown
                    )
                    should_alert = (
                        last_alerted_at is None or category_changed or cooldown_elapsed
                    )
                    if should_alert:
                        row.last_alerted_at = current_time
                        row.last_alerted_category = category
                        alert_items.append(
                            {
                                "market_key": outcome.market_key,
                                "provider": _display_name(outcome.market_key),
                                "category": category,
                                "http_status": http_status,
                                "consecutive_failures": new_failures,
                                "error": summary,
                                "reason": (
                                    "category_changed"
                                    if category_changed
                                    else ("cooldown_elapsed" if cooldown_elapsed else "new_incident")
                                ),
                            }
                        )

            states.append(row.to_dict())

    return HealthRecordResult(
        alert_items=alert_items,
        recovered_items=recovered_items,
        states=states,
    )


def get_providers_health_snapshot(
    *,
    stale_after_hours: int = DEFAULT_STALE_AFTER_HOURS,
    now: Optional[datetime] = None,
    session: Optional[Session] = None,
) -> Dict[str, Any]:
    """Devuelve el snapshot instantáneo de los 9 proveedores desde ``provider_health``."""
    current_time = _ensure_aware_utc(now) or datetime.now(timezone.utc)
    stale_seconds = max(1, int(stale_after_hours)) * 3600

    with _session_scope(session) as db:
        rows = {
            row.market_key: row
            for row in db.query(ProviderHealth).all()
        }

    providers: List[Dict[str, Any]] = []
    latest_updated_at: Optional[datetime] = None
    has_down = False
    has_degraded_or_unknown = False

    for market in MarketName:
        row = rows.get(market.value)
        if row is None:
            has_degraded_or_unknown = True
            providers.append(
                {
                    "market_key": market.value,
                    "provider": _display_name(market.value),
                    "status": "unknown",
                    "consecutive_failures": 0,
                    "last_ok_at": None,
                    "last_error_at": None,
                    "last_error_category": None,
                    "last_http_status": None,
                    "last_error_message": None,
                    "last_alerted_at": None,
                    "last_alerted_category": None,
                    "last_latency_ms": None,
                    "updated_at": None,
                }
            )
            continue

        item = row.to_dict()
        item["provider"] = _display_name(market.value)
        providers.append(item)

        if row.status == "down":
            has_down = True
        elif row.status != "ok":
            has_degraded_or_unknown = True

        row_updated = _ensure_aware_utc(row.updated_at)
        if row_updated is not None and (
            latest_updated_at is None or row_updated > latest_updated_at
        ):
            latest_updated_at = row_updated

    if has_down:
        overall_status = "down"
    elif has_degraded_or_unknown:
        overall_status = "degraded"
    else:
        overall_status = "ok"

    stale = (
        latest_updated_at is None
        or (current_time - latest_updated_at).total_seconds() > stale_seconds
    )

    return {
        "overall_status": overall_status,
        "stale": stale,
        "stale_after_hours": int(stale_after_hours),
        "checked_at": current_time.isoformat(),
        "last_updated_at": latest_updated_at.isoformat() if latest_updated_at else None,
        "providers": providers,
    }


def _format_failure_line(item: Dict[str, Any]) -> str:
    status_part = f" (HTTP {item['http_status']})" if item.get("http_status") else ""
    failures = item.get("consecutive_failures", 1)
    return (
        f"- {item['provider']} [{item['category']}{status_part}] "
        f"fallos={failures}: {item['error']}"
    )


def build_consolidated_failure_event(
    alert_items: Sequence[Dict[str, Any]],
    *,
    endpoint: str = "/api/v1/venezuela/update-currencies",
) -> AlertEvent:
    """Construye una única alerta consolidada para los proveedores elegibles de la corrida."""
    sorted_items = sorted(alert_items, key=lambda item: str(item["market_key"]))
    signature = ",".join(
        f"{item['market_key']}:{item['category']}" for item in sorted_items
    )
    lines = [_format_failure_line(item) for item in sorted_items]
    header = (
        f"Fallo en {len(sorted_items)} proveedor(es) durante la actualización:\n"
        + "\n".join(lines)
    )
    return AlertEvent(
        source="provider_health",
        error_type=f"partial_failure:{signature}",
        message=header,
        severity="error",
        endpoint=endpoint,
        details={
            "failed_count": len(sorted_items),
            "providers": [
                {
                    "market_key": item["market_key"],
                    "provider": item["provider"],
                    "category": item["category"],
                    "http_status": item.get("http_status"),
                    "consecutive_failures": item.get("consecutive_failures"),
                    "reason": item.get("reason"),
                }
                for item in sorted_items
            ],
        },
    )


def build_recovery_event(
    recovered_items: Sequence[Dict[str, Any]],
    *,
    endpoint: str = "/api/v1/venezuela/update-currencies",
) -> AlertEvent:
    """Construye una alerta breve de recuperación para proveedores que volvieron a OK."""
    sorted_items = sorted(recovered_items, key=lambda item: str(item["market_key"]))
    names = ", ".join(str(item["provider"]) for item in sorted_items)
    signature = ",".join(str(item["market_key"]) for item in sorted_items)
    lines = [
        f"- {item['provider']} (antes: {item.get('previous_category') or 'error'}, "
        f"fallos previos={item.get('previous_failures', 0)})"
        for item in sorted_items
    ]
    return AlertEvent(
        source="provider_health",
        error_type=f"recovered:{signature}",
        message=f"✅ Recuperado: {names}\n" + "\n".join(lines),
        severity="error",
        endpoint=endpoint,
        details={
            "recovered_count": len(sorted_items),
            "providers": [
                {
                    "market_key": item["market_key"],
                    "provider": item["provider"],
                    "previous_category": item.get("previous_category"),
                    "previous_failures": item.get("previous_failures"),
                }
                for item in sorted_items
            ],
        },
    )


def build_daily_health_alert_event(
    snapshot: Dict[str, Any],
    *,
    endpoint: str = "/health/providers",
) -> AlertEvent:
    """Construye una alerta consolidada para el chequeo diario ``notify_if_unhealthy``."""
    unhealthy = [
        item for item in snapshot.get("providers", []) if item.get("status") != "ok"
    ]
    stale = bool(snapshot.get("stale"))
    parts: List[str] = []
    if stale:
        parts.append(
            f"Datos desactualizados (stale=true, límite={snapshot.get('stale_after_hours')}h, "
            f"última actualización={snapshot.get('last_updated_at') or 'nunca'})."
        )
    if unhealthy:
        lines = [
            f"- {item.get('provider')}: {item.get('status')}"
            + (
                f" [{item.get('last_error_category')}]"
                if item.get("last_error_category")
                else ""
            )
            + (
                f" (HTTP {item.get('last_http_status')})"
                if item.get("last_http_status")
                else ""
            )
            + f" fallos={item.get('consecutive_failures', 0)}"
            for item in unhealthy
        ]
        parts.append("Proveedores con incidencias:\n" + "\n".join(lines))

    signature = "stale" if stale and not unhealthy else str(snapshot.get("overall_status"))
    return AlertEvent(
        source="provider_health",
        error_type=f"daily_check:{signature}",
        message="Chequeo diario de salud con alertas:\n" + "\n".join(parts),
        severity="error",
        endpoint=endpoint,
        details={
            "overall_status": snapshot.get("overall_status"),
            "stale": stale,
            "last_updated_at": snapshot.get("last_updated_at"),
            "unhealthy_count": len(unhealthy),
        },
    )
