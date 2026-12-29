"""Issue #5: favicon nítido multi-resolución y soporte retina en todas las vistas HTML."""

import struct

import pytest
from fastapi.testclient import TestClient

import api.main as main

client = TestClient(main.app)


def _png_dimensions(payload: bytes) -> tuple[int, int]:
    assert payload.startswith(b"\x89PNG\r\n\x1a\n")
    width, height = struct.unpack(">II", payload[16:24])
    return width, height


def test_favicon_ico_is_multi_resolution():
    """GET /favicon.ico sirve un ICO válido con al menos 3 resoluciones (16, 32, 48)."""
    res = client.get("/favicon.ico")

    assert res.status_code == 200
    assert "icon" in res.headers["content-type"]
    assert res.headers["cache-control"] == "public, max-age=86400"
    data = res.content
    assert data[:4] == b"\x00\x00\x01\x00"
    image_count = struct.unpack("<H", data[4:6])[0]
    assert image_count >= 3


@pytest.mark.parametrize(
    ("path", "expected_size"),
    [
        ("/favicon.png", (192, 192)),
        ("/apple-touch-icon.png", (180, 180)),
    ],
)
def test_png_favicons_serve_sharp_dimensions(path: str, expected_size: tuple[int, int]):
    """Los endpoints PNG sirven imágenes válidas con dimensiones nítidas para retina."""
    res = client.get(path)

    assert res.status_code == 200
    assert res.headers["content-type"] == "image/png"
    assert res.headers["cache-control"] == "public, max-age=86400"
    assert _png_dimensions(res.content) == expected_size


@pytest.mark.parametrize("path", ["/", "/docs", "/redoc", "/health/ui"])
def test_html_views_reference_all_favicons(path: str):
    """Todas las vistas HTML declaran PNG 192x192 después de ICO (prioridad alta resolución)."""
    res = client.get(path)

    assert res.status_code == 200
    html = res.text
    assert "/favicon.png?v=2" in html
    assert "/favicon.ico?v=2" in html
    assert "/apple-touch-icon.png?v=2" in html
    assert html.rfind("/favicon.png") > html.rfind("/favicon.ico")
