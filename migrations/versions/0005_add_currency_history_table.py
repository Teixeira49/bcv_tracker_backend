"""agrega tabla append-only currency_history para serie temporal

Crea la tabla ``currency_history`` sobre las mismas FKs y ejes de dominio de
``currencies`` (``country_code``, ``currency_id``, ``platform_id``,
``variant``, ``market_type``), sin restricción ``UNIQUE`` para almacenar la
serie temporal completa de cotizaciones (issue #14).

Revision ID: 0005_add_currency_history_table
Revises: 0004_normalize_schema_and_market_type
Create Date: 2026-12-28
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from api.utils.constants.constants import Constants as c


# revision identifiers, used by Alembic.
revision: str = "0005_add_currency_history_table"
down_revision: Union[str, Sequence[str], None] = "0004_normalize_schema_and_market_type"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "currency_history",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column(
            "country_code",
            sa.String(length=2),
            server_default=c.DEFAULT_COUNTRY_CODE,
            nullable=False,
        ),
        sa.Column("currency_id", sa.Integer(), nullable=False),
        sa.Column("platform_id", sa.Integer(), nullable=False),
        sa.Column(
            "variant",
            sa.String(),
            server_default=c.VARIANT_NA,
            nullable=False,
        ),
        sa.Column(
            "market_type",
            sa.String(),
            server_default=c.MARKET_TYPE_NA,
            nullable=False,
        ),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("change", sa.Float(), nullable=False),
        sa.Column("source_date", sa.String(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "variant IN ('na', 'buy', 'sell', 'average')",
            name="ck_currency_history_variant",
        ),
        sa.CheckConstraint(
            "market_type IN ('na', 'official', 'parallel')",
            name="ck_currency_history_market_type",
        ),
        sa.ForeignKeyConstraint(
            ["country_code"],
            ["countries.code"],
            name="fk_currency_history_country_code",
        ),
        sa.ForeignKeyConstraint(
            ["currency_id"],
            ["currency_types.id"],
            name="fk_currency_history_currency_id",
        ),
        sa.ForeignKeyConstraint(
            ["platform_id"],
            ["platforms.id"],
            name="fk_currency_history_platform_id",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_currency_history_recorded_at"),
        "currency_history",
        ["recorded_at"],
        unique=False,
    )
    op.create_index(
        "ix_currency_history_lookup",
        "currency_history",
        [
            "country_code",
            "currency_id",
            "platform_id",
            "variant",
            "market_type",
            "recorded_at",
        ],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_currency_history_lookup", table_name="currency_history")
    op.drop_index(op.f("ix_currency_history_recorded_at"), table_name="currency_history")
    op.drop_table("currency_history")
