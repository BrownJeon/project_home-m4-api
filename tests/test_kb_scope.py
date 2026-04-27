"""B-7 Phase 1.5 — KB 컬렉션 권한 분리.

키 발급 시 allowed_collections 로 scope 제한:
- ["*"]                              → 전체 허용 (default, 하위호환)
- ["news.*"]                         → news.* prefix 만
- ["news.*", "signals.tradinginvest"] → 다중 scope
- 미지정/빈 리스트                    → ["*"] 로 normalize (하위호환)

위반 시:
- /v1/kb/{coll}/* → 403
- /v1/analyze/* 의 kb_collections 안에 위반 항목 → 분석은 진행하되 kb_used 에 error=forbidden 표시
- /v1/kb/collections (목록) → 허용된 것만 노출
"""
import httpx
import pytest


# ---------- helpers ----------

@pytest.fixture
def admin_headers(admin_token):
    return {"X-Admin-Token": admin_token}


def _create_key(client, admin_headers, project: str, allowed: list[str] | None = None) -> str:
    body = {"project": project}
    if allowed is not None:
        body["allowed_collections"] = allowed
    r = client.post("/admin/keys", headers=admin_headers, json=body)
    assert r.status_code == 200, r.text
    return r.json()["key"]


def _create_collection(client, admin_headers, name: str):
    r = client.post("/v1/kb/collections", headers=admin_headers, json={"name": name})
    assert r.status_code == 200, r.text


# ---------- 발급·저장 검증 ----------

def test_create_key_with_scopes_persists(client, admin_headers):
    key = _create_key(client, admin_headers, "scoped", allowed=["news.*", "signals.tradinginvest"])
    # 리스트로 확인
    r = client.get("/admin/keys", headers=admin_headers)
    assert r.status_code == 200
    rec = next(k for k in r.json()["keys"] if key.startswith(k["key_preview"][:8]))
    assert rec["allowed_collections"] == ["news.*", "signals.tradinginvest"]


def test_create_key_without_scopes_defaults_to_wildcard(client, admin_headers):
    """기존 클라이언트 하위호환 — 미지정 시 ["*"] 자동 부여."""
    key = _create_key(client, admin_headers, "legacy", allowed=None)
    r = client.get("/admin/keys", headers=admin_headers)
    rec = next(k for k in r.json()["keys"] if key.startswith(k["key_preview"][:8]))
    assert rec["allowed_collections"] == ["*"]


# ---------- 라우트 권한 검증 ----------

def test_scoped_key_blocks_unauthorized_collection(client, admin_headers, respx_mock_embeddings):
    _create_collection(client, admin_headers, "news.macro")
    _create_collection(client, admin_headers, "signals.tradinginvest")

    n8n_key = _create_key(client, admin_headers, "n8n", allowed=["news.*"])

    # 허용: news.macro upsert OK
    r = client.post(
        "/v1/kb/news.macro/upsert",
        headers={"X-API-Key": n8n_key},
        json={"items": [{"text": "test"}]},
    )
    assert r.status_code == 200, r.text

    # 차단: signals.tradinginvest upsert → 403
    r = client.post(
        "/v1/kb/signals.tradinginvest/upsert",
        headers={"X-API-Key": n8n_key},
        json={"items": [{"text": "test"}]},
    )
    assert r.status_code == 403
    assert "not allowed" in r.json()["detail"]


def test_scoped_key_blocks_search_stats_delete(client, admin_headers, respx_mock_embeddings):
    _create_collection(client, admin_headers, "signals.tradinginvest")
    n8n_key = _create_key(client, admin_headers, "n8n2", allowed=["news.*"])

    # search → 403
    r = client.post(
        "/v1/kb/signals.tradinginvest/search",
        headers={"X-API-Key": n8n_key},
        json={"query": "x", "top_k": 1},
    )
    assert r.status_code == 403

    # stats → 403
    r = client.get(
        "/v1/kb/signals.tradinginvest/stats",
        headers={"X-API-Key": n8n_key},
    )
    assert r.status_code == 403

    # delete item → 403
    r = client.delete(
        "/v1/kb/signals.tradinginvest/items/some-id",
        headers={"X-API-Key": n8n_key},
    )
    assert r.status_code == 403


def test_wildcard_scope_allows_everything(client, admin_headers, respx_mock_embeddings):
    _create_collection(client, admin_headers, "news.macro")
    _create_collection(client, admin_headers, "signals.tradinginvest")

    legacy_key = _create_key(client, admin_headers, "legacy2", allowed=None)  # → ["*"]

    for coll in ("news.macro", "signals.tradinginvest"):
        r = client.post(
            f"/v1/kb/{coll}/upsert",
            headers={"X-API-Key": legacy_key},
            json={"items": [{"text": "x"}]},
        )
        assert r.status_code == 200, r.text


def test_exact_match_scope(client, admin_headers, respx_mock_embeddings):
    _create_collection(client, admin_headers, "signals.tradinginvest")
    _create_collection(client, admin_headers, "signals.stockinvest")

    key = _create_key(client, admin_headers, "trading-only", allowed=["signals.tradinginvest"])

    # exact match → OK
    r = client.post(
        "/v1/kb/signals.tradinginvest/upsert",
        headers={"X-API-Key": key},
        json={"items": [{"text": "x"}]},
    )
    assert r.status_code == 200

    # 다른 exact → 403
    r = client.post(
        "/v1/kb/signals.stockinvest/upsert",
        headers={"X-API-Key": key},
        json={"items": [{"text": "x"}]},
    )
    assert r.status_code == 403


# ---------- 컬렉션 목록 노출 ----------

def test_list_collections_filters_by_scope(client, admin_headers, respx_mock_embeddings):
    _create_collection(client, admin_headers, "news.macro")
    _create_collection(client, admin_headers, "news.us_market")
    _create_collection(client, admin_headers, "signals.tradinginvest")

    n8n_key = _create_key(client, admin_headers, "n8n3", allowed=["news.*"])

    r = client.get("/v1/kb/collections", headers={"X-API-Key": n8n_key})
    assert r.status_code == 200
    names = {c["name"] for c in r.json()["collections"]}
    assert names == {"news.macro", "news.us_market"}
    assert "signals.tradinginvest" not in names


# ---------- analyze 라우트의 scope 격리 ----------

def test_analyze_skips_forbidden_kb_collection(client, admin_headers, respx_mock_embeddings):
    """kb_collections 안에 scope 위반 항목 있어도 분석 진행. used 에 error 표시."""
    _create_collection(client, admin_headers, "news.macro")
    _create_collection(client, admin_headers, "signals.tradinginvest")

    n8n_key = _create_key(client, admin_headers, "n8n4", allowed=["news.*"])

    # ollama chat mock — analyze 라우트가 LLM 호출을 하므로
    respx_mock_embeddings.post("/api/chat").mock(
        return_value=httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": '{"decision":"skip","confidence":50,"reasoning":"x","warnings":[]}'},
                "total_duration": 1_000_000,
            },
        )
    )

    r = client.post(
        "/v1/analyze/trading-signal",
        headers={"X-API-Key": n8n_key},
        json={
            "symbol": "BTC", "side": "buy", "strategy": "rsi",
            "price": "1", "indicators": "x",
            "kb_collections": ["news.macro", "signals.tradinginvest"],
        },
    )
    assert r.status_code == 200
    used = r.json()["kb_used"]
    by_coll = {u["collection"]: u for u in used}
    assert "error" not in by_coll["news.macro"]
    assert by_coll["signals.tradinginvest"].get("error") == "forbidden"
