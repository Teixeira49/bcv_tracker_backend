"""Configuración compartida de la suite de pruebas.

Fija las variables de entorno requeridas por la app **antes** de importar
cualquier módulo de ``api``:

- ``DATABASE_URL`` en memoria (SQLite), porque ``api.services.bd_service`` la
  exige al importarse. ``create_engine`` es perezoso, así que no abre ninguna
  conexión real: basta con que la variable exista.
- Las URLs de las fuentes externas, porque ``api.main`` corre
  ``Config.validate()`` (fail-fast) al arrancar; sin ellas la app se montaría en
  modo *import error* y los routers de negocio no quedarían disponibles para los
  tests con ``TestClient``. Son URLs de marcador: los tests mockean la red y no
  llegan a golpearlas.
"""
import os

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")
os.environ.setdefault("OFFICIAL_MARKET_DATA_PROVIDER_URL", "http://testserver.local")
os.environ.setdefault("MARKET_DATA_PROVIDER_A_URL", "http://testserver.local")
os.environ.setdefault("MARKET_DATA_PROVIDER_B_URL", "http://testserver.local")
os.environ.setdefault("MARKET_DATA_PROVIDER_C_URL", "http://testserver.local")
os.environ.setdefault("MARKET_DATA_PROVIDER_D_URL", "http://testserver.local")
os.environ.setdefault("MARKET_DATA_PROVIDER_E_URL", "http://testserver.local")
os.environ.setdefault("MARKET_DATA_PROVIDER_F_URL", "http://testserver.local")
os.environ.setdefault("MARKET_DATA_PROVIDER_G_URL", "http://testserver.local")
os.environ.setdefault("MARKET_DATA_PROVIDER_H_URL", "http://testserver.local")

import pytest


@pytest.fixture(autouse=True)
def _bypass_write_auth_by_default(request):
    """Omite verify_write_access en tests existentes salvo @pytest.mark.auth_enforced."""
    if request.node.get_closest_marker("auth_enforced"):
        yield
        return

    import api.main as main
    from api.core.auth.write_auth import verify_write_access

    previous = main.app.dependency_overrides.get(verify_write_access)
    main.app.dependency_overrides[verify_write_access] = lambda: None
    try:
        yield
    finally:
        if previous is None:
            main.app.dependency_overrides.pop(verify_write_access, None)
        else:
            main.app.dependency_overrides[verify_write_access] = previous


@pytest.fixture(autouse=True)
def _reset_write_rate_limiter():
    """Limpia los contadores de rate-limit antes y después de cada test."""
    from api.core.auth.rate_limit import write_rate_limiter

    write_rate_limiter.reset()
    try:
        yield
    finally:
        write_rate_limiter.reset()


@pytest.fixture(autouse=True)
def _reset_live_rate_cache():
    """Limpia la caché TTL en memoria antes y después de cada test."""
    from api.core.cache.ttl_cache import live_rate_cache

    live_rate_cache.clear()
    try:
        yield
    finally:
        live_rate_cache.clear()
