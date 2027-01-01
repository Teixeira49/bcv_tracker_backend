"""Repositorio concreto de consultas ORM para ``ProviderHealth``."""

from typing import Dict, List, Sequence

from sqlalchemy.orm import Session

from api.models.bd_provider_health import ProviderHealth


def get_provider_health_by_keys(
    session: Session,
    market_keys: Sequence[str],
) -> Dict[str, ProviderHealth]:
    """Devuelve filas existentes de ``provider_health`` indexadas por ``market_key``."""
    if not market_keys:
        return {}
    return {
        row.market_key: row
        for row in session.query(ProviderHealth)
        .filter(ProviderHealth.market_key.in_(market_keys))
        .all()
    }


def get_all_provider_health(session: Session) -> Dict[str, ProviderHealth]:
    """Devuelve todas las filas de ``provider_health`` indexadas por ``market_key``."""
    return {
        row.market_key: row
        for row in session.query(ProviderHealth).all()
    }


def add_provider_health(session: Session, row: ProviderHealth) -> None:
    """Agrega una nueva fila ``ProviderHealth`` a la sesión activa."""
    session.add(row)
