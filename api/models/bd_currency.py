"""Modelos ORM normalizados (SQLAlchemy 2.0 DeclarativeBase) para tasas cambiarias.

Implementa el modelo relacional de los issues #73 y #74:
- ``currency_types`` (``CurrencyType``): catálogo de monedas/activos con ``asset_type``.
- ``countries`` (``Country``): catálogo de países con PK natural ISO-3166 (``VE``, ...).
- ``platforms`` (``Platform``): catálogo de fuentes/plataformas con ``slug`` y ``logo_url``.
- ``currencies`` (``Currency``): cotizaciones vigentes referenciando por FK a
  ``countries``, ``currency_types`` y ``platforms``, separando ``variant``
  (``na`` | ``buy`` | ``sell`` | ``average``) de ``market_type``
  (``na`` | ``official`` | ``parallel``) e incorporando ``source_date``.
- ``currency_history`` (``CurrencyHistory``): serie temporal append-only sobre
  las mismas FKs y ejes de dominio, registrando cada captura con ``recorded_at``.
"""
from datetime import datetime
from typing import Any, Dict, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from api.utils.constants.constants import Constants as c
from api.utils.helpers.helper import Helper


def caracas_now_naive() -> datetime:
    """Devuelve la hora actual en ``America/Caracas`` como ``datetime`` naive."""
    now = Helper().getZoneTime()
    return now.replace(tzinfo=None) if now.tzinfo is not None else now


class Base(DeclarativeBase):
    """Base declarativa SQLAlchemy 2.0 compartida por todos los modelos ORM."""


class CurrencyType(Base):
    """Catálogo normalizado de monedas y activos digitales (``currency_types``)."""

    __tablename__ = "currency_types"
    __table_args__ = (
        CheckConstraint(
            "asset_type IN ('fiat', 'stablecoin', 'crypto')",
            name="ck_currency_types_asset_type",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String, unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    asset_type: Mapped[str] = mapped_column(String, nullable=False)
    icon_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    createDate: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    updateDate: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<CurrencyType(code={self.code!r}, asset_type={self.asset_type!r})>"


class Country(Base):
    """Catálogo de países con PK natural ISO-3166 alpha-2 (``countries``)."""

    __tablename__ = "countries"

    code: Mapped[str] = mapped_column(String(2), primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    quote_currency_id: Mapped[int] = mapped_column(
        ForeignKey("currency_types.id", name="fk_countries_quote_currency_id"),
        nullable=False,
    )
    timezone: Mapped[str] = mapped_column(String, nullable=False)
    flag_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    createDate: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    updateDate: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), onupdate=func.now(), nullable=False
    )

    quote_currency: Mapped[CurrencyType] = relationship("CurrencyType")

    def __repr__(self) -> str:
        return f"<Country(code={self.code!r}, name={self.name!r})>"


class Platform(Base):
    """Catálogo normalizado de fuentes/plataformas cambiarias (``platforms``)."""

    __tablename__ = "platforms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    logo_url: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=true(), default=True
    )
    createDate: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    updateDate: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<Platform(slug={self.slug!r}, name={self.name!r})>"


