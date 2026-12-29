"""actualiza URLs de logos, iconos y banderas al bucket público Vercel Blob

Migra ``platforms.logo_url``, ``currency_types.icon_url`` y ``countries.flag_url``
a las URLs públicas estables del Blob Store ``dolartracker-assets`` (issue #75).

Revision ID: 0006_update_blob_asset_urls
Revises: 0005_add_currency_history_table
Create Date: 2026-12-28
"""
from typing import Dict, Sequence, Union

from alembic import op
import sqlalchemy as sa

from api.utils.constants.constants import Constants as c


# revision identifiers, used by Alembic.
revision: str = "0006_update_blob_asset_urls"
down_revision: Union[str, Sequence[str], None] = "0005_add_currency_history_table"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW_PLATFORM_LOGOS: Dict[str, str] = {
    c.BCV_SLUG: c.BCV_LOGO_URL,
    c.YADIO_SLUG: c.YADIO_LOGO_URL,
    c.BINANCE_SLUG: c.BINANCE_LOGO_URL,
    c.BYBIT_SLUG: c.BYBIT_LOGO_URL,
    c.OKX_SLUG: c.OKX_LOGO_URL,
    c.BITGET_SLUG: c.BITGET_LOGO_URL,
    c.AIRTM_SLUG: c.AIRTM_LOGO_URL,
    c.DOLARAPI_SLUG: c.DOLARAPI_LOGO_URL,
    c.EXCHANGE_MONITOR_SLUG: c.EXCHANGE_MONITOR_LOGO_URL,
}

_LEGACY_PLATFORM_LOGOS: Dict[str, str] = {
    c.BCV_SLUG: "https://encrypted-tbn0.gstatic.com/images?q=tbn:ANd9GcSOo4msUmPyGaYEjUT2wXmHvhFTAmM-5k9NbQ&s",
    c.YADIO_SLUG: "https://yadio.io/social/logo_sq.png",
    c.BINANCE_SLUG: "https://public.bnbstatic.com/20190405/eb2349c3-b2f8-4a93-a286-8f86a62ea9d8.png",
    c.BYBIT_SLUG: "https://s2.coinmarketcap.com/static/img/exchanges/128x128/521.png",
    c.OKX_SLUG: "https://s2.coinmarketcap.com/static/img/exchanges/128x128/294.png",
    c.BITGET_SLUG: "https://s2.coinmarketcap.com/static/img/exchanges/128x128/513.png",
    c.AIRTM_SLUG: "https://www.google.com/s2/favicons?domain=airtm.com&sz=128",
    c.DOLARAPI_SLUG: "https://www.google.com/s2/favicons?domain=dolarapi.com&sz=128",
    c.EXCHANGE_MONITOR_SLUG: "https://exchangemonitor.net/assets/img/logo.png",
}


def upgrade() -> None:
    conn = op.get_bind()

    for slug, url in _NEW_PLATFORM_LOGOS.items():
        conn.execute(
            sa.text("UPDATE platforms SET logo_url = :url WHERE slug = :slug"),
            {"url": url, "slug": slug},
        )

    for code, url in c.CURRENCY_ICON_URLS.items():
        conn.execute(
            sa.text("UPDATE currency_types SET icon_url = :url WHERE code = :code"),
            {"url": url, "code": code},
        )

    for code, url in c.COUNTRY_FLAG_URLS.items():
        conn.execute(
            sa.text("UPDATE countries SET flag_url = :url WHERE code = :code"),
            {"url": url, "code": code},
        )


def downgrade() -> None:
    conn = op.get_bind()

    for slug, url in _LEGACY_PLATFORM_LOGOS.items():
        conn.execute(
            sa.text("UPDATE platforms SET logo_url = :url WHERE slug = :slug"),
            {"url": url, "slug": slug},
        )

    for code in c.CURRENCY_ICON_URLS:
        conn.execute(
            sa.text("UPDATE currency_types SET icon_url = NULL WHERE code = :code"),
            {"code": code},
        )

    for code in c.COUNTRY_FLAG_URLS:
        conn.execute(
            sa.text("UPDATE countries SET flag_url = NULL WHERE code = :code"),
            {"code": code},
        )
