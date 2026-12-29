"""Tests para temas personalizados de Swagger UI (/docs) y ReDoc (/redoc)."""

from fastapi.testclient import TestClient

import api.main as main

client = TestClient(main.app)


def test_swagger_docs_styles_scheme_container_and_authorize():
    """Issue #166: .scheme-container debe usar fondo oscuro y Authorize legible."""
    res = client.get("/docs")
    assert res.status_code == 200
    html = res.text

    assert ".swagger-ui .scheme-container" in html
    assert "background-color: #0A243A !important;" in html
    assert "box-shadow: none !important;" in html
    assert ".swagger-ui .btn.authorize" in html
    assert "background-color: #040A10 !important; color: #FFFFFF !important;" in html
    assert ".swagger-ui .scheme-container .schemes > label" in html
