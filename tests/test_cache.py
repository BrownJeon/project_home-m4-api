"""응답 캐시 — TTL=0 우회, TTL>0 적중, 다른 입력은 미적중.

embed 라우트만 캐시 적용 (결정적). chat/generate/analyze는 캐시 비대상이라 본 파일에서 다루지 않음.
"""
import httpx
import respx

from app import cache as cache_module
from app.config import get_settings


def _embed_call(client, key: str, text: str = "hello"):
    return client.post(
        "/v1/embed",
        headers={"X-API-Key": key},
        json={"text": text},
    )


def test_cache_disabled_by_default(client, issued_key, monkeypatch):
    """RESPONSE_CACHE_TTL=0 (기본) → ollama가 매번 호출되어야 함."""
    monkeypatch.setenv("RESPONSE_CACHE_TTL", "0")
    get_settings.cache_clear()
    assert cache_module.cache_enabled() is False

    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        route = m.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.1, 0.2, 0.3]})
        )
        r1 = _embed_call(client, issued_key["key"])
        r2 = _embed_call(client, issued_key["key"])

    assert r1.status_code == 200 and r2.status_code == 200
    assert route.call_count == 2  # 캐시 OFF — Ollama 매번 호출
    assert "cached" not in r1.json()
    assert "cached" not in r2.json()


def test_cache_hit_when_enabled(client, issued_key, monkeypatch):
    """TTL>0 + 동일 입력 → 두 번째 호출은 캐시 적중, ollama 호출 1회만."""
    monkeypatch.setenv("RESPONSE_CACHE_TTL", "60")
    get_settings.cache_clear()
    assert cache_module.cache_enabled() is True

    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        route = m.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.5, 0.5, 0.5]})
        )
        r1 = _embed_call(client, issued_key["key"], text="동일")
        r2 = _embed_call(client, issued_key["key"], text="동일")

    assert r1.status_code == 200 and r2.status_code == 200
    assert route.call_count == 1  # 두 번째는 캐시
    assert r1.json() == {"embedding": [0.5, 0.5, 0.5], "dim": 3}
    assert r2.json() == {"embedding": [0.5, 0.5, 0.5], "dim": 3, "cached": True}


def test_cache_miss_on_different_input(client, issued_key, monkeypatch):
    """입력이 다르면 키도 다름 → 모두 ollama 호출."""
    monkeypatch.setenv("RESPONSE_CACHE_TTL", "60")
    get_settings.cache_clear()

    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        route = m.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.0, 0.0, 0.0]})
        )
        r1 = _embed_call(client, issued_key["key"], text="A")
        r2 = _embed_call(client, issued_key["key"], text="B")

    assert r1.status_code == 200 and r2.status_code == 200
    assert route.call_count == 2  # 입력 다름 → 캐시 미적중


def test_make_cache_key_is_deterministic():
    """동일 (method, path, body) → 동일 키. 키 순서 무관."""
    k1 = cache_module.make_cache_key("POST", "/v1/embed", {"text": "x", "model": None})
    k2 = cache_module.make_cache_key("POST", "/v1/embed", {"model": None, "text": "x"})
    assert k1 == k2
    assert k1.startswith("cache:")
    # 다른 입력은 다른 키
    k3 = cache_module.make_cache_key("POST", "/v1/embed", {"text": "y"})
    assert k1 != k3
