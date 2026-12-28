"""Issue #8: panel de bienvenida en Root (/) con enlaces a docs, front-ends y paleta themeV2."""

from fastapi.testclient import TestClient

import api.main as main
from api.utils.html.root_html import root_html


client = TestClient(main.app, raise_server_exceptions=False)


def test_root_returns_200_html_with_navigation_links():
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]

    body = resp.text
    assert 'href="/redoc"' in body
    assert 'href="/docs"' in body
    assert 'href="/health/ui"' in body
    assert 'href="/health"' in body
    assert 'href="https://github.com/Teixeira49/bcv_tracker_app"' in body
    assert 'rel="noopener noreferrer"' in body


def test_root_uses_theme_v2_palette():
    body = client.get("/").text
    for color in ("#02466D", "#064469", "#0B2B43", "#040A10", "#0A243A", "#39E079", "#1187CE"):
        assert color in body


def test_root_html_escapes_app_name_and_version():
    rendered = root_html('<script>alert("x")</script>', '1.0"><img src=x>')
    assert "<script>" not in rendered
    assert "&lt;script&gt;" in rendered
    assert '1.0&quot;&gt;&lt;img' in rendered
