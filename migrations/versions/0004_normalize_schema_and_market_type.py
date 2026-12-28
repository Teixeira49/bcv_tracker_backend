"""normaliza monedas, plataformas y países y agrega market_type + source_date

Migración única coordinada para los issues #73 y #74:

1. Crea los catálogos normalizados ``currency_types``, ``countries`` y ``platforms``.
2. Siembra las 9 monedas base (``VES``, ``USD``, ``EUR``, ``CNY``, ``TRY``, ``RUB``,
   ``BTC``, ``USDT``, ``USDC``), el país inicial ``VE`` y las 9 plataformas activas.
3. Migra ``currencies`` al modelo relacional:
   - Agrega ``country_code`` (FK -> ``countries.code``), ``currency_id`` (FK ->
     ``currency_types.id``), ``platform_id`` (FK -> ``platforms.id``),
     ``market_type`` (``'na' | 'official' | 'parallel'``) y ``source_date``.
   - Convierte filas existentes (DolarAPI ``oficial``/``paralelo`` -> ``variant='na'`` +
     ``market_type='official'/'parallel'``; Exchange Monitor ``em``/``average`` ->
     ``USD`` con ``variant='na'/'average'`` y ``market_type='parallel'``;
     copia ``platform_dates.date`` a ``currencies.source_date``).
   - Reemplaza ``UNIQUE (code, platform, variant)`` por
     ``UNIQUE (country_code, currency_id, platform_id, variant, market_type)`` y
     agrega ``CHECK`` constraints para ``variant`` y ``market_type``.
   - Elimina columnas redundantes ``code``, ``name``, ``platform`` de ``currencies``.
4. Elimina la tabla ``platform_dates``.

Revision ID: 0004_normalize_schema_and_market_type
Revises: 0003_add_app_settings_table
Create Date: 2026-12-28
"""
from datetime import datetime, timezone
import re
from typing import Dict, Sequence, Tuple, Union

from alembic import op
import sqlalchemy as sa

from api.utils.constants.constants import Constants as c


# revision identifiers, used by Alembic.
revision: str = "0004_normalize_schema_and_market_type"
down_revision: Union[str, Sequence[str], None] = "0003_add_app_settings_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD_UNIQUE_NAME = "uq_currencies_code_platform_variant"
NEW_UNIQUE_NAME = "uq_currencies_domain_key"

SEED_CURRENCY_TYPES: Tuple[Tuple[str, str, str], ...] = (
    ("VES", "Bolívar", c.ASSET_TYPE_FIAT),
    ("USD", "Dólar", c.ASSET_TYPE_FIAT),
    ("EUR", "Euro", c.ASSET_TYPE_FIAT),
    ("CNY", "Yuan", c.ASSET_TYPE_FIAT),
    ("TRY", "Lira", c.ASSET_TYPE_FIAT),
    ("RUB", "Rublo", c.ASSET_TYPE_FIAT),
    ("BTC", "Bitcoin", c.ASSET_TYPE_CRYPTO),
    ("USDT", "Tether", c.ASSET_TYPE_STABLECOIN),
    ("USDC", "USD Coin", c.ASSET_TYPE_STABLECOIN),
)

SEED_PLATFORMS: Tuple[Tuple[str, str, str, str], ...] = (
    (c.BCV_SLUG, c.BCV_NAME, c.BCV_PUBLIC_URL, c.BCV_LOGO_URL),
    (c.YADIO_SLUG, c.YADIO_NAME, c.YADIO_PUBLIC_URL, c.YADIO_LOGO_URL),
    (c.BINANCE_SLUG, c.BINANCE_NAME, c.BINANCE_PUBLIC_URL, c.BINANCE_LOGO_URL),
    (c.BYBIT_SLUG, c.BYBIT_NAME, c.BYBIT_PUBLIC_URL, c.BYBIT_LOGO_URL),
    (c.OKX_SLUG, c.OKX_NAME, c.OKX_PUBLIC_URL, c.OKX_LOGO_URL),
    (c.BITGET_SLUG, c.BITGET_NAME, c.BITGET_PUBLIC_URL, c.BITGET_LOGO_URL),
    (c.AIRTM_SLUG, c.AIRTM_NAME, c.AIRTM_PUBLIC_URL, c.AIRTM_LOGO_URL),
    (c.DOLARAPI_SLUG, c.DOLARAPI_NAME, c.DOLARAPI_PUBLIC_URL, c.DOLARAPI_LOGO_URL),
    (c.EXCHANGE_MONITOR_SLUG, c.EXCHANGE_MONITOR_NAME, c.EXCHANGE_MONITOR_PUBLIC_URL, c.EXCHANGE_MONITOR_LOGO_URL),
)

