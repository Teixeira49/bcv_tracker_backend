"""Infraestructura de conexión, sesión y ciclo de vida de base de datos (SQLAlchemy 2.0)."""

from contextlib import contextmanager
from typing import Iterator, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import NullPool

from api.core.config.config import get_settings
from api.models.bd_currency import Base
from api.models.bd_provider_health import ProviderHealth  # noqa: F401 - registra tabla en metadata
from api.models.bd_setting import AppSetting  # noqa: F401 - registra tabla en metadata

DATABASE_URL = get_settings().DATABASE_URL

if not DATABASE_URL:
    raise ValueError("No DATABASE_URL environment variable set")


def build_engine(database_url: str) -> Engine:
    """Construye el engine de SQLAlchemy adaptado al entorno de ejecución.

    - **PostgreSQL (producción / Vercel serverless):** ``pool_pre_ping=True`` y
      ``NullPool`` para evitar conexiones muertas entre invocaciones congeladas.
    - **SQLite (tests locales en memoria):** conserva el pool por defecto.
    """
    if database_url.startswith("sqlite"):
        return create_engine(database_url, pool_pre_ping=True)
    return create_engine(
        database_url,
        pool_pre_ping=True,
        poolclass=NullPool,
    )


engine = build_engine(DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def resolve_engine(session: Session) -> Optional[Engine]:
    """Obtiene el ``Engine`` asociado a una sesión si existe."""
    try:
        bind = session.get_bind()
    except Exception:
        return None
    if isinstance(bind, Connection):
        return bind.engine
    if isinstance(bind, Engine):
        return bind
    return None


@contextmanager
def session_scope(
    session: Optional[Session] = None,
    *,
    commit: bool = False,
) -> Iterator[Session]:
    """Gestiona una sesión SQLAlchemy propia o reutiliza la inyectada."""
    owns_session = session is None
    db = session if session is not None else SessionLocal()
    try:
        yield db
        if owns_session and commit:
            db.commit()
    except Exception:
        if owns_session and commit:
            db.rollback()
        raise
    finally:
        if owns_session:
            db.close()


def init_db() -> None:
    """Crea las tablas si no existen y siembra los catálogos de referencia."""
    from api.db.seed import clear_catalog_cache, ensure_reference_catalog

    Base.metadata.create_all(bind=engine)
    clear_catalog_cache(engine)
    with session_scope(commit=True) as session:
        ensure_reference_catalog(session)


def check_db_ready() -> bool:
    """Verifica conectividad real con la base de datos ejecutando ``SELECT 1``."""
    with session_scope() as session:
        session.execute(text("SELECT 1"))
        return True
