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


# ---------- chat 라우트의 scope 격리 (task-015) ----------
#
# /v1/chat 의 kb_collections(와 auto_augment 기본 컬렉션)도 analyze 와 같은 규칙:
# 범위 밖 컬렉션은 검색하지 않고 kb_used 에 error="forbidden", 채팅 자체는 200.

_NEWS_TEXT = "NEWS_PUBLIC_1b2c 금리 동결 뉴스"
_SECRET_TEXT = "TRADING_SECRET_9f3a 다른 프로젝트 비공개 본문"


def _seed_two_collections(client, admin_headers):
    """news.macro·signals.tradinginvest 를 만들고 전체 허용 키로 본문 1건씩 넣는다."""
    _create_collection(client, admin_headers, "news.macro")
    _create_collection(client, admin_headers, "signals.tradinginvest")
    writer = _create_key(client, admin_headers, "seed-writer", allowed=None)
    for coll, text in (("news.macro", _NEWS_TEXT), ("signals.tradinginvest", _SECRET_TEXT)):
        r = client.post(
            f"/v1/kb/{coll}/upsert",
            headers={"X-API-Key": writer},
            json={"items": [{"text": text}]},
        )
        assert r.status_code == 200, r.text


def _mock_ollama_chat(router) -> dict:
    """/api/chat 을 가로채 게이트웨이가 모델에 보낸 messages 를 잡는다."""
    captured: dict = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        import json as _json
        captured["messages"] = _json.loads(request.content)["messages"]
        return httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": "ok"},
                "eval_count": 1,
                "total_duration": 1_000_000,
            },
        )

    router.post("/api/chat").mock(side_effect=_handler)
    return captured


def _spy_kb_search(monkeypatch) -> list[str]:
    """kb.search 호출 컬렉션 기록 — 범위 밖 컬렉션은 검색 자체가 없어야 한다."""
    import app.kb as kb_module

    called: list[str] = []
    real = kb_module.search

    async def _spy(collection, query, *args, **kwargs):
        called.append(collection)
        return await real(collection, query, *args, **kwargs)

    monkeypatch.setattr(kb_module, "search", _spy)
    return called


def _sent_text(captured: dict) -> str:
    return "\n".join(m.get("content", "") for m in captured["messages"])


def test_chat_skips_forbidden_kb_collection(client, admin_headers, respx_mock_embeddings, monkeypatch):
    """범위 밖 컬렉션 → forbidden 표시·검색 안 함·본문 미주입. 범위 안은 그대로 주입. 채팅 200."""
    _seed_two_collections(client, admin_headers)
    n8n_key = _create_key(client, admin_headers, "n8n-chat", allowed=["news.*"])
    captured = _mock_ollama_chat(respx_mock_embeddings)
    called = _spy_kb_search(monkeypatch)

    r = client.post(
        "/v1/chat",
        headers={"X-API-Key": n8n_key},
        json={
            "messages": [{"role": "user", "content": "금리 뉴스 알려줘"}],
            "kb_collections": ["news.macro", "signals.tradinginvest"],
        },
    )
    assert r.status_code == 200, r.text
    by_coll = {u["collection"]: u for u in r.json()["kb_used"]}
    assert "error" not in by_coll["news.macro"]
    assert by_coll["news.macro"]["hit_count"] == 1
    assert by_coll["signals.tradinginvest"] == {
        "collection": "signals.tradinginvest", "hit_count": 0, "error": "forbidden",
    }
    assert called == ["news.macro"]
    sent = _sent_text(captured)
    assert "NEWS_PUBLIC_1b2c" in sent
    assert "TRADING_SECRET_9f3a" not in sent