_PARALLEL_PLATFORMS = frozenset({
    c.YADIO_NAME,
    c.BINANCE_NAME,
    c.BYBIT_NAME,
    c.OKX_NAME,
    c.BITGET_NAME,
    c.AIRTM_NAME,
    c.EXCHANGE_MONITOR_NAME,
})

_VALID_VARIANTS = frozenset({c.VARIANT_NA, c.VARIANT_BUY, c.VARIANT_SELL, c.VARIANT_AVERAGE})


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "unknown"


def _seed_catalogs(conn: sa.Connection, now: datetime) -> Tuple[Dict[str, int], Dict[str, int]]:
    currency_types_table = sa.table(
        "currency_types",
        sa.column("id", sa.Integer),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("asset_type", sa.String),
        sa.column("icon_url", sa.String),
        sa.column("createDate", sa.DateTime),
        sa.column("updateDate", sa.DateTime),
    )
    countries_table = sa.table(
        "countries",
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("quote_currency_id", sa.Integer),
        sa.column("timezone", sa.String),
        sa.column("flag_url", sa.String),
        sa.column("createDate", sa.DateTime),
        sa.column("updateDate", sa.DateTime),
    )
    platforms_table = sa.table(
        "platforms",
        sa.column("id", sa.Integer),
        sa.column("slug", sa.String),
        sa.column("name", sa.String),
        sa.column("url", sa.String),
        sa.column("logo_url", sa.String),
        sa.column("is_active", sa.Boolean),
        sa.column("createDate", sa.DateTime),
        sa.column("updateDate", sa.DateTime),
    )

    conn.execute(
        currency_types_table.insert(),
        [
            {
                "code": code,
                "name": name,
                "asset_type": asset_type,
                "icon_url": None,
                "createDate": now,
                "updateDate": now,
            }
            for code, name, asset_type in SEED_CURRENCY_TYPES
        ],
    )

    ct_rows = conn.execute(sa.text("SELECT id, code FROM currency_types")).fetchall()
    ct_map: Dict[str, int] = {row.code: int(row.id) for row in ct_rows}

    conn.execute(
        countries_table.insert(),
        [
            {
                "code": c.DEFAULT_COUNTRY_CODE,
                "name": c.DEFAULT_COUNTRY_NAME,
                "quote_currency_id": ct_map[c.QUOTE_CURRENCY_CODE_VE],
                "timezone": c.DEFAULT_COUNTRY_TIMEZONE,
                "flag_url": None,
                "createDate": now,
                "updateDate": now,
            }
        ],
    )

    conn.execute(
        platforms_table.insert(),
        [
            {
                "slug": slug,
                "name": name,
                "url": url,
                "logo_url": logo_url,
                "is_active": True,
                "createDate": now,
                "updateDate": now,
            }
            for slug, name, url, logo_url in SEED_PLATFORMS
        ],
    )

    plat_rows = conn.execute(sa.text("SELECT id, name FROM platforms")).fetchall()
    plat_map: Dict[str, int] = {row.name: int(row.id) for row in plat_rows}
    return ct_map, plat_map


