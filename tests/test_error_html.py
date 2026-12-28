"""Tests para Issue #7: error_html dark-mode branding y centralización de head_links."""

from fastapi.testclient import TestClient

import api.main as main
from api.utils.html.error_html import error_html
from api.utils.html.head_links import FAVICON_LINKS_HTML
from api.utils.html.health_html import health_html
from api.utils.html.root_html import root_html


client = TestClient(main.app, raise_server_exceptions=False)


def test_error_html_matches_dark_mode_branding_and_favicons():
    """error_html usa los colores themeV2, el logo oficial y los 3 favicons compartidos."""
    rendered = error_html(
        title="Servicio no disponible",
        message="Intenta más tarde.",
        status_code=503,
    )
    assert "<!DOCTYPE html>" in rendered
    for color in ("#040A10", "#0A243A", "#02466D", "#39E079"):
        assert color in rendered
    assert "/logo_center.svg" in rendered
    assert "/favicon.png" in rendered
    assert "/favicon.ico" in rendered
    assert "/apple-touch-icon.png" in rendered
    assert "HTTP 503" in rendered


def test_error_html_escapes_dynamic_content():
    """error_html escapa HTML/XSS en todos los textos dinámicos."""
    rendered = error_html(
        title='<script>alert("t")</script>',
        message='<img src=x onerror=alert(1)>',
        detail_hint='<b>"boom"</b>',
        app_name='<svg onload=alert(1)>',
    )
    assert "<script>" not in rendered
    assert "<img src=x" not in rendered
    assert "<svg onload" not in rendered
    assert "&lt;script&gt;alert(&quot;t&quot;)&lt;/script&gt;" in rendered
    assert "&lt;img src=x onerror=alert(1)&gt;" in rendered
    assert "&lt;b&gt;&quot;boom&quot;&lt;/b&gt;" in rendered


def test_error_html_ignores_unsafe_debug_url():
    """debug_url solo se renderiza si es ruta relativa segura ('/...')."""
    rendered = error_html(debug_url="javascript:alert(1)")
    assert "javascript:alert" not in rendered

    rendered_safe = error_html(debug_url="/__import_error")
    assert 'href="/__import_error"' in rendered_safe


def test_shared_head_links_used_across_html_views():
    """Todas las vistas HTML comparten los links de favicon centralizados."""
    for link in FAVICON_LINKS_HTML.splitlines():
        clean = link.strip()
        assert clean in root_html("DolarTracker", "3.1.0")
        assert clean in health_html("DolarTracker", "3.1.0")
        assert clean in error_html()

    for path in ("/", "/health/ui", "/docs", "/redoc"):
        res = client.get(path)
        assert res.status_code == 200
        assert "/favicon.png" in res.text
        assert "/favicon.ico" in res.text
        assert "/apple-touch-icon.png" in res.text
