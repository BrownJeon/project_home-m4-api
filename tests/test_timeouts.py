"""task-002 R1 & R3 — Timeout layering, header override, and non-blocking verification."""
import inspect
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

from app import kb, ollama_client, store  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402
from app.routes.finetune import _ollama_delete_model  # noqa: E402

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
EMBED_BODY = {"text": "hello"}


# ====================================================================== R1 — Per-Operation Timeouts


def _captured_read_timeout(request: httpx.Request) -> float:
    """Extract the read timeout value from a captured httpx.Request."""
    return request.extensions["timeout"]["read"]


def test_per_operation_read_timeouts_differ(client, key):
    """Verify list_models, embeddings, chat, generate use different read timeouts."""
    seen: dict[str, float] = {}

    def cap(name, response):
        def _h(request):
            seen[name] = _captured_read_timeout(request)
            return response

        return _h

    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.get("/api/tags").mock(
            side_effect=cap("tags", httpx.Response(200, json={"models": []}))
        )
        r.post("/api/embeddings").mock(
            side_effect=cap("embed", httpx.Response(200, json={"embedding": [0.1]}))
        )
        r.post("/api/chat").mock(
            side_effect=cap(
                "chat", httpx.Response(200, json={"message": {"content": "ok"}})
            )
        )
        r.post("/api/generate").mock(
            side_effect=cap(
                "generate", httpx.Response(200, json={"response": "ok"})
            )
        )
        client.get("/v1/models")
        client.post("/v1/embed", headers={"X-API-Key": key}, json=EMBED_BODY)
        client.post("/v1/chat", headers={"X-API-Key": key}, json=CHAT_BODY)
        client.post("/v1/generate", headers={"X-API-Key": key}, json=GEN_BODY)

    # Verify all operations use their designated timeout values
    assert seen == {"tags": 15.0, "embed": 60.0, "chat": 600.0, "generate": 600.0}


def test_delete_model_uses_admin_timeout():
    """Verify delete_model operation uses OLLAMA_READ_TIMEOUT_ADMIN (30s)."""
    seen = {}

    def _h(request):
        seen["read"] = _captured_read_timeout(request)
        return httpx.Response(200)

    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.delete("/api/delete").mock(side_effect=_h)
        import asyncio
        asyncio.run(ollama_client.delete_model("m"))
    assert seen["read"] == 30.0


# ====================================================================== X-LLM-Read-Timeout Header


@pytest.mark.parametrize(
    "header,expected",
    [
        (None, 600.0),  # Backward compat: no header = server default
        ("120", 120.0),  # Normal reflection
        ("120.5", 120.5),  # Float values
        ("5000", 900.0),  # Clamp to LLM_READ_TIMEOUT_MAX
        ("0", 1.0),  # Clamp to lower bound
        ("-5", 1.0),  # Negative → lower bound
    ],
)
def test_header_budget_and_clamp(client, key, header, expected):
    """Verify X-LLM-Read-Timeout header is applied and clamped correctly."""
    seen = {}

    def _h(request):
        seen["read"] = _captured_read_timeout(request)
        return httpx.Response(200, json={"message": {"content": "ok"}})

    headers = {"X-API-Key": key}
    if header is not None:
        headers["X-LLM-Read-Timeout"] = header
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.post("/api/chat").mock(side_effect=_h)
        res = client.post("/v1/chat", headers=headers, json=CHAT_BODY)
    assert res.status_code == 200, res.text
    assert seen["read"] == expected


@pytest.mark.parametrize("bad", ["abc", "", "  ", "nan", "inf", "10s", "1,5"])
def test_unparseable_header_rejected_400(client, key, bad):
    """Unparseable X-LLM-Read-Timeout values should return 400 invalid_read_timeout."""
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        route = r.post("/api/chat").mock(
            return_value=httpx.Response(200, json={"message": {"content": "ok"}})
        )
        res = client.post(
            "/v1/chat",
            headers={"X-API-Key": key, "X-LLM-Read-Timeout": bad},
            json=CHAT_BODY,
        )
        # Rejected requests should not reach upstream
        assert (
            not route.called
        ), f"Rejected request with header '{bad}' reached upstream"
    assert res.status_code == 400, (bad, res.text)
    assert res.json()["detail"]["error"] == "invalid_read_timeout"