def _backfill_currencies(
    conn: sa.Connection,
    ct_map: Dict[str, int],
    plat_map: Dict[str, int],
    now: datetime,
) -> None:
    date_rows = conn.execute(sa.text("SELECT platform, date FROM platform_dates")).fetchall()
    platform_dates = {row.platform: row.date for row in date_rows}

    rows = conn.execute(
        sa.text("SELECT id, code, name, platform, variant, value, change FROM currencies ORDER BY id")
    ).fetchall()

    for row in rows:
        raw_platform = (row.platform or c.BCV_NAME).strip()
        if raw_platform not in plat_map:
            base_slug = _slugify(raw_platform)
            slug = base_slug
            suffix = 1
            while conn.execute(sa.text("SELECT 1 FROM platforms WHERE slug = :slug"), {"slug": slug}).first():
                suffix += 1
                slug = f"{base_slug}-{suffix}"
            conn.execute(
                sa.text(
                    'INSERT INTO platforms (slug, name, url, logo_url, is_active, "createDate", "updateDate") '
                    "VALUES (:slug, :name, NULL, NULL, :active, :now, :now)"
                ),
                {"slug": slug, "name": raw_platform, "active": True, "now": now},
            )
            new_plat_id = conn.execute(
                sa.text("SELECT id FROM platforms WHERE name = :name"),
                {"name": raw_platform},
            ).scalar_one()
            plat_map[raw_platform] = int(new_plat_id)
        platform_id = plat_map[raw_platform]

        raw_code = (row.code or "").strip()
        raw_variant = (row.variant or c.VARIANT_NA).strip().lower()

        if raw_platform == c.EXCHANGE_MONITOR_NAME and raw_code.lower() in ("em", "average"):
            target_code = "USD"
            target_variant = c.VARIANT_NA if raw_code.lower() == "em" else c.VARIANT_AVERAGE
            target_market_type = c.MARKET_TYPE_PARALLEL
        elif raw_platform == c.DOLARAPI_NAME or raw_variant in ("oficial", "paralelo"):
            target_code = raw_code.upper() or "USD"
            target_variant = c.VARIANT_NA
            if raw_variant == "oficial":
                target_market_type = c.MARKET_TYPE_OFFICIAL
            elif raw_variant == "paralelo":
                target_market_type = c.MARKET_TYPE_PARALLEL
            else:
                target_market_type = c.MARKET_TYPE_NA
        elif raw_platform == c.BCV_NAME:
            target_code = raw_code.upper()
            target_variant = raw_variant if raw_variant in _VALID_VARIANTS else c.VARIANT_NA
            target_market_type = c.MARKET_TYPE_OFFICIAL
        elif raw_platform in _PARALLEL_PLATFORMS:
            target_code = raw_code.upper()
            target_variant = raw_variant if raw_variant in _VALID_VARIANTS else c.VARIANT_NA
            target_market_type = c.MARKET_TYPE_PARALLEL
        else:
            target_code = raw_code.upper()
            target_variant = raw_variant if raw_variant in _VALID_VARIANTS else c.VARIANT_NA
            target_market_type = c.MARKET_TYPE_NA

        if target_code not in ct_map:
            asset_type = (
                c.ASSET_TYPE_STABLECOIN
                if target_code in ("USDT", "USDC")
                else c.ASSET_TYPE_CRYPTO
                if target_code == "BTC"
                else c.ASSET_TYPE_FIAT
            )
            clean_name = c.CANONICAL_CURRENCY_NAMES.get(
                target_code,
                (row.name or target_code).strip(),
            )
            conn.execute(
                sa.text(
                    'INSERT INTO currency_types (code, name, asset_type, icon_url, "createDate", "updateDate") '
                    "VALUES (:code, :name, :asset_type, NULL, :now, :now)"
                ),
                {"code": target_code, "name": clean_name, "asset_type": asset_type, "now": now},
            )
            new_ct_id = conn.execute(
                sa.text("SELECT id FROM currency_types WHERE code = :code"),
                {"code": target_code},
            ).scalar_one()
            ct_map[target_code] = int(new_ct_id)
        currency_id = ct_map[target_code]

        source_date = platform_dates.get(raw_platform)
        safe_value = float(row.value) if row.value is not None else 0.0
        safe_change = float(row.change) if row.change is not None else 0.0

        conn.execute(
            sa.text(
                "UPDATE currencies SET "
                "country_code = :country_code, "
                "currency_id = :currency_id, "
                "platform_id = :platform_id, "
                "variant = :variant, "
                "market_type = :market_type, "
                "value = :value, "
                "change = :change, "
                "source_date = :source_date "
                "WHERE id = :id"
            ),
            {
                "country_code": c.DEFAULT_COUNTRY_CODE,
                "currency_id": currency_id,
                "platform_id": platform_id,
                "variant": target_variant,
                "market_type": target_market_type,
                "value": safe_value,
                "change": safe_change,
                "source_date": source_date,
                "id": row.id,
            },
        )


