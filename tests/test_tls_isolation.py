"""Issue #32: la desactivación de verificación TLS se aísla solo al host del BCV."""

import httpx
import pytest

from api.core.client.http_client import HttpClient
from api.utils.constants.constants import Constants as c


def _recording_client(bucket, name):
    def handler(request):
        bucket.append((name, str(request.url)))
        return httpx.Response(200, json={"ok": True})

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_constants_exposes_scoped_bcv_verify_tls():
    """Constants expone BCV_VERIFY_TLS y elimina el flag global VERIFY."""
    assert c.BCV_VERIFY_TLS is False
    assert not hasattr(c, "VERIFY")


@pytest.mark.asyncio
async def test_verify_false_allowed_only_for_configured_bcv_host(monkeypatch):
    """Solo OFFICIAL_MARKET_DATA_PROVIDER_URL puede usar verify=False."""
    monkeypatch.setenv("OFFICIAL_MARKET_DATA_PROVIDER_URL", "https://www.bcv.org.ve")
    used = []
    http = HttpClient()

    async with _recording_client(used, "secure") as secure, \
            _recording_client(used, "insecure") as insecure:
        http.set_shared_clients(secure=secure, insecure=insecure)
        await http.get_content("https://www.bcv.org.ve/tasas", verify=False)

    assert used == [("insecure", "https://www.bcv.org.ve/tasas")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "https://api.yadio.io/exrates/VES",
        "https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search",
        "https://evil.example/fake",
        "https://www.bcv.org.ve.evil.example/",
    ],
)
async def test_verify_false_rejected_for_non_bcv_hosts(monkeypatch, url):
    """Cualquier host distinto al del BCV falla con ValueError si pide verify=False."""
    monkeypatch.setenv("OFFICIAL_MARKET_DATA_PROVIDER_URL", "https://www.bcv.org.ve")
    used = []
    http = HttpClient()

    async with _recording_client(used, "secure") as secure, \
            _recording_client(used, "insecure") as insecure:
        http.set_shared_clients(secure=secure, insecure=insecure)
        with pytest.raises(ValueError, match="BCV"):
            await http.get_content(url, verify=False)

    assert used == []


@pytest.mark.asyncio
async def test_standard_http_verbs_always_use_secure_client(monkeypatch):
    """get/post/put/delete/patch siempre utilizan el cliente con TLS verificado."""
    monkeypatch.setenv("OFFICIAL_MARKET_DATA_PROVIDER_URL", "https://www.bcv.org.ve")
    used = []
    http = HttpClient()

    async with _recording_client(used, "secure") as secure, \
            _recording_client(used, "insecure") as insecure:
        http.set_shared_clients(secure=secure, insecure=insecure)
        await http.get("https://api.yadio.io/rates")
        await http.post("https://p2p.binance.com/search", data="{}")
        await http.put("https://other.local/item", data="{}")
        await http.delete("https://other.local/item")
        await http.patch("https://other.local/item", data="{}")

    assert len(used) == 5
    assert all(client_name == "secure" for client_name, _ in used)
