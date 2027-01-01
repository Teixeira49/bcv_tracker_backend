"""Capa de acceso y persistencia en base de datos (SQLAlchemy 2.0)."""
from dataclasses import dataclass, field
from datetime import datetime
import re
from typing import Any, Dict, List, Optional, Set, Tuple, cast
from weakref import WeakKeyDictionary

from sqlalchemy import create_engine, func, or_, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, contains_eager, sessionmaker
from sqlalchemy.pool import NullPool

from api.core.config.config import get_settings
from api.models.bd_currency import (
    Base,
    Country,
    Currency,
    CurrencyHistory,
    CurrencyType,
    Platform,
)
from api.models.bd_provider_health import ProviderHealth  # noqa: F401 - registra la tabla en Base.metadata
from api.models.bd_setting import AppSetting  # noqa: F401 - registra la tabla en Base.metadata
from api.utils.constants.constants import Constants
from api.utils.helpers.helper import Helper

# Lee la URL de la base de datos desde la configuración tipada.
# Vercel la inyectará automáticamente.
DATABASE_URL = get_settings().DATABASE_URL

if not DATABASE_URL:
    raise ValueError("No DATABASE_URL environment variable set")


SEED_CURRENCY_TYPES: Tuple[Tuple[str, str, str], ...] = (
    ("VES", "Bolívar", Constants.ASSET_TYPE_FIAT),
    ("USD", "Dólar", Constants.ASSET_TYPE_FIAT),
    ("EUR", "Euro", Constants.ASSET_TYPE_FIAT),
    ("CNY", "Yuan", Constants.ASSET_TYPE_FIAT),
    ("TRY", "Lira", Constants.ASSET_TYPE_FIAT),
    ("RUB", "Rublo", Constants.ASSET_TYPE_FIAT),
    ("BTC", "Bitcoin", Constants.ASSET_TYPE_CRYPTO),
    ("USDT", "Tether", Constants.ASSET_TYPE_STABLECOIN),
    ("USDC", "USD Coin", Constants.ASSET_TYPE_STABLECOIN),
)

SEED_COUNTRIES: Tuple[Tuple[str, str, str, str], ...] = (
    (
        Constants.DEFAULT_COUNTRY_CODE,
        Constants.DEFAULT_COUNTRY_NAME,
        Constants.QUOTE_CURRENCY_CODE_VE,
        Constants.DEFAULT_COUNTRY_TIMEZONE,
    ),
)

SEED_PLATFORMS: Tuple[Tuple[str, str, str, str], ...] = (
    (Constants.BCV_SLUG, Constants.BCV_NAME, Constants.BCV_PUBLIC_URL, Constants.BCV_LOGO_URL),
    (Constants.YADIO_SLUG, Constants.YADIO_NAME, Constants.YADIO_PUBLIC_URL, Constants.YADIO_LOGO_URL),
    (Constants.BINANCE_SLUG, Constants.BINANCE_NAME, Constants.BINANCE_PUBLIC_URL, Constants.BINANCE_LOGO_URL),
    (Constants.BYBIT_SLUG, Constants.BYBIT_NAME, Constants.BYBIT_PUBLIC_URL, Constants.BYBIT_LOGO_URL),
    (Constants.OKX_SLUG, Constants.OKX_NAME, Constants.OKX_PUBLIC_URL, Constants.OKX_LOGO_URL),
    (Constants.BITGET_SLUG, Constants.BITGET_NAME, Constants.BITGET_PUBLIC_URL, Constants.BITGET_LOGO_URL),
    (Constants.AIRTM_SLUG, Constants.AIRTM_NAME, Constants.AIRTM_PUBLIC_URL, Constants.AIRTM_LOGO_URL),
    (Constants.DOLARAPI_SLUG, Constants.DOLARAPI_NAME, Constants.DOLARAPI_PUBLIC_URL, Constants.DOLARAPI_LOGO_URL),
    (
        Constants.EXCHANGE_MONITOR_SLUG,
        Constants.EXCHANGE_MONITOR_NAME,
        Constants.EXCHANGE_MONITOR_PUBLIC_URL,
        Constants.EXCHANGE_MONITOR_LOGO_URL,
    ),
)


