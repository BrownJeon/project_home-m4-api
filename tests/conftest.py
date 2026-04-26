"""공통 픽스처: fakeredis로 Redis 격리, ADMIN_TOKEN 주입, get_settings 캐시 초기화."""
from __future__ import annotations

import os

import fakeredis.aioredis
import httpx
import pytest
import respx
from fastapi.testclient import TestClient

# 모듈 import 전에 환경 변수 주입 (lru_cache된 settings에 반영되도록)
os.environ.setdefault("ADMIN_TOKEN", "test-admin-token-deadbeef")
os.environ.setdefault("DEFAULT_RATE_LIMIT_PER_MIN", "60")
os.environ.setdefault("DEFAULT_RATE_LIMIT_PER_DAY", "10000")

from qdrant_client import AsyncQdrantClient  # noqa: E402

from app import kb, store  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.main import app as fastapi_app  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    """각 테스트마다 settings lru_cache 초기화 — env 변경이 즉시 반영되도록."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
async def fake_redis(monkeypatch):
    """app.store.get_redis() 가 fakeredis 인스턴스를 반환하도록 교체.
    각 테스트마다 새 인스턴스 → 키 충돌 없음.
    """
    fake = fakeredis.aioredis.FakeRedis(decode_responses=True)
    # store 모듈의 전역 풀을 fake로 강제 교체
    monkeypatch.setattr(store, "_pool", fake)
    yield fake
    await fake.aclose()
    monkeypatch.setattr(store, "_pool", None)


@pytest.fixture(autouse=True)
async def qdrant_inmemory(monkeypatch):
    """app.kb.get_qdrant() 가 in-memory Qdrant 인스턴스를 반환하도록 교체.
    qdrant-client 자체가 location=':memory:' 모드 지원 → docker 없이 단위 테스트 가능.
    """
    client = AsyncQdrantClient(location=":memory:")
    monkeypatch.setattr(kb, "_qdrant", client)
    yield client
    await client.close()
    monkeypatch.setattr(kb, "_qdrant", None)


@pytest.fixture
def client():
    """FastAPI TestClient — 라우트 통합 테스트용."""
    with TestClient(fastapi_app) as c:
        yield c


@pytest.fixture
def admin_token() -> str:
    return os.environ["ADMIN_TOKEN"]


@pytest.fixture
async def issued_key(client, admin_token) -> dict:
    """테스트용 API key 발급 — 다양한 인증 테스트에서 재사용."""
    r = client.post(
        "/admin/keys",
        headers={"X-Admin-Token": admin_token},
        json={"project": "pytest"},
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def respx_mock_ollama():
    """Ollama HTTP 엔드포인트 mock.

    /api/embeddings → 길이 3 벡터
    /api/chat       → 고정 한국어 텍스트 (분석 라우트 테스트는 별도 fixture 사용)
    /api/generate   → 고정 텍스트
    /api/tags       → 빈 모델 목록
    """
    base = "http://localhost:11434"
    with respx.mock(base_url=base, assert_all_called=False) as router:
        router.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.1, 0.2, 0.3]})
        )
        router.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "message": {"role": "assistant", "content": "ok"},
                    "eval_count": 5,
                    "total_duration": 123_000_000,
                },
            )
        )
        router.post("/api/generate").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "response": "ok",
                    "eval_count": 5,
                    "total_duration": 100_000_000,
                },
            )
        )
        router.get("/api/tags").mock(
            return_value=httpx.Response(200, json={"models": []})
        )
        yield router


@pytest.fixture
def respx_mock_embeddings():
    """KB 테스트 전용 — 결정적 임베딩 mock.

    동일 텍스트는 동일 4차원 벡터를 반환 (실제 임베딩 모델은 768D지만 테스트 단순화).
    텍스트 hash로 시드해 텍스트 다르면 벡터 다름. 검색 의미 검증은 Qdrant in-memory가 책임지므로
    여기서는 dim 일관성만 보장.
    """
    import hashlib

    def _vec(text: str) -> list[float]:
        h = hashlib.sha256(text.encode("utf-8")).digest()
        # 첫 4바이트씩 → float
        return [b / 255.0 for b in h[:4]]

    base = "http://localhost:11434"
    with respx.mock(base_url=base, assert_all_called=False) as router:
        def _handler(request: httpx.Request) -> httpx.Response:
            import json
            payload = json.loads(request.content)
            text = payload.get("prompt", "")
            return httpx.Response(200, json={"embedding": _vec(text)})

        router.post("/api/embeddings").mock(side_effect=_handler)
        yield router
