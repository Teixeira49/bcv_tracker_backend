"""Catálogos de referencia y seeding idempotente de tablas maestras."""

from dataclasses import dataclass, field
import re
from typing import Any, Dict, Optional, Set, Tuple
from weakref import WeakKeyDictionary

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from api.db.session import resolve_engine
from api.models.bd_currency import Country, CurrencyType, Platform
from api.utils.constants.constants import Constants
from api.utils.helpers.helper import Helper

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
    """Siembra idempotentemente ``currency_types``, ``countries`` y ``platforms``."""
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

    target_engine = resolve_engine(session)
    if target_engine is not None:
        _CATALOG_CACHE[target_engine] = cache
    return cache


def get_or_ensure_catalog(session: Session) -> CatalogCache:
    """Devuelve la caché de catálogos del engine activo o la siembra una sola vez."""
    target_engine = resolve_engine(session)
    if target_engine is not None:
        cached = _CATALOG_CACHE.get(target_engine)
        if cached is not None:
            return cached
    return ensure_reference_catalog(session)


def ensure_currency_type_id(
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


def ensure_platform_id(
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


def ensure_country_code(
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
            quote_id = ensure_currency_type_id(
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
