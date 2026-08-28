"""task-002 R2 — Exception mapping to proper HTTP status codes and error bodies."""
import os
import sys

import fakeredis.aioredis
import httpx
import pytest
import respx
from fastapi.testclient import TestClient

os.environ.setdefault("ADMIN_TOKEN", "test-admin-token-deadbeef")
sys.path.insert(0, os.getcwd())

from qdrant_client import AsyncQdrantClient  # noqa: E402

from app import kb, store  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402

BASE = "http://localhost:11434"


@pytest.fixture(autouse=True)
def _settings():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
async def _redis(monkeypatch):
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    monkeypatch.setattr(store, "_pool", fake)
    yield fake
    await fake.aclose()
    monkeypatch.setattr(store, "_pool", None)


@pytest.fixture(autouse=True)
async def _qdrant(monkeypatch):
    c = AsyncQdrantClient(location=":memory:")
    monkeypatch.setattr(kb, "_qdrant", c)
    yield c
    await c.close()
    monkeypatch.setattr(kb, "_qdrant", None)


@pytest.fixture
def client():
    with TestClient(fastapi_app) as c:
        yield c


@pytest.fixture
def key(client):
    r = client.post(
        "/admin/keys",
        headers={"X-Admin-Token": os.environ["ADMIN_TOKEN"]},
        json={"project": "verify"},
    )
    assert r.status_code == 200, r.text
    return r.json()["key"]


CHAT_BODY = {"messages": [{"role": "user", "content": "hi"}]}
GEN_BODY = {"prompt": "hi"}
SIGNAL_BODY = {
    "symbol": "AAPL",
    "side": "buy",
    "strategy": "s",
    "price": "1",
    "indicators": "i",
}
NEWS_BODY = {"title": "t", "body": "b"}
EMBED_BODY = {"text": "hello"}
MARKET_BODY = {"market": "domestic"}


def _route_cases():
    """LLM routes that should map httpx exceptions to error responses."""
    return [
        ("/v1/chat", "post", "/api/chat", CHAT_BODY),
        ("/v1/generate", "post", "/api/generate", GEN_BODY),
        ("/v1/analyze/trading-signal", "post", "/api/chat", SIGNAL_BODY),
        ("/v1/analyze/news-sentiment", "post", "/api/chat", NEWS_BODY),
        ("/v1/embed", "post", "/api/embeddings", EMBED_BODY),
    ]


# ================================================================ R2 — Exception Mapping


@pytest.mark.parametrize("route,_m,upstream,body", _route_cases())
def test_readtimeout_maps_to_504_everywhere(client, key, route, _m, upstream, body):
    """ReadTimeout → 504 Gateway Timeout with detail.error='upstream_timeout'."""
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.post(upstream).mock(side_effect=httpx.ReadTimeout("timed out"))
        res = client.post(route, headers={"X-API-Key": key}, json=body)
    assert res.status_code == 504, (route, res.status_code, res.text)
    d = res.json()["detail"]
    assert d["error"] == "upstream_timeout"
    assert d["endpoint"] == upstream
    assert isinstance(d["timeout_seconds"], (int, float))
    # No internal information leakage
    assert "localhost:11434" not in res.text
    assert "Traceback" not in res.text


def test_models_route_readtimeout_504(client):
    """GET /v1/models should also map ReadTimeout → 504."""
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.get("/api/tags").mock(side_effect=httpx.ReadTimeout("t"))
        res = client.get("/v1/models")
    assert res.status_code == 504
    assert res.json()["detail"]["error"] == "upstream_timeout"
    assert res.json()["detail"]["timeout_seconds"] == 15.0  # tags-specific timeout


def test_market_context_readtimeout_504(client, key):
    """POST /v1/market-context should map ReadTimeout → 504 (not 502)."""
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.1, 0.2, 0.3]})
        )
        r.post("/api/chat").mock(side_effect=httpx.ReadTimeout("t"))
        res = client.post(
            "/v1/market-context",
            headers={"X-API-Key": key},
            json=MARKET_BODY,
        )
    assert res.status_code == 504, res.text
    assert res.json()["detail"]["error"] == "upstream_timeout"


@pytest.mark.parametrize(
    "exc,expected_status,expected_error",
    [
        (httpx.ConnectError("refused"), 503, "upstream_unavailable"),
        (httpx.ConnectTimeout("ct"), 503, "upstream_unavailable"),
        (httpx.PoolTimeout("pt"), 503, "gateway_saturated"),
        (httpx.ReadError("re"), 502, "upstream_request_failed"),
    ],
)
def test_transport_error_mapping(client, key, exc, expected_status, expected_error):
    """Various httpx transport errors map to correct status codes."""
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.post("/api/chat").mock(side_effect=exc)
        res = client.post("/v1/chat", headers={"X-API-Key": key}, json=CHAT_BODY)
    assert res.status_code == expected_status, res.text
    assert res.json()["detail"]["error"] == expected_error
    assert "localhost:11434" not in res.text


def test_http_status_error_maps_to_502(client, key):
    """HTTPStatusError (upstream returned 4xx/5xx) → 502 with upstream_status."""
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.post("/api/chat").mock(
            return_value=httpx.Response(404, text="model 'x' not found")
        )
        res = client.post("/v1/chat", headers={"X-API-Key": key}, json=CHAT_BODY)
    assert res.status_code == 502, res.text
    d = res.json()["detail"]
    assert d["error"] == "upstream_error"
    assert d["upstream_status"] == 404
    # Upstream response body should not leak to client
    assert "not found" not in res.text
    assert "localhost:11434" not in res.text


def test_error_body_no_internal_leak(client, key):
    """Verify error bodies don't expose traceback, host:port, or upstream body."""
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.post("/api/chat").mock(
            side_effect=httpx.ConnectError("Connection refused by localhost:11434")
        )
        res = client.post("/v1/chat", headers={"X-API-Key": key}, json=CHAT_BODY)
    assert res.status_code == 503
    assert "Traceback" not in res.text
    assert "localhost" not in res.text
    assert "11434" not in res.text
    # Response should have structured error body only
    d = res.json()["detail"]
    assert "error" in d
    assert "message" in d or "detail" in d
