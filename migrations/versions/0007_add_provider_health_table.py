"""crea tabla provider_health para estado persistente de salud y cooldown

Crea la tabla fija ``provider_health`` (una fila por proveedor soportado)
para registrar resultados de ``PUT /update-currencies``, clasificar errores
y mantener el cooldown de alertas entre cold starts serverless (issue #170).

Revision ID: 0007_add_provider_health_table
Revises: 0006_update_blob_asset_urls
Create Date: 2026-12-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0007_add_provider_health_table"
down_revision: Union[str, Sequence[str], None] = "0006_update_blob_asset_urls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "provider_health",
        sa.Column("market_key", sa.String(length=32), nullable=False),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'ok'"),
        ),
        sa.Column(
            "consecutive_failures",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("last_ok_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error_category", sa.String(length=32), nullable=True),
        sa.Column("last_http_status", sa.Integer(), nullable=True),
        sa.Column("last_error_message", sa.Text(), nullable=True),
        sa.Column("last_alerted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_alerted_category", sa.String(length=32), nullable=True),
        sa.Column("last_latency_ms", sa.Integer(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("market_key"),
    )


def downgrade() -> None:
    op.drop_table("provider_health")
