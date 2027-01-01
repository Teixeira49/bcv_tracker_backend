"""Capa de persistencia: sesión, seeding y repositorios SQLAlchemy."""

from api.db.seed import (
    SEED_COUNTRIES,
    SEED_CURRENCY_TYPES,
    SEED_PLATFORMS,
    CatalogCache,
    clear_catalog_cache,
    ensure_reference_catalog,
)
from api.db.session import (
    DATABASE_URL,
    SessionLocal,
    build_engine,
    check_db_ready,
    engine,
    init_db,
    session_scope,
)

__all__ = [
    "CatalogCache",
    "DATABASE_URL",
    "SEED_COUNTRIES",
    "SEED_CURRENCY_TYPES",
    "SEED_PLATFORMS",
    "SessionLocal",
    "build_engine",
    "check_db_ready",
    "clear_catalog_cache",
    "engine",
    "ensure_reference_catalog",
    "init_db",
    "session_scope",
]
