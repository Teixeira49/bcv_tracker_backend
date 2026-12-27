"""Issue #47: configuración del pool de SQLAlchemy para entorno serverless."""

from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool

from api.services.bd_service import build_engine


def test_postgres_engine_uses_null_pool_and_pre_ping():
    """En PostgreSQL usa NullPool y pool_pre_ping=True para evitar conexiones zombis."""
    engine = build_engine("postgresql://user:pass@localhost:5432/dolartracker")
    try:
        assert isinstance(engine.pool, NullPool)
        assert engine.pool._pre_ping is True
    finally:
        engine.dispose()


def test_sqlite_engine_uses_pre_ping_without_null_pool():
    """En SQLite en memoria preserva el pool por defecto con pool_pre_ping=True."""
    engine = build_engine("sqlite:///:memory:")
    try:
        assert not isinstance(engine.pool, NullPool)
        assert engine.pool._pre_ping is True

        LocalBase = declarative_base()

        class Item(LocalBase):
            __tablename__ = "items"
            id = Column(Integer, primary_key=True)
            name = Column(String)

        LocalBase.metadata.create_all(bind=engine)
        LocalSession = sessionmaker(bind=engine)

        with LocalSession() as s1:
            s1.add(Item(name="usd"))
            s1.commit()

        with LocalSession() as s2:
            assert s2.query(Item).one().name == "usd"
    finally:
        engine.dispose()
