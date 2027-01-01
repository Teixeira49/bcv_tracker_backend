"""Repositorio concreto de persistencia y lectura para ``Currency`` y ``CurrencyHistory``."""

from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple, cast

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, contains_eager, joinedload

from api.db import session as db_session
from api.db.seed import (
    ensure_country_code,
    ensure_currency_type_id,
    ensure_platform_id,
    get_or_ensure_catalog,
)
from api.models.bd_currency import Currency, CurrencyHistory, CurrencyType, Platform
from api.utils.constants.constants import Constants
from api.utils.helpers.helper import Helper

_USD_CODE = "USD"


def _variant_of(currency: Currency) -> str:
    return str(currency.variant or Constants.VARIANT_NA)


def _market_type_of(currency: Currency) -> str:
    return str(currency.market_type or Constants.MARKET_TYPE_NA)


def normalize_to_caracas_naive(dt: datetime) -> datetime:
    """Normaliza un ``datetime`` (aware o naive) a hora ``America/Caracas`` sin tzinfo."""
    if dt.tzinfo is not None:
        return dt.astimezone(Helper.CARACAS_TZ).replace(tzinfo=None)
    return dt


class CurrencyRepository:
    """Operaciones ORM sobre ``Currency`` y ``CurrencyHistory`` (sin interfaz 1:1)."""

    def __init__(self, session_factory: Optional[Callable[[], Session]] = None) -> None:
        self._session_factory = session_factory

    def _open_session(self) -> Session:
        factory = self._session_factory or db_session.SessionLocal
        return factory()

    def query_latest_rows(
        self,
        session: Session,
        platforms: Optional[List[str]] = None,
        dollar_only: bool = False,
        country_code: Optional[str] = None,
    ) -> List[Currency]:
        """Consulta filas vigentes en UNA sola query ``INNER JOIN`` (sin N+1)."""
        query = session.query(Currency).options(
            joinedload(Currency.country, innerjoin=True),
        )
        if country_code:
            query = query.filter(Currency.country_code == country_code)
        if platforms:
            query = (
                query.join(Currency.platform_entity)
                .filter(Platform.name.in_(platforms))
                .options(contains_eager(Currency.platform_entity))
            )
        else:
            query = query.options(joinedload(Currency.platform_entity, innerjoin=True))

        if dollar_only:
            query = (
                query.join(Currency.currency_type)
                .filter(CurrencyType.code == _USD_CODE)
                .options(contains_eager(Currency.currency_type))
            )
        else:
            query = query.options(joinedload(Currency.currency_type, innerjoin=True))

        return cast(List[Currency], query.order_by(Currency.id.desc()).all())

    def fetch_saved_currencies(
        self,
        platforms: Optional[List[str]] = None,
        *,
        dollar_only: bool = False,
        country_code: Optional[str] = None,
        session: Optional[Session] = None,
    ) -> List[Currency]:
        """Lee y expulsa (expunge) las últimas tasas guardadas para serialización segura."""
        owns = session is None
        db = session if session is not None else self._open_session()
        try:
            rows = self.query_latest_rows(
                db,
                platforms=platforms,
                dollar_only=dollar_only,
                country_code=country_code,
            )
            for row in rows:
                # Resuelve relaciones ansiosas antes de cerrar la sesión.
                _ = row.country
                _ = row.currency_type
                _ = row.platform_entity
            return rows
        finally:
            if owns:
                db.close()

    def get_latest_values_by_keys(
        self,
        currencies: List[Currency],
        session: Optional[Session] = None,
    ) -> Dict[Tuple[str, str, str, str, str], float]:
        """Obtiene el último valor almacenado por 5-tupla en una sola query."""
        if not currencies:
            return {}

        owns = session is None
        db = session if session is not None else self._open_session()
        try:
            country_codes = {
                (cur.country_code or Constants.DEFAULT_COUNTRY_CODE).strip().upper()
                for cur in currencies
            }
            codes = {(cur.code or "").strip().upper() for cur in currencies}
            platforms = {cur.platform for cur in currencies}
            rows = (
                db.query(
                    Currency.country_code,
                    CurrencyType.code,
                    Platform.name,
                    Currency.variant,
                    Currency.market_type,
                    Currency.value,
                )
                .join(Currency.currency_type)
                .join(Currency.platform_entity)
                .filter(
                    Currency.country_code.in_(country_codes),
                    CurrencyType.code.in_(codes),
                    Platform.name.in_(platforms),
                )
                .order_by(Currency.id.asc())
                .all()
            )
            return {
                (country_code, code, platform, variant, market_type): float(value)
                for country_code, code, platform, variant, market_type, value in rows
            }
        finally:
            if owns:
                db.close()

    def save_currencies(self, currencies: List[Currency]) -> None:
        """Persiste (upsert) monedas, calcula ROC y agrega snapshot a ``currency_history``."""
        if not currencies:
            return

        db = self._open_session()
        try:
            helper = Helper()
            now = helper.getZoneTime()
            catalog = get_or_ensure_catalog(db)

            resolved: List[Tuple[Currency, Tuple[str, int, int, str, str]]] = []
            for cur in currencies:
                country_code = ensure_country_code(
                    db,
                    catalog,
                    (cur.country_code or Constants.DEFAULT_COUNTRY_CODE).strip().upper(),
                    now,
                )
                currency_id = cur.currency_id
                if currency_id is None:
                    code = (cur.code or "").strip().upper()
                    currency_id = ensure_currency_type_id(
                        db, catalog, code, cur.name, cur.asset_type, now
                    )
                platform_id = cur.platform_id
                if platform_id is None:
                    platform_name = (cur.platform or Constants.BCV_NAME).strip()
                    platform_id = ensure_platform_id(db, catalog, platform_name, now)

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
                    db.query(Currency)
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
                        cur.source_date
                        if cur.source_date is not None
                        else existing_row.source_date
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
                    db.add(new_currency)
                    existing_by_key[key] = new_currency
                    effective_source_date = cur.source_date

                db.add(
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

            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def get_history(
        self,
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
        """Consulta ``currency_history`` filtrada y paginada en una query sin N+1."""
        db = self._open_session()
        try:
            base_query = (
                db.query(CurrencyHistory)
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
            db.close()


_default_currency_repository = CurrencyRepository()


def save_currencies_to_db(currencies: List[Currency]) -> None:
    """Función helper de módulo que delega al repositorio concreto por defecto."""
    _default_currency_repository.save_currencies(currencies)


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
    """Función helper de módulo que delega al repositorio concreto por defecto."""
    return _default_currency_repository.get_history(
        code=code,
        platform=platform,
        variant=variant,
        market_type=market_type,
        start_date=start_date,
        end_date=end_date,
        country_code=country_code,
        page=page,
        size=size,
    )
