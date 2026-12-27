"""agrega tabla app_settings para configuraciones dinámicas por tópico

Crea la tabla ``app_settings`` (issue #111), pensada para almacenar settings
configurables por tópico (p. ej. ``alerts.email``, ``alerts.telegram``) con un
payload JSON/JSONB y un flag booleano ``enabled`` consultable antes de enviar
notificaciones.

Revision ID: 0003_add_app_settings_table
Revises: 0002_add_currency_variant
Create Date: 2026-12-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "0003_add_app_settings_table"
down_revision: Union[str, Sequence[str], None] = "0002_add_currency_variant"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea la tabla ``app_settings`` y su índice único por ``topic``."""
    op.create_table(
        "app_settings",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("topic", sa.String(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column(
            "config",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("description", sa.String(), nullable=True),
        sa.Column("createDate", sa.DateTime(), nullable=False),
        sa.Column("updateDate", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_app_settings_topic"), "app_settings", ["topic"], unique=True)


def downgrade() -> None:
    """Revierte la creación de ``app_settings`` y su índice único."""
    op.drop_index(op.f("ix_app_settings_topic"), table_name="app_settings")
    op.drop_table("app_settings")
