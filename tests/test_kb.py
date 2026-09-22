"""Knowledge Base 라우트 — Qdrant in-memory + 임베딩 mock 으로 격리.

검증 범위:
- collection 생성/리스트/삭제 사이클 + admin 권한
- 컬렉션 중복 생성 → 409
- upsert + search 사이클 (결정적 임베딩이라 동일 텍스트는 동일 ID)
- 존재하지 않는 컬렉션 호출 → 404
- search 결과 캐시 (RESPONSE_CACHE_TTL > 0 일 때)
- 빈 컬렉션 검색 → 빈 hits + 200
- task-005 삭제 정합성: Qdrant 삭제 실패 시 메타 보존 + 502, 고아 force 삭제, 생성 시 고아 감지
"""
import asyncio

import pytest

from app.config import get_settings


def _create_signals(client, admin_token):
    """공통 헬퍼 — signals.test 컬렉션 생성."""
    return client.post(
        "/v1/kb/collections",
        headers={"X-Admin-Token": admin_token},
        json={"name": "signals.test"},
    )


def test_create_collection_admin_required(client, respx_mock_embeddings):
    """admin 토큰 없이 컬렉션 생성 → 403."""
    r = client.post("/v1/kb/collections", json={"name": "signals.test"})
    assert r.status_code == 403


def test_create_collection_cycle(client, admin_token, respx_mock_embeddings):
    r = _create_signals(client, admin_token)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "signals.test"
    assert body["model"] == "bge-m3"
    assert body["dim"] == 4  # mock 임베딩이 4차원
    assert "created_at" in body


def test_create_duplicate_collection_409(client, admin_token, respx_mock_embeddings):
    r1 = _create_signals(client, admin_token)
    assert r1.status_code == 200
    r2 = _create_signals(client, admin_token)
    assert r2.status_code == 409
    assert "already exists" in r2.json()["detail"]


def test_list_collections(client, admin_token, issued_key, respx_mock_embeddings):
    _create_signals(client, admin_token)
    r = client.get("/v1/kb/collections", headers={"X-API-Key": issued_key["key"]})
    assert r.status_code == 200
    names = [c["name"] for c in r.json()["collections"]]
    assert "signals.test" in names