@dataclass
class CatalogCache:
    """Índices en memoria de catálogos de referencia por engine."""

    currency_ids: Dict[str, int] = field(default_factory=dict)
    platform_ids: Dict[str, int] = field(default_factory=dict)
    country_codes: Set[str] = field(default_factory=set)


_CATALOG_CACHE: "WeakKeyDictionary[Engine, CatalogCache]" = WeakKeyDictionary()


def clear_catalog_cache(target_engine: Optional[Engine] = None) -> None:
    """Limpia la caché de catálogos (completa o de un engine específico)."""
    if target_engine is None:
        _CATALOG_CACHE.clear()
    else:
        _CATALOG_CACHE.pop(target_engine, None)


def build_engine(database_url: str) -> Engine:
    """Construye el engine de SQLAlchemy adaptado al entorno de ejecución.

    - **PostgreSQL (producción / Vercel serverless):** usa ``pool_pre_ping=True``
      y ``NullPool`` para evitar arrastrar conexiones muertas entre invocaciones
      congeladas o *cold starts*, delegando el pooling real al pooler externo
      (Neon ``-pooler`` / PgBouncer).
    - **SQLite (pruebas locales en memoria):** conserva el pool por defecto con
      ``pool_pre_ping=True`` para no destruir la base en memoria entre sesiones.
    """
    if database_url.startswith("sqlite"):
        return create_engine(database_url, pool_pre_ping=True)
    return create_engine(
        database_url,
        pool_pre_ping=True,
        poolclass=NullPool,
    )


engine = build_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _resolve_engine(session: Session) -> Optional[Engine]:
    """Obtiene el ``Engine`` asociado a una sesión si existe."""
    try:
        bind = session.get_bind()
    except Exception:
        return None
    if isinstance(bind, Connection):
        return bind.engine
    if isinstance(bind, Engine):
        return bind
    return None


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "unknown"


def _infer_asset_type(code: str) -> str:
    if code in ("USDT", "USDC"):
        return Constants.ASSET_TYPE_STABLECOIN
    if code == "BTC":
        return Constants.ASSET_TYPE_CRYPTO
    return Constants.ASSET_TYPE_FIAT


def ensure_reference_catalog(session: Session) -> CatalogCache:
    """Siembra idempotentemente ``currency_types``, ``countries`` y ``platforms``.

    Devuelve los mapas de IDs y los cachea por ``Engine`` en proceso para evitar
    consultas repetidas en cada escritura (manteniendo O(1) queries en batch).
    """
    now = Helper().getZoneTime()
    cache = CatalogCache()

    existing_ct = {row.code: row.id for row in session.query(CurrencyType).all()}
    for code, name, asset_type in SEED_CURRENCY_TYPES:
        if code not in existing_ct:
            ct = CurrencyType(
                code=code,
                name=name,
                asset_type=asset_type,
                icon_url=Constants.CURRENCY_ICON_URLS.get(code),
                createDate=now,
                updateDate=now,
            )
            session.add(ct)
            session.flush()
            existing_ct[code] = ct.id
    cache.currency_ids.update(existing_ct)

    existing_countries = {row.code for row in session.query(Country.code).all()}
    for code, name, quote_code, tz in SEED_COUNTRIES:
        if code not in existing_countries:
            country = Country(
                code=code,
                name=name,
                quote_currency_id=cache.currency_ids[quote_code],
                timezone=tz,
                flag_url=Constants.COUNTRY_FLAG_URLS.get(code),
                createDate=now,
                updateDate=now,
            )
            session.add(country)
            session.flush()
            existing_countries.add(code)
    cache.country_codes.update(existing_countries)

    existing_platforms = {row.name: row.id for row in session.query(Platform).all()}
    for slug, name, url, logo_url in SEED_PLATFORMS:
        if name not in existing_platforms:
            platform = Platform(
                slug=slug,
                name=name,
                url=url,
                logo_url=logo_url,
                is_active=True,
                createDate=now,
                updateDate=now,
            )
            session.add(platform)
            session.flush()
            existing_platforms[name] = platform.id
    cache.platform_ids.update(existing_platforms)

    session.flush()

    target_engine = _resolve_engine(session)
    if target_engine is not None:
        _CATALOG_CACHE[target_engine] = cache
    return cache