def upgrade() -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    bind = op.get_bind()
    if bind is not None and bind.dialect.name == "postgresql":
        # Alembic crea alembic_version.version_num como VARCHAR(32) por defecto;
        # esta revisión mide 37 caracteres y PostgreSQL rechaza valores > 32.
        op.execute(
            "ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)"
        )

    op.create_table(
        "currency_types",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("asset_type", sa.String(), nullable=False),
        sa.Column("icon_url", sa.String(), nullable=True),
        sa.Column("createDate", sa.DateTime(), nullable=False),
        sa.Column("updateDate", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "asset_type IN ('fiat', 'stablecoin', 'crypto')",
            name="ck_currency_types_asset_type",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_currency_types_code"), "currency_types", ["code"], unique=True)

    op.create_table(
        "countries",
        sa.Column("code", sa.String(length=2), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("quote_currency_id", sa.Integer(), nullable=False),
        sa.Column("timezone", sa.String(), nullable=False),
        sa.Column("flag_url", sa.String(), nullable=True),
        sa.Column("createDate", sa.DateTime(), nullable=False),
        sa.Column("updateDate", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["quote_currency_id"],
            ["currency_types.id"],
            name="fk_countries_quote_currency_id",
        ),
        sa.PrimaryKeyConstraint("code"),
    )

    op.create_table(
        "platforms",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("url", sa.String(), nullable=True),
        sa.Column("logo_url", sa.String(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("createDate", sa.DateTime(), nullable=False),
        sa.Column("updateDate", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
        sa.UniqueConstraint("slug"),
    )

    conn = op.get_bind()
    ct_map, plat_map = _seed_catalogs(conn, now)

    op.add_column(
        "currencies",
        sa.Column("country_code", sa.String(length=2), nullable=True, server_default=c.DEFAULT_COUNTRY_CODE),
    )
    op.add_column("currencies", sa.Column("currency_id", sa.Integer(), nullable=True))
    op.add_column("currencies", sa.Column("platform_id", sa.Integer(), nullable=True))
    op.add_column(
        "currencies",
        sa.Column("market_type", sa.String(), nullable=True, server_default=c.MARKET_TYPE_NA),
    )
    op.add_column("currencies", sa.Column("source_date", sa.String(), nullable=True))

    # Soltamos primero el UNIQUE antiguo (code, platform, variant) antes del
    # backfill, porque DolarAPI colapsa variant 'oficial'/'paralelo' -> 'na'
    # diferenciándose por market_type.
    with op.batch_alter_table("currencies") as batch_op:
        batch_op.drop_constraint(OLD_UNIQUE_NAME, type_="unique")
        batch_op.drop_index(op.f("ix_currencies_code"))

    _backfill_currencies(conn, ct_map, plat_map, now)

    with op.batch_alter_table("currencies") as batch_op:
        batch_op.alter_column("country_code", existing_type=sa.String(length=2), nullable=False)
        batch_op.alter_column("currency_id", existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column("platform_id", existing_type=sa.Integer(), nullable=False)
        batch_op.alter_column("market_type", existing_type=sa.String(), nullable=False)
        batch_op.alter_column("value", existing_type=sa.Float(), nullable=False)
        batch_op.alter_column("change", existing_type=sa.Float(), nullable=False)
        batch_op.drop_column("code")
        batch_op.drop_column("name")
        batch_op.drop_column("platform")
        batch_op.create_foreign_key(
            "fk_currencies_country_code", "countries", ["country_code"], ["code"]
        )
        batch_op.create_foreign_key(
            "fk_currencies_currency_id", "currency_types", ["currency_id"], ["id"]
        )
        batch_op.create_foreign_key(
            "fk_currencies_platform_id", "platforms", ["platform_id"], ["id"]
        )
        batch_op.create_check_constraint(
            "ck_currencies_variant", "variant IN ('na', 'buy', 'sell', 'average')"
        )
        batch_op.create_check_constraint(
            "ck_currencies_market_type", "market_type IN ('na', 'official', 'parallel')"
        )
        batch_op.create_unique_constraint(
            NEW_UNIQUE_NAME,
            ["country_code", "currency_id", "platform_id", "variant", "market_type"],
        )
        batch_op.create_index(op.f("ix_currencies_country_code"), ["country_code"], unique=False)
        batch_op.create_index(op.f("ix_currencies_currency_id"), ["currency_id"], unique=False)
        batch_op.create_index(op.f("ix_currencies_platform_id"), ["platform_id"], unique=False)

    op.drop_table("platform_dates")


def downgrade() -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    op.create_table(
        "platform_dates",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("platform", sa.String(), nullable=False),
        sa.Column("date", sa.String(), nullable=True),
        sa.Column("createDate", sa.DateTime(), nullable=False),
        sa.Column("updateDate", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("platform"),
    )

    op.add_column("currencies", sa.Column("code", sa.String(), nullable=True))
    op.add_column("currencies", sa.Column("name", sa.String(), nullable=True))
    op.add_column("currencies", sa.Column("platform", sa.String(), nullable=True))

    # Soltamos el CHECK de variant y el UNIQUE nuevo antes de restaurar
    # 'oficial'/'paralelo' y Exchange Monitor 'average' -> 'na'.
    with op.batch_alter_table("currencies") as batch_op:
        batch_op.drop_constraint(NEW_UNIQUE_NAME, type_="unique")
        batch_op.drop_constraint("ck_currencies_market_type", type_="check")
        batch_op.drop_constraint("ck_currencies_variant", type_="check")

    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            "SELECT cur.id, ct.code AS ct_code, ct.name AS ct_name, "
            "p.name AS plat_name, cur.variant, cur.market_type, cur.source_date "
            "FROM currencies cur "
            "JOIN currency_types ct ON cur.currency_id = ct.id "
            "JOIN platforms p ON cur.platform_id = p.id "
            "ORDER BY cur.id"
        )
    ).fetchall()

    seen_platform_dates: Dict[str, str] = {}
    for row in rows:
        code = row.ct_code
        name = row.ct_name
        platform = row.plat_name
        variant = row.variant

        if platform == c.EXCHANGE_MONITOR_NAME and code == "USD":
            if variant == c.VARIANT_NA:
                code = "em"
                name = "Exchange Monitor"
            elif variant == c.VARIANT_AVERAGE:
                code = "average"
                name = "Promedio"
                variant = c.VARIANT_NA
        elif platform == c.DOLARAPI_NAME:
            if row.market_type == c.MARKET_TYPE_OFFICIAL:
                variant = "oficial"
                name = "Oficial"
            elif row.market_type == c.MARKET_TYPE_PARALLEL:
                variant = "paralelo"
                name = "Paralelo"

        conn.execute(
            sa.text(
                "UPDATE currencies SET code = :code, name = :name, platform = :platform, "
                "variant = :variant WHERE id = :id"
            ),
            {
                "code": code,
                "name": name,
                "platform": platform,
                "variant": variant,
                "id": row.id,
            },
        )
        if row.source_date and platform not in seen_platform_dates:
            seen_platform_dates[platform] = row.source_date

    for plat_name, date_str in seen_platform_dates.items():
        conn.execute(
            sa.text(
                'INSERT INTO platform_dates (platform, date, "createDate", "updateDate") '
                "VALUES (:platform, :date, :now, :now)"
            ),
            {"platform": plat_name, "date": date_str, "now": now},
        )

    with op.batch_alter_table("currencies") as batch_op:
        batch_op.drop_index(op.f("ix_currencies_platform_id"))
        batch_op.drop_index(op.f("ix_currencies_currency_id"))
        batch_op.drop_index(op.f("ix_currencies_country_code"))
        batch_op.drop_constraint("fk_currencies_platform_id", type_="foreignkey")
        batch_op.drop_constraint("fk_currencies_currency_id", type_="foreignkey")
        batch_op.drop_constraint("fk_currencies_country_code", type_="foreignkey")
        batch_op.drop_column("source_date")
        batch_op.drop_column("market_type")
        batch_op.drop_column("platform_id")
        batch_op.drop_column("currency_id")
        batch_op.drop_column("country_code")
        batch_op.alter_column("code", existing_type=sa.String(), nullable=False)
        batch_op.alter_column("value", existing_type=sa.Float(), nullable=True)
        batch_op.alter_column("change", existing_type=sa.Float(), nullable=True)
        batch_op.create_index(op.f("ix_currencies_code"), ["code"], unique=False)
        batch_op.create_unique_constraint(OLD_UNIQUE_NAME, ["code", "platform", "variant"])

    op.drop_table("platforms")
    op.drop_table("countries")
    op.drop_index(op.f("ix_currency_types_code"), table_name="currency_types")
    op.drop_table("currency_types")
