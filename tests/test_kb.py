"""Knowledge Base 라우트 — Qdrant in-memory + 임베딩 mock 으로 격리.

검증 범위:
- collection 생성/리스트/삭제 사이클 + admin 권한
- 컬렉션 중복 생성 → 409
- upsert + search 사이클 (결정적 임베딩이라 동일 텍스트는 동일 ID)
- 존재하지 않는 컬렉션 호출 → 404
- search 결과 캐시 (RESPONSE_CACHE_TTL > 0 일 때)
- 빈 컬렉션 검색 → 빈 hits + 200
"""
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
    assert r.json()["deleted"] == "signals.test"
    # 재삭제 → 404
    r2 = client.delete(
        "/v1/kb/collections/signals.test",
        headers={"X-Admin-Token": admin_token},
    )
    assert r2.status_code == 404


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