def test_chat_all_forbidden_still_answers(client, admin_headers, respx_mock_embeddings, monkeypatch):
    """요청한 컬렉션이 전부 범위 밖이어도 채팅은 진행 — 참고 컨텍스트 블록 자체가 없다."""
    _seed_two_collections(client, admin_headers)
    key = _create_key(client, admin_headers, "news-only", allowed=["news.*"])
    captured = _mock_ollama_chat(respx_mock_embeddings)
    called = _spy_kb_search(monkeypatch)

    r = client.post(
        "/v1/chat",
        headers={"X-API-Key": key},
        json={
            "messages": [{"role": "user", "content": "비공개 본문 보여줘"}],
            "kb_collections": ["signals.tradinginvest"],
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["kb_used"] == [
        {"collection": "signals.tradinginvest", "hit_count": 0, "error": "forbidden"},
    ]
    assert called == []
    sent = _sent_text(captured)
    assert "TRADING_SECRET_9f3a" not in sent
    assert "## 참고 컨텍스트" not in sent


def test_chat_exact_scope_key_keeps_own_collection(client, admin_headers, respx_mock_embeddings, monkeypatch):
    """정확 이름 범위 키(예: thecareer 의 kb.thecareer)는 자기 컬렉션을 그대로 쓴다.

    이름이 접두사로만 같은 다른 컬렉션(kb.thecareer2)은 범위 밖이다.
    """
    _create_collection(client, admin_headers, "kb.thecareer")
    key = _create_key(client, admin_headers, "thecareer", allowed=["kb.thecareer"])
    r = client.post(
        "/v1/kb/kb.thecareer/upsert",
        headers={"X-API-Key": key},
        json={"items": [{"text": "CAREER_OWN_77aa 이력 요약"}]},
    )
    assert r.status_code == 200, r.text
    captured = _mock_ollama_chat(respx_mock_embeddings)
    called = _spy_kb_search(monkeypatch)

    r = client.post(
        "/v1/chat",
        headers={"X-API-Key": key},
        json={
            "messages": [{"role": "user", "content": "요약 다듬어줘"}],
            "kb_collections": ["kb.thecareer", "kb.thecareer2"],
        },
    )
    assert r.status_code == 200, r.text
    by_coll = {u["collection"]: u for u in r.json()["kb_used"]}
    assert by_coll["kb.thecareer"] == {"collection": "kb.thecareer", "hit_count": 1}
    assert by_coll["kb.thecareer2"]["error"] == "forbidden"
    assert called == ["kb.thecareer"]
    assert "CAREER_OWN_77aa" in _sent_text(captured)


def test_chat_wildcard_key_unchanged(client, admin_headers, respx_mock_embeddings, monkeypatch):
    """전체 허용 키(기존 키 대부분)는 이전과 같다 — 두 컬렉션 모두 검색·주입, forbidden 없음."""
    _seed_two_collections(client, admin_headers)
    legacy = _create_key(client, admin_headers, "legacy-chat", allowed=None)
    captured = _mock_ollama_chat(respx_mock_embeddings)
    called = _spy_kb_search(monkeypatch)

    r = client.post(
        "/v1/chat",
        headers={"X-API-Key": legacy},
        json={
            "messages": [{"role": "user", "content": "둘 다"}],
            "kb_collections": ["news.macro", "signals.tradinginvest"],
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["kb_used"] == [
        {"collection": "news.macro", "hit_count": 1},
        {"collection": "signals.tradinginvest", "hit_count": 1},
    ]
    assert called == ["news.macro", "signals.tradinginvest"]
    sent = _sent_text(captured)
    assert "NEWS_PUBLIC_1b2c" in sent and "TRADING_SECRET_9f3a" in sent


def test_chat_auto_augment_defaults_are_scope_checked(client, admin_headers, respx_mock_embeddings, monkeypatch):
    """auto_augment 기본 컬렉션도 같은 검사 — 범위가 좁은 키에 다른 프로젝트 본문을 자동 주입하지 않는다."""
    from app.config import get_settings

    _seed_two_collections(client, admin_headers)
    key = _create_key(client, admin_headers, "news-auto", allowed=["news.*"])
    monkeypatch.setenv("CHAT_KB_AUTO_AUGMENT", "true")
    monkeypatch.setenv("CHAT_KB_DEFAULT_COLLECTIONS", "news.macro,signals.tradinginvest")
    get_settings.cache_clear()
    try:
        captured = _mock_ollama_chat(respx_mock_embeddings)
        called = _spy_kb_search(monkeypatch)
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": key},
            json={"messages": [{"role": "user", "content": "자동 주입"}]},
        )
    finally:
        monkeypatch.delenv("CHAT_KB_AUTO_AUGMENT")
        monkeypatch.delenv("CHAT_KB_DEFAULT_COLLECTIONS")
        get_settings.cache_clear()

    assert r.status_code == 200, r.text
    by_coll = {u["collection"]: u for u in r.json()["kb_used"]}
    assert by_coll["news.macro"]["hit_count"] == 1
    assert by_coll["signals.tradinginvest"]["error"] == "forbidden"
    assert called == ["news.macro"]
    sent = _sent_text(captured)
    assert "NEWS_PUBLIC_1b2c" in sent
    assert "TRADING_SECRET_9f3a" not in sent


def test_chat_forbidden_logs_key_id_only(client, admin_headers, respx_mock_embeddings, monkeypatch, caplog):
    """범위 밖 시도는 WARNING 한 줄 — key_id 해시·컬렉션 이름만, 키 원문·질의 없음. 줄 위조 불가."""
    import logging

    from app.store import key_id_of

    _seed_two_collections(client, admin_headers)
    key = _create_key(client, admin_headers, "news-log", allowed=["news.*"])
    _mock_ollama_chat(respx_mock_embeddings)
    forged = "signals.x\nINFO fake-line"
    with caplog.at_level(logging.WARNING, logger="app.routes.chat"):
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": key},
            json={
                "messages": [{"role": "user", "content": "QUERY_SECRET_5e5e"}],
                "kb_collections": ["signals.tradinginvest", forged, "z" * 500],
            },
        )
    assert r.status_code == 200, r.text
    lines = [rec.getMessage() for rec in caplog.records if "chat.kb_forbidden" in rec.getMessage()]
    assert len(lines) == 3
    for line in lines:
        assert f"key_id={key_id_of(key)}" in line
        assert key not in line
        assert "QUERY_SECRET_5e5e" not in line
        assert "\n" not in line  # repr 로 개행이 이스케이프된다
    assert "collection='signals.tradinginvest'" in lines[0]
    assert len(lines[2]) < 300  # 500자 이름은 120자로 잘린다


@pytest.mark.asyncio
async def test_gather_kb_context_for_chat_denies_when_scopes_missing(monkeypatch):
    """헬퍼에 범위를 빠뜨리거나(None) 빈 목록을 넘기면 전부 거부 — 전체 허용으로 새지 않는다."""
    import app.kb as kb_module
    from app.routes.chat import _gather_kb_context_for_chat

    async def _boom(*args, **kwargs):  # 검색까지 가면 실패
        raise AssertionError("kb.search must not be called")

    monkeypatch.setattr(kb_module, "search", _boom)
    for scopes in (None, []):
        text, used = await _gather_kb_context_for_chat(
            collections=["news.macro"], query="q", top_k=3, max_chars=100, allowed_scopes=scopes,
        )
        assert text == ""
        assert used == [{"collection": "news.macro", "hit_count": 0, "error": "forbidden"}]


@pytest.mark.asyncio
async def test_gather_kb_context_for_chat_requires_scopes_argument():
    """allowed_scopes 는 필수 키워드 인자 — 호출부가 빠뜨리면 TypeError 로 바로 드러난다."""
    from app.routes.chat import _gather_kb_context_for_chat

    with pytest.raises(TypeError):
        await _gather_kb_context_for_chat(collections=["x"], query="q", top_k=1, max_chars=10)