class Currency(Base):
    """Cotización vigente indexada por ``(country_code, currency_id, platform_id, variant, market_type)``."""

    __tablename__ = "currencies"
    __table_args__ = (
        CheckConstraint(
            "variant IN ('na', 'buy', 'sell', 'average')",
            name="ck_currencies_variant",
        ),
        CheckConstraint(
            "market_type IN ('na', 'official', 'parallel')",
            name="ck_currencies_market_type",
        ),
        UniqueConstraint(
            "country_code",
            "currency_id",
            "platform_id",
            "variant",
            "market_type",
            name="uq_currencies_domain_key",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    country_code: Mapped[str] = mapped_column(
        String(2),
        ForeignKey("countries.code", name="fk_currencies_country_code"),
        nullable=False,
        server_default=c.DEFAULT_COUNTRY_CODE,
        default=c.DEFAULT_COUNTRY_CODE,
        index=True,
    )
    currency_id: Mapped[int] = mapped_column(
        ForeignKey("currency_types.id", name="fk_currencies_currency_id"),
        nullable=False,
        index=True,
    )
    platform_id: Mapped[int] = mapped_column(
        ForeignKey("platforms.id", name="fk_currencies_platform_id"),
        nullable=False,
        index=True,
    )
    variant: Mapped[str] = mapped_column(
        String, nullable=False, server_default=c.VARIANT_NA, default=c.VARIANT_NA
    )
    market_type: Mapped[str] = mapped_column(
        String, nullable=False, server_default=c.MARKET_TYPE_NA, default=c.MARKET_TYPE_NA
    )
    value: Mapped[float] = mapped_column(Float, nullable=False)
    change: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    createDate: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)
    updateDate: Mapped[datetime] = mapped_column(
        DateTime, default=func.now(), onupdate=func.now(), nullable=False
    )

    country: Mapped[Country] = relationship("Country")
    currency_type: Mapped[CurrencyType] = relationship("CurrencyType")
    platform_entity: Mapped[Platform] = relationship("Platform")

    def __init__(self, **kwargs: Any) -> None:
        transient_code: Optional[str] = kwargs.pop("code", None)
        transient_name: Optional[str] = kwargs.pop("name", None)
        transient_platform: Optional[str] = kwargs.pop("platform", None)
        transient_asset_type: Optional[str] = kwargs.pop("asset_type", None)
        transient_platform_img: Optional[str] = kwargs.pop("platform_img", None)
        transient_currency_icon: Optional[str] = kwargs.pop("currency_icon", None)

        kwargs.setdefault("country_code", c.DEFAULT_COUNTRY_CODE)
        kwargs.setdefault("variant", c.VARIANT_NA)
        kwargs.setdefault("market_type", c.MARKET_TYPE_NA)
        kwargs.setdefault("change", 0.0)

        super().__init__(**kwargs)
        self._transient_code: Optional[str] = transient_code
        self._transient_name: Optional[str] = transient_name
        self._transient_platform: Optional[str] = transient_platform
        self._transient_asset_type: Optional[str] = transient_asset_type
        self._transient_platform_img: Optional[str] = transient_platform_img
        self._transient_currency_icon: Optional[str] = transient_currency_icon

    @property
    def code(self) -> str:
        rel = self.__dict__.get("currency_type")
        if rel is not None:
            return str(rel.code)
        transient = self.__dict__.get("_transient_code")
        if transient is not None:
            return str(transient)
        if self.__dict__.get("currency_id") is not None and self.currency_type is not None:
            return str(self.currency_type.code)
        return ""

    @code.setter
    def code(self, value: str) -> None:
        self._transient_code = value

    @property
    def name(self) -> str:
        rel = self.__dict__.get("currency_type")
        if rel is not None:
            return str(rel.name)
        transient = self.__dict__.get("_transient_name")
        if transient is not None:
            return str(transient)
        if self.__dict__.get("currency_id") is not None and self.currency_type is not None:
            return str(self.currency_type.name)
        return ""

    @name.setter
    def name(self, value: str) -> None:
        self._transient_name = value

    @property
    def platform(self) -> str:
        rel = self.__dict__.get("platform_entity")
        if rel is not None:
            return str(rel.name)
        transient = self.__dict__.get("_transient_platform")
        if transient is not None:
            return str(transient)
        if self.__dict__.get("platform_id") is not None and self.platform_entity is not None:
            return str(self.platform_entity.name)
        return ""

    @platform.setter
    def platform(self, value: str) -> None:
        self._transient_platform = value

    @property
    def asset_type(self) -> Optional[str]:
        rel = self.__dict__.get("currency_type")
        if rel is not None:
            return str(rel.asset_type)
        transient = self.__dict__.get("_transient_asset_type")
        if transient is not None:
            return str(transient)
        if self.__dict__.get("currency_id") is not None and self.currency_type is not None:
            return str(self.currency_type.asset_type)
        return None

    @asset_type.setter
    def asset_type(self, value: Optional[str]) -> None:
        self._transient_asset_type = value

    @property
    def platform_logo_url(self) -> Optional[str]:
        rel = self.__dict__.get("platform_entity")
        if rel is not None:
            return cast_str_or_none(rel.logo_url)
        transient = self.__dict__.get("_transient_platform_img")
        if transient is not None:
            return str(transient)
        if self.__dict__.get("platform_id") is not None and self.platform_entity is not None:
            return cast_str_or_none(self.platform_entity.logo_url)
        return None

    @property
    def currency_icon_url(self) -> Optional[str]:
        transient = self.__dict__.get("_transient_currency_icon")
        if transient is not None:
            return str(transient)
        rel = self.__dict__.get("currency_type")
        if rel is not None:
            icon = cast_str_or_none(rel.icon_url)
            if icon:
                return icon
        if self.__dict__.get("currency_id") is not None and self.currency_type is not None:
            icon = cast_str_or_none(self.currency_type.icon_url)
            if icon:
                return icon
        return c.CURRENCY_ICON_URLS.get(self.code.upper())

    @property
    def country_flag_url(self) -> Optional[str]:
        rel = self.__dict__.get("country")
        if rel is not None:
            flag = cast_str_or_none(rel.flag_url)
            if flag:
                return flag
        if self.__dict__.get("country_code") is not None and self.country is not None:
            flag = cast_str_or_none(self.country.flag_url)
            if flag:
                return flag
        code = (self.country_code or c.DEFAULT_COUNTRY_CODE).upper()
        return c.COUNTRY_FLAG_URLS.get(code)

    def __repr__(self) -> str:
        return (
            f"<Currency(country={self.country_code}, code={self.code}, "
            f"platform={self.platform}, variant={self.variant}, "
            f"market_type={self.market_type}, value={self.value})>"
        )

    def to_dict(self) -> Dict[str, Any]:
        raw_market_type = self.market_type
        serialized_market_type: Optional[str] = (
            None
            if raw_market_type in (None, "", c.MARKET_TYPE_NA)
            else str(raw_market_type)
        )
        return {
            "id": self.id,
            "country_code": self.country_code or c.DEFAULT_COUNTRY_CODE,
            "code": self.code,
            "name": self.name,
            "platform": self.platform,
            "variant": self.variant or c.VARIANT_NA,
            "market_type": serialized_market_type,
            "asset_type": self.asset_type,
            "source_date": self.source_date,
            "value": self.value,
            "change": self.change,
            "createDate": self.createDate.isoformat() if self.createDate else None,
            "updateDate": self.updateDate.isoformat() if self.updateDate else None,
            "currency_icon": self.currency_icon_url,
            "country_flag": self.country_flag_url,
        }


class CurrencyHistory(Base):
    """Serie temporal append-only de cotizaciones históricas (``currency_history``)."""

    __tablename__ = "currency_history"
    __table_args__ = (
        CheckConstraint(
            "variant IN ('na', 'buy', 'sell', 'average')",
            name="ck_currency_history_variant",
        ),
        CheckConstraint(
            "market_type IN ('na', 'official', 'parallel')",
            name="ck_currency_history_market_type",
        ),
        Index(
            "ix_currency_history_lookup",
            "country_code",
            "currency_id",
            "platform_id",
            "variant",
            "market_type",
            "recorded_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    country_code: Mapped[str] = mapped_column(
        String(2),
        ForeignKey("countries.code", name="fk_currency_history_country_code"),
        nullable=False,
        server_default=c.DEFAULT_COUNTRY_CODE,
        default=c.DEFAULT_COUNTRY_CODE,
    )
    currency_id: Mapped[int] = mapped_column(
        ForeignKey("currency_types.id", name="fk_currency_history_currency_id"),
        nullable=False,
    )
    platform_id: Mapped[int] = mapped_column(
        ForeignKey("platforms.id", name="fk_currency_history_platform_id"),
        nullable=False,
    )
    variant: Mapped[str] = mapped_column(
        String, nullable=False, server_default=c.VARIANT_NA, default=c.VARIANT_NA
    )
    market_type: Mapped[str] = mapped_column(
        String, nullable=False, server_default=c.MARKET_TYPE_NA, default=c.MARKET_TYPE_NA
    )
    value: Mapped[float] = mapped_column(Float, nullable=False)
    change: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    source_date: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, index=True, default=caracas_now_naive
    )

    country: Mapped[Country] = relationship("Country")
    currency_type: Mapped[CurrencyType] = relationship("CurrencyType")
    platform_entity: Mapped[Platform] = relationship("Platform")

    @property
    def code(self) -> str:
        rel = self.__dict__.get("currency_type")
        if rel is not None:
            return str(rel.code)
        if self.__dict__.get("currency_id") is not None and self.currency_type is not None:
            return str(self.currency_type.code)
        return ""

    @property
    def name(self) -> str:
        rel = self.__dict__.get("currency_type")
        if rel is not None:
            return str(rel.name)
        if self.__dict__.get("currency_id") is not None and self.currency_type is not None:
            return str(self.currency_type.name)
        return ""

    @property
    def platform(self) -> str:
        rel = self.__dict__.get("platform_entity")
        if rel is not None:
            return str(rel.name)
        if self.__dict__.get("platform_id") is not None and self.platform_entity is not None:
            return str(self.platform_entity.name)
        return ""

    @property
    def asset_type(self) -> Optional[str]:
        rel = self.__dict__.get("currency_type")
        if rel is not None:
            return str(rel.asset_type)
        if self.__dict__.get("currency_id") is not None and self.currency_type is not None:
            return str(self.currency_type.asset_type)
        return None

    @property
    def platform_logo_url(self) -> Optional[str]:
        rel = self.__dict__.get("platform_entity")
        if rel is not None:
            return cast_str_or_none(rel.logo_url)
        if self.__dict__.get("platform_id") is not None and self.platform_entity is not None:
            return cast_str_or_none(self.platform_entity.logo_url)
        return None

    @property
    def currency_icon_url(self) -> Optional[str]:
        rel = self.__dict__.get("currency_type")
        if rel is not None:
            icon = cast_str_or_none(rel.icon_url)
            if icon:
                return icon
        if self.__dict__.get("currency_id") is not None and self.currency_type is not None:
            icon = cast_str_or_none(self.currency_type.icon_url)
            if icon:
                return icon
        return c.CURRENCY_ICON_URLS.get(self.code.upper())

    @property
    def country_flag_url(self) -> Optional[str]:
        rel = self.__dict__.get("country")
        if rel is not None:
            flag = cast_str_or_none(rel.flag_url)
            if flag:
                return flag
        if self.__dict__.get("country_code") is not None and self.country is not None:
            flag = cast_str_or_none(self.country.flag_url)
            if flag:
                return flag
        code = (self.country_code or c.DEFAULT_COUNTRY_CODE).upper()
        return c.COUNTRY_FLAG_URLS.get(code)

    def __repr__(self) -> str:
        return (
            f"<CurrencyHistory(id={self.id}, country={self.country_code}, "
            f"code={self.code}, platform={self.platform}, variant={self.variant}, "
            f"market_type={self.market_type}, value={self.value}, "
            f"recorded_at={self.recorded_at})>"
        )

    def to_dict(self) -> Dict[str, Any]:
        raw_market_type = self.market_type
        serialized_market_type: Optional[str] = (
            None
            if raw_market_type in (None, "", c.MARKET_TYPE_NA)
            else str(raw_market_type)
        )
        return {
            "id": self.id,
            "country_code": self.country_code or c.DEFAULT_COUNTRY_CODE,
            "code": self.code,
            "name": self.name,
            "platform": self.platform,
            "variant": self.variant or c.VARIANT_NA,
            "market_type": serialized_market_type,
            "asset_type": self.asset_type,
            "source_date": self.source_date,
            "value": self.value,
            "change": self.change,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "platform_img": self.platform_logo_url or "",
            "currency_icon": self.currency_icon_url,
            "country_flag": self.country_flag_url,
        }


def cast_str_or_none(value: Optional[str]) -> Optional[str]:
    return str(value) if value is not None else None