def _get_or_ensure_catalog(session: Session) -> CatalogCache:
    """Devuelve la caché de catálogos del engine activo o la siembra una sola vez."""
    target_engine = _resolve_engine(session)
    if target_engine is not None:
        cached = _CATALOG_CACHE.get(target_engine)
        if cached is not None:
            return cached
    return ensure_reference_catalog(session)


def _ensure_currency_type_id(
    session: Session,
    catalog: CatalogCache,
    code: str,
    name: str,
    asset_type: Optional[str],
    now: Any,
) -> int:
    existing = catalog.currency_ids.get(code)
    if existing is not None:
        return existing
    row = session.query(CurrencyType).filter(CurrencyType.code == code).first()
    if row is None:
        clean_name = name.strip() or Constants.CANONICAL_CURRENCY_NAMES.get(code, code)
        row = CurrencyType(
            code=code,
            name=clean_name,
            asset_type=asset_type or _infer_asset_type(code),
            icon_url=Constants.CURRENCY_ICON_URLS.get(code),
            createDate=now,
            updateDate=now,
        )
        session.add(row)
        session.flush()
    catalog.currency_ids[code] = row.id
    return row.id


def _ensure_platform_id(
    session: Session,
    catalog: CatalogCache,
    platform_name: str,
    now: Any,
) -> int:
    existing = catalog.platform_ids.get(platform_name)
    if existing is not None:
        return existing
    row = session.query(Platform).filter(Platform.name == platform_name).first()
    if row is None:
        base_slug = _slugify(platform_name)
        slug = base_slug
        suffix = 1
        while session.query(Platform.id).filter(Platform.slug == slug).first() is not None:
            suffix += 1
            slug = f"{base_slug}-{suffix}"
        row = Platform(
            slug=slug,
            name=platform_name,
            url=None,
            logo_url=None,
            is_active=True,
            createDate=now,
            updateDate=now,
        )
        session.add(row)
        session.flush()
    catalog.platform_ids[platform_name] = row.id
    return row.id


def _ensure_country_code(
    session: Session,
    catalog: CatalogCache,
    country_code: str,
    now: Any,
) -> str:
    if country_code in catalog.country_codes:
        return country_code
    row = session.query(Country).filter(Country.code == country_code).first()
    if row is None:
        quote_id = catalog.currency_ids.get(Constants.QUOTE_CURRENCY_CODE_VE)
        if quote_id is None:
            quote_id = _ensure_currency_type_id(
                session,
                catalog,
                Constants.QUOTE_CURRENCY_CODE_VE,
                Constants.CANONICAL_CURRENCY_NAMES[Constants.QUOTE_CURRENCY_CODE_VE],
                Constants.ASSET_TYPE_FIAT,
                now,
            )
        row = Country(
            code=country_code,
            name=country_code,
            quote_currency_id=quote_id,
            timezone=Constants.DEFAULT_COUNTRY_TIMEZONE,
            flag_url=Constants.COUNTRY_FLAG_URLS.get(country_code),
            createDate=now,
            updateDate=now,
        )
        session.add(row)
        session.flush()
    catalog.country_codes.add(country_code)
    return country_code


