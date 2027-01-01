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


def test_redoc_pins_version_and_removes_invalid_tonal_color_key():
    """Issue #167: /redoc debe pinnear ReDoc v2, quitar colors.tonal y exponer openapi.json."""
    res = client.get("/redoc")
    assert res.status_code == 200
    html = res.text

    assert "https://cdn.redoc.ly/redoc/v2.2.0/bundles/redoc.standalone.js" in html
    assert "/latest/" not in html
    assert '"tonal":' not in html
    assert '"tonalOffset": 0.2' in html
    assert "typeof Redoc === 'undefined'" in html
    assert ".scheme-container" not in html

    openapi_res = client.get("/openapi.json")
    assert openapi_res.status_code == 200
    assert "openapi" in openapi_res.json()