@pytest.mark.parametrize(
    "route,body",
    [
        ("/v1/generate", {"prompt": "hi"}),
        ("/v1/analyze/trading-signal", {
            "symbol": "AAPL",
            "side": "buy",
            "strategy": "s",
            "price": "1",
            "indicators": "i",
        }),
        ("/v1/analyze/news-sentiment", {"title": "t", "body": "b"}),
    ],
)
def test_header_applies_to_all_llm_generation_routes(client, key, route, body):
    """X-LLM-Read-Timeout header should apply to all generation routes."""
    seen = {}

    def _h(request):
        seen["read"] = _captured_read_timeout(request)
        return httpx.Response(
            200, json={"message": {"content": '{"a":1}'}, "response": '{"a":1}'}
        )

    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.post("/api/chat").mock(side_effect=_h)
        r.post("/api/generate").mock(side_effect=_h)
        res = client.post(
            route,
            headers={"X-API-Key": key, "X-LLM-Read-Timeout": "77"},
            json=body,
        )
    assert res.status_code == 200, res.text
    assert seen["read"] == 77.0


def test_embed_ignores_client_budget(client, key):
    """Verify /v1/embed intentionally ignores X-LLM-Read-Timeout header."""
    seen = {}

    def _h(request):
        seen["read"] = _captured_read_timeout(request)
        return httpx.Response(200, json={"embedding": [0.1]})

    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.post("/api/embeddings").mock(side_effect=_h)
        client.post(
            "/v1/embed",
            headers={"X-API-Key": key, "X-LLM-Read-Timeout": "900"},
            json=EMBED_BODY,
        )
    # Should use server default (60) not client budget (900)
    assert seen["read"] == 60.0


def test_models_ignores_client_budget(client):
    """Verify /v1/models intentionally ignores X-LLM-Read-Timeout header."""
    seen = {}

    def _h(request):
        seen["read"] = _captured_read_timeout(request)
        return httpx.Response(200, json={"models": []})

    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.get("/api/tags").mock(side_effect=_h)
        client.get("/v1/models", headers={"X-LLM-Read-Timeout": "900"})
    # Should use server default (15) not client budget (900)
    assert seen["read"] == 15.0


# ====================================================================== R3 #1 — Non-blocking


def test_ollama_delete_model_is_async():
    """Verify _ollama_delete_model is async (not blocking event loop)."""
    assert inspect.iscoroutinefunction(_ollama_delete_model)


async def test_delete_model_graceful_contract():
    """Verify delete_model maintains graceful (bool, msg) return contract."""
    # ReadTimeout case
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.delete("/api/delete").mock(side_effect=httpx.ReadTimeout("t"))
        ok, err = await _ollama_delete_model("adapter-x")
    assert ok is False and err

    # 404 case (model already gone)
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.delete("/api/delete").mock(return_value=httpx.Response(404))
        ok, err = await _ollama_delete_model("adapter-x")
    assert ok is True and err is None

    # 500 case
    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.delete("/api/delete").mock(
            return_value=httpx.Response(500, text="boom")
        )
        ok, err = await _ollama_delete_model("adapter-x")
    assert ok is False and "500" in err


# ====================================================================== Clamp Bounds


@pytest.mark.parametrize(
    "value,expected",
    [
        (-1e9, 1.0),
        (0, 1.0),
        (1, 1.0),
        (899.9, 899.9),
        (900, 900.0),
        (1e9, 900.0),
    ],
)
def test_clamp_bounds(value, expected):
    """Verify clamp_read_timeout enforces [1, 900] bounds."""
    assert ollama_client.clamp_read_timeout(value) == expected


def test_clamp_respects_env(monkeypatch):
    """Verify clamp_read_timeout respects LLM_READ_TIMEOUT_MAX env."""
    monkeypatch.setenv("LLM_READ_TIMEOUT_MAX", "100")
    get_settings.cache_clear()
    assert ollama_client.clamp_read_timeout(500) == 100.0