def init_db() -> None:
    """Crea las tablas si no existen y siembra los catálogos de referencia.

    Se invoca UNA sola vez en el arranque de la app (evento ``lifespan`` de
    ``api/main.py``), no por request. El esquema versionado lo gobierna Alembic
    (``alembic upgrade head``); este ``create_all`` es una garantía idempotente
    de que las tablas existan en entornos efímeros (serverless / cold start).
    """
    Base.metadata.create_all(bind=engine)
    clear_catalog_cache(engine)
    session = SessionLocal()
    try:
        ensure_reference_catalog(session)
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_db_ready() -> bool:
    """Verifica la conectividad real con la base de datos ejecutando ``SELECT 1``."""
    session = SessionLocal()
    try:
        session.execute(text("SELECT 1"))
        return True
    finally:
        session.close()


def _variant_of(currency: Currency) -> str:
    """Variante efectiva de una moneda entrante, con el centinela aplicado."""
    return str(currency.variant or Constants.VARIANT_NA)


def _market_type_of(currency: Currency) -> str:
    """Tipo de mercado efectivo de una moneda entrante, con el centinela aplicado."""
    return str(currency.market_type or Constants.MARKET_TYPE_NA)


def save_currencies_to_db(currencies: List[Currency]) -> None:
    """Persiste (upsert) una lista de monedas y calcula su variación (ROC).

    Clave de negocio de 5 ejes:
    ``(country_code, currency_id, platform_id, variant, market_type)``.

    :param currencies: monedas a guardar o actualizar.
    """
    if not currencies:
        return

    session = SessionLocal()
    try:
        helper = Helper()
        now = helper.getZoneTime()
        catalog = _get_or_ensure_catalog(session)

        resolved: List[Tuple[Currency, Tuple[str, int, int, str, str]]] = []
        for cur in currencies:
            country_code = _ensure_country_code(
                session,
                catalog,
                (cur.country_code or Constants.DEFAULT_COUNTRY_CODE).strip().upper(),
                now,
            )
            currency_id = cur.currency_id
            if currency_id is None:
                code = (cur.code or "").strip().upper()
                currency_id = _ensure_currency_type_id(
                    session, catalog, code, cur.name, cur.asset_type, now
                )
            platform_id = cur.platform_id
            if platform_id is None:
                platform_name = (cur.platform or Constants.BCV_NAME).strip()
                platform_id = _ensure_platform_id(session, catalog, platform_name, now)

            key = (
                country_code,
                int(currency_id),
                int(platform_id),
                _variant_of(cur),
                _market_type_of(cur),
            )
            resolved.append((cur, key))

        country_codes = {k[0] for _, k in resolved}
        currency_ids = {k[1] for _, k in resolved}
        platform_ids = {k[2] for _, k in resolved}

        existing_by_key: Dict[Tuple[str, int, int, str, str], Currency] = {}
        if country_codes and currency_ids and platform_ids:
            existing_rows = (
                session.query(Currency)
                .filter(
                    Currency.country_code.in_(country_codes),
                    Currency.currency_id.in_(currency_ids),
                    Currency.platform_id.in_(platform_ids),
                )
                .order_by(Currency.id.asc())
                .all()
            )
            for row in existing_rows:
                row_key = (
                    row.country_code,
                    row.currency_id,
                    row.platform_id,
                    row.variant,
                    row.market_type,
                )
                if row_key not in existing_by_key:
                    existing_by_key[row_key] = row

        recorded_at = now.replace(tzinfo=None) if now.tzinfo is not None else now

        for cur, key in resolved:
            country_code, currency_id, platform_id, variant, market_type = key
            existing_row = existing_by_key.get(key)
            if existing_row is not None:
                cur.change = helper.rate_of_change(existing_row.value, cur.value)
                existing_row.value = float(cur.value)
                existing_row.change = float(cur.change)
                if cur.source_date is not None:
                    existing_row.source_date = cur.source_date
                existing_row.updateDate = now
                effective_source_date = (
                    cur.source_date if cur.source_date is not None else existing_row.source_date
                )
            else:
                cur.change = 0.0
                new_currency = Currency(
                    country_code=country_code,
                    currency_id=currency_id,
                    platform_id=platform_id,
                    variant=variant,
                    market_type=market_type,
                    value=float(cur.value),
                    change=float(cur.change),
                    source_date=cur.source_date,
                    createDate=now,
                    updateDate=now,
                )
                session.add(new_currency)
                existing_by_key[key] = new_currency
                effective_source_date = cur.source_date

            session.add(
                CurrencyHistory(
                    country_code=country_code,
                    currency_id=currency_id,
                    platform_id=platform_id,
                    variant=variant,
                    market_type=market_type,
                    value=float(cur.value),
                    change=float(cur.change),
                    source_date=effective_source_date,
                    recorded_at=recorded_at,
                )
            )

        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def normalize_to_caracas_naive(dt: datetime) -> datetime:
    """Normaliza un ``datetime`` (aware o naive) a hora ``America/Caracas`` sin tzinfo.

    Coincide con el formato almacenado en ``currency_history.recorded_at``,
    evitando comparaciones inconsistentes o ``TypeError`` entre naive y aware.
    """
    if dt.tzinfo is not None:
        return dt.astimezone(Helper.CARACAS_TZ).replace(tzinfo=None)
    return dt


