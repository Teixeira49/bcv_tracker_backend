"""Issue #69: agrupación de endpoints de Swagger/OpenAPI por mercado."""

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

import api.controller.venezuela_controller as ctrl
import api.main as main
from api.utils.constants.tags_metadata import tags_metadata


client = TestClient(main.app, raise_server_exceptions=False)


def test_every_venezuela_route_has_registered_market_tag():
    """Cada ruta usa una tag propia registrada en tags_metadata, nunca 'Venezuela'."""
    registered = {item["name"] for item in tags_metadata}
    routes = [r for r in ctrl.router.routes if isinstance(r, APIRoute)]
    assert routes

    for route in routes:
        assert len(route.tags) == 1, f"{route.path} debe tener exactamente 1 tag, tiene {route.tags}"
        tag_name = route.tags[0]
        assert tag_name != "Venezuela", f"{route.path} sigue usando la tag genérica 'Venezuela'"
        assert tag_name in registered, f"Tag '{tag_name}' ({route.path}) no está en tags_metadata"


def test_openapi_excludes_generic_venezuela_tag():
    """La tag genérica 'Venezuela' ya no aparece en el esquema OpenAPI."""
    main.app.openapi_schema = None
    schema = main.app.openapi()
    tag_names = {t["name"] for t in schema.get("tags", [])}
    assert "Venezuela" not in tag_names
    assert "Venezuela | BCV" in tag_names
    assert "Venezuela | Binance P2P" in tag_names
    assert "Venezuela | Multi-Fuente" in tag_names
    assert "Venezuela | Save Data" in tag_names


def test_docs_and_redoc_still_respond_200():
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