def test_delete_collection(client, admin_token, respx_mock_embeddings):
    _create_signals(client, admin_token)
    r = client.delete(
        "/v1/kb/collections/signals.test",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["deleted"] == "signals.test"
    # task-005: 무엇을 지웠는지 응답에 담긴다
    assert body["deleted_qdrant"] is True
    assert body["deleted_meta"] is True
    # 재삭제 → 404
    r2 = client.delete(
        "/v1/kb/collections/signals.test",
        headers={"X-Admin-Token": admin_token},
    )
    assert r2.status_code == 404
    # 정상 삭제 후에는 동일 이름 재생성이 가능해야 한다 (고아 없음)
    again = _create_signals(client, admin_token)
    assert again.status_code == 200, again.text


def test_upsert_and_search_cycle(client, admin_token, issued_key, respx_mock_embeddings):
    _create_signals(client, admin_token)
    headers = {"X-API-Key": issued_key["key"]}

    # upsert 3건
    r = client.post(
        "/v1/kb/signals.test/upsert",
        headers=headers,
        json={"items": [
            {"text": "BTC 매수 RSI=30", "metadata": {"symbol": "BTC", "pnl": 0.02}},
            {"text": "ETH 매도 MA cross", "metadata": {"symbol": "ETH"}},
            {"text": "AAPL 분기 어닝 서프라이즈", "metadata": {"symbol": "AAPL"}},
        ]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["upserted"] == 3
    assert len(r.json()["ids"]) == 3

    # search — 입력 텍스트가 첫 항목과 동일하면 그 항목이 hits[0]
    r = client.post(
        "/v1/kb/signals.test/search",
        headers=headers,
        json={"query": "BTC 매수 RSI=30", "top_k": 3},
    )
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert len(hits) == 3
    # 결정적 mock 임베딩이라 동일 텍스트 = 동일 벡터 → 자기 자신이 1순위
    assert hits[0]["text"] == "BTC 매수 RSI=30"
    assert hits[0]["score"] >= hits[1]["score"]
    # 서버가 ingested_at을 자동 주입했는지 검증 (UTC ISO8601)
    from datetime import datetime
    for hit in hits:
        assert "ingested_at" in hit["metadata"], f"server must inject ingested_at: {hit['metadata']}"
        datetime.fromisoformat(hit["metadata"]["ingested_at"].replace("Z", "+00:00"))


def test_upsert_preserves_client_ingested_at(client, admin_token, issued_key, respx_mock_embeddings):
    """클라이언트가 ingested_at을 명시한 경우 서버는 덮어쓰지 않는다 (백필 시나리오)."""
    _create_signals(client, admin_token)
    headers = {"X-API-Key": issued_key["key"]}
    explicit = "2026-01-01T00:00:00+00:00"
    r = client.post(
        "/v1/kb/signals.test/upsert",
        headers=headers,
        json={"items": [{"text": "백필 항목", "metadata": {"ingested_at": explicit, "source": "backfill"}}]},
    )
    assert r.status_code == 200, r.text

    r = client.post(
        "/v1/kb/signals.test/search",
        headers=headers,
        json={"query": "백필 항목", "top_k": 1},
    )
    assert r.status_code == 200
    hit = r.json()["hits"][0]
    assert hit["metadata"]["ingested_at"] == explicit
    assert hit["metadata"]["source"] == "backfill"


def test_upsert_to_unknown_collection_404(client, issued_key, respx_mock_embeddings):
    r = client.post(
        "/v1/kb/does-not-exist/upsert",
        headers={"X-API-Key": issued_key["key"]},
        json={"items": [{"text": "x"}]},
    )
    assert r.status_code == 404


def test_search_empty_collection_returns_empty(client, admin_token, issued_key, respx_mock_embeddings):
    _create_signals(client, admin_token)
    r = client.post(
        "/v1/kb/signals.test/search",
        headers={"X-API-Key": issued_key["key"]},
        json={"query": "anything"},
    )
    assert r.status_code == 200
    assert r.json()["hits"] == []


def test_search_uses_response_cache(client, admin_token, issued_key, respx_mock_embeddings, monkeypatch):
    """RESPONSE_CACHE_TTL>0 → 동일 search 두 번째 호출은 cached:true."""
    monkeypatch.setenv("RESPONSE_CACHE_TTL", "60")
    get_settings.cache_clear()

    _create_signals(client, admin_token)
    headers = {"X-API-Key": issued_key["key"]}
    client.post(
        "/v1/kb/signals.test/upsert",
        headers=headers,
        json={"items": [{"text": "BTC"}]},
    )

    body = {"query": "BTC", "top_k": 1}
    r1 = client.post("/v1/kb/signals.test/search", headers=headers, json=body)
    r2 = client.post("/v1/kb/signals.test/search", headers=headers, json=body)
    assert r1.status_code == 200 and r2.status_code == 200
    assert "cached" not in r1.json()
    assert r2.json().get("cached") is True


def test_collection_stats(client, admin_token, issued_key, respx_mock_embeddings):
    _create_signals(client, admin_token)
    headers = {"X-API-Key": issued_key["key"]}
    client.post(
        "/v1/kb/signals.test/upsert",
        headers=headers,
        json={"items": [{"text": "a"}, {"text": "b"}]},
    )
    r = client.get("/v1/kb/signals.test/stats", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "signals.test"
    assert body["dim"] == 4
    assert body["model"] == "bge-m3"
    # points_count 는 Qdrant 구현에 따라 None 가능 — 존재만 확인
    assert "points_count" in body


def test_delete_item(client, admin_token, issued_key, respx_mock_embeddings):
    _create_signals(client, admin_token)
    headers = {"X-API-Key": issued_key["key"]}
    up = client.post(
        "/v1/kb/signals.test/upsert",
        headers=headers,
        json={"items": [{"text": "삭제대상"}]},
    )
    pid = up.json()["ids"][0]
    r = client.delete(f"/v1/kb/signals.test/items/{pid}", headers=headers)
    assert r.status_code == 200
    assert r.json()["deleted"] == pid


def test_news_collections_supported(client, admin_token, issued_key, respx_mock_embeddings):
    """B-8 — news.macro / news.us_market / news.kr_market 컬렉션 지원 확인.

    별도 라우트 없이 기존 KB 라우트가 컬렉션 명을 그대로 받음. 명명 규약만 검증.
    실제 라우팅·chunking 은 n8n 워크플로우 (docs/n8n-pipelines.md) 책임.
    """
    headers_admin = {"X-Admin-Token": admin_token}
    headers_key = {"X-API-Key": issued_key["key"]}

    for coll in ["news.macro", "news.us_market", "news.kr_market"]:
        # 컬렉션 생성
        r = client.post(
            "/v1/kb/collections", headers=headers_admin,
            json={"name": coll},
        )
        assert r.status_code == 200, r.text
        assert r.json()["name"] == coll
        assert r.json()["model"] == "bge-m3"

        # 섹션 단위 chunking 흉내 — H2 헤더 + 본문
        r = client.post(
            f"/v1/kb/{coll}/upsert", headers=headers_key,
            json={"items": [
                {
                    "text": f"## 테스트 섹션\n{coll} 컬렉션 검증용 본문",
                    "metadata": {
                        "notion_page_id": "page-xyz",
                        "section_title": "테스트 섹션",
                        "date": "2026-04-26",
                        "region": coll.split(".")[1] if "." in coll else "global",
                    },
                },
            ]},
        )
        assert r.status_code == 200
        assert r.json()["upserted"] == 1

        # 검색 sanity — metadata 보존
        r = client.post(
            f"/v1/kb/{coll}/search", headers=headers_key,
            json={"query": "테스트 섹션 검증", "top_k": 1},
        )
        assert r.status_code == 200
        hit = r.json()["hits"][0]
        assert hit["metadata"]["notion_page_id"] == "page-xyz"
        assert hit["metadata"]["section_title"] == "테스트 섹션"


# ── task-005: 삭제 정합성 · 고아 컬렉션 ────────────────────────────────────

def _drop_meta(fake_redis, name: str) -> None:
    """Redis 메타만 지워 '고아 컬렉션'(Qdrant 에만 남은 상태)을 재현한다.

    task-005 실측 상황: 메타는 없고 Qdrant 컬렉션은 살아 있어 생성은 409, upsert 는 404.
    """
    async def _run():
        await fake_redis.delete(f"kbcoll:{name}")
        await fake_redis.srem("kbindex", name)

    asyncio.get_event_loop().run_until_complete(_run())


def _qdrant_has(qdrant_client, name: str) -> bool:
    return asyncio.get_event_loop().run_until_complete(
        qdrant_client.collection_exists(collection_name=name)
    )


def test_delete_collection_qdrant_failure_keeps_meta(
    client, admin_token, issued_key, respx_mock_embeddings, qdrant_inmemory, monkeypatch
):
    """Qdrant 삭제 실패 → 502 + 메타 보존. 삼키면 고아 컬렉션이 생긴다."""
    _create_signals(client, admin_token)

    async def _boom(*args, **kwargs):
        raise RuntimeError("delete failed at http://internal-qdrant-host:6333/collections")

    original_delete = qdrant_inmemory.delete_collection
    monkeypatch.setattr(qdrant_inmemory, "delete_collection", _boom)

    r = client.delete(
        "/v1/kb/collections/signals.test",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 502, r.text
    detail = r.json()["detail"]
    assert "qdrant delete_collection failed" in detail
    # 내부 호스트 URL·업스트림 본문 비노출 (task-002 R2)
    assert "internal-qdrant-host" not in detail and "6333" not in detail

    # 메타가 남아 있어야 재시도로 복구 가능하다
    headers = {"X-API-Key": issued_key["key"]}
    assert client.get("/v1/kb/signals.test/stats", headers=headers).status_code == 200
    listing = client.get("/v1/kb/collections", headers=headers)
    assert "signals.test" in [c["name"] for c in listing.json()["collections"]]

    # 재삭제(정상 경로) 하면 깨끗이 지워진다.
    # monkeypatch.undo() 는 conftest 의 fake_redis 패치까지 되돌리므로 원본만 되돌린다.
    monkeypatch.setattr(qdrant_inmemory, "delete_collection", original_delete)
    r2 = client.delete(
        "/v1/kb/collections/signals.test",
        headers={"X-Admin-Token": admin_token},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["deleted_qdrant"] is True
    assert r2.json()["deleted_meta"] is True


@pytest.mark.parametrize("force_value", ["true", "1"])
def test_force_delete_orphan_collection(
    client, admin_token, respx_mock_embeddings, fake_redis, qdrant_inmemory, force_value
):
    """메타 없음 + Qdrant 있음 → force 삭제로 정리되고 재생성이 열린다."""
    _create_signals(client, admin_token)
    _drop_meta(fake_redis, "signals.test")

    # force 없으면 기존 동작 유지 → 404
    r = client.delete(
        "/v1/kb/collections/signals.test",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 404
    assert _qdrant_has(qdrant_inmemory, "signals.test") is True

    r = client.delete(
        f"/v1/kb/collections/signals.test?force={force_value}",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["deleted_qdrant"] is True
    assert body["deleted_meta"] is False
    assert _qdrant_has(qdrant_inmemory, "signals.test") is False

    # 정리 후 재생성 가능
    again = _create_signals(client, admin_token)
    assert again.status_code == 200, again.text
    assert again.json()["dim"] == 4


def test_force_delete_admin_required(client, admin_token, respx_mock_embeddings, fake_redis):
    """force 삭제도 admin 전용 — api-key 로는 불가."""
    _create_signals(client, admin_token)
    _drop_meta(fake_redis, "signals.test")
    r = client.delete("/v1/kb/collections/signals.test?force=true")
    assert r.status_code == 403


def test_force_delete_nothing_to_delete_404(client, admin_token):
    """메타도 Qdrant 컬렉션도 없으면 force 여도 404."""
    r = client.delete(
        "/v1/kb/collections/does.not.exist?force=true",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 404


def test_delete_collection_missing_in_qdrant_cleans_meta(
    client, admin_token, respx_mock_embeddings, fake_redis, qdrant_inmemory
):
    """역방향 고아(메타만 남음) → Qdrant 에 없어도 메타는 정리된다."""
    _create_signals(client, admin_token)
    asyncio.get_event_loop().run_until_complete(
        qdrant_inmemory.delete_collection(collection_name="signals.test")
    )
    r = client.delete(
        "/v1/kb/collections/signals.test",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200, r.text
    assert r.json()["deleted_qdrant"] is False
    assert r.json()["deleted_meta"] is True


def test_create_collection_orphan_gives_actionable_409(
    client, admin_token, respx_mock_embeddings, fake_redis
):
    """메타 없음 + Qdrant 있음에서 생성 → 조치 가능한 409, Ollama 호출 없음."""
    _create_signals(client, admin_token)
    _drop_meta(fake_redis, "signals.test")

    calls_before = respx_mock_embeddings.calls.call_count
    r = _create_signals(client, admin_token)
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert "without metadata" in detail
    assert "force=true" in detail
    # dim 측정용 임베딩 호출이 검사 전에 일어나면 안 된다
    assert respx_mock_embeddings.calls.call_count == calls_before


def test_create_collection_qdrant_failure_leaves_no_meta(
    client, admin_token, issued_key, respx_mock_embeddings, qdrant_inmemory, monkeypatch
):
    """Qdrant 생성 실패 → 502 + 메타 미생성(역방향 고아 방지), 메시지에 내부 URL 없음."""
    async def _boom(*args, **kwargs):
        raise RuntimeError("create failed at http://internal-qdrant-host:6333/collections")

    monkeypatch.setattr(qdrant_inmemory, "create_collection", _boom)
    r = _create_signals(client, admin_token)
    assert r.status_code == 502, r.text
    detail = r.json()["detail"]
    assert "qdrant create_collection failed" in detail
    assert "internal-qdrant-host" not in detail

    listing = client.get("/v1/kb/collections", headers={"X-API-Key": issued_key["key"]})
    assert listing.json()["collections"] == []