def get_currency_history(
    *,
    code: Optional[str] = None,
    platform: Optional[str] = None,
    variant: Optional[str] = None,
    market_type: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    country_code: Optional[str] = Constants.DEFAULT_COUNTRY_CODE,
    page: int = 1,
    size: int = 10,
) -> Tuple[List[Dict[str, Any]], int]:
    """Consulta la serie temporal ``currency_history`` filtrada y paginada.

    Usa ``INNER JOIN`` + ``contains_eager`` sobre ``country``, ``currency_type``
    y ``platform_entity`` para evitar consultas N+1, ordenando de más reciente
    a más antiguo (``recorded_at DESC, id DESC``).
    """
    session = SessionLocal()
    try:
        base_query = (
            session.query(CurrencyHistory)
            .join(CurrencyHistory.country)
            .join(CurrencyHistory.currency_type)
            .join(CurrencyHistory.platform_entity)
        )

        if country_code:
            base_query = base_query.filter(
                CurrencyHistory.country_code == country_code.strip().upper()
            )
        if code:
            base_query = base_query.filter(
                CurrencyType.code == code.strip().upper()
            )
        if platform:
            plat_lower = platform.strip().lower()
            base_query = base_query.filter(
                or_(
                    func.lower(Platform.slug) == plat_lower,
                    func.lower(Platform.name) == plat_lower,
                )
            )
        if variant:
            base_query = base_query.filter(
                CurrencyHistory.variant == variant.strip().lower()
            )
        if market_type:
            base_query = base_query.filter(
                CurrencyHistory.market_type == market_type.strip().lower()
            )
        if start_date is not None:
            base_query = base_query.filter(
                CurrencyHistory.recorded_at >= normalize_to_caracas_naive(start_date)
            )
        if end_date is not None:
            base_query = base_query.filter(
                CurrencyHistory.recorded_at <= normalize_to_caracas_naive(end_date)
            )

        total_raw = base_query.with_entities(func.count(CurrencyHistory.id)).scalar()
        total = int(total_raw or 0)
        offset = (page - 1) * size
        if total == 0 or offset >= total:
            return [], total

        rows = cast(
            List[CurrencyHistory],
            base_query.options(
                contains_eager(CurrencyHistory.country),
                contains_eager(CurrencyHistory.currency_type),
                contains_eager(CurrencyHistory.platform_entity),
            )
            .order_by(CurrencyHistory.recorded_at.desc(), CurrencyHistory.id.desc())
            .offset(offset)
            .limit(size)
            .all(),
        )
        return [row.to_dict() for row in rows], total
    finally:
        session.close()
