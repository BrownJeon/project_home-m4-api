"""task-014 — 범위 키의 접두사 컬렉션 관리(R1) · 본문 미저장(R2) · 메타 필터 삭제(R3).

불변식:
- 관리 권한은 발급 때 manage_collections=true 를 명시한 키만. 기존 키(전체 허용·접두사·정확 이름)는 그대로.
- 관리 키는 자기 "<접두사>.*" 안의, 접두사보다 긴 이름만 생성·삭제·필터 삭제한다. 밖은 403.
- store_text 기본값은 현행(본문 저장). 미저장이면 payload·검색 응답 어디에도 본문이 없다.
"""
from __future__ import annotations

import asyncio

import pytest

from app.routes import kb as kb_routes

DEV = "secondbrain.dev"
COLL = f"{DEV}.p-1"


# ---------- helpers ----------

@pytest.fixture
def admin_headers(admin_token):
    return {"X-Admin-Token": admin_token}


def _issue(client, admin_headers, project="sb", allowed=None, manage=None):
    body = {"project": project}
    if allowed is not None:
        body["allowed_collections"] = allowed
    if manage is not None:
        body["manage_collections"] = manage
    return client.post("/admin/keys", headers=admin_headers, json=body)


def _manage_key(client, admin_headers, allowed=(f"{DEV}.*",)) -> str:
    r = _issue(client, admin_headers, allowed=list(allowed), manage=True)
    assert r.status_code == 200, r.text
    return r.json()["key"]


def _create(client, headers, name, **extra):
    return client.post("/v1/kb/collections", headers=headers, json={"name": name, **extra})


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _payloads(qdrant, name):
    points, _ = _run(qdrant.scroll(collection_name=name, limit=100, with_payload=True))
    return {str(p.id): p.payload for p in points}


PID = [
    "11111111-1111-5111-8111-111111111111",
    "22222222-2222-5222-8222-222222222222",
    "33333333-3333-5333-8333-333333333333",
]


# ---------- R1: 발급 ----------

def test_issue_manage_key_reports_flag(client, admin_headers):
    r = _issue(client, admin_headers, allowed=[f"{DEV}.*"], manage=True)
    assert r.status_code == 200, r.text
    assert r.json()["manage_collections"] is True
    listed = client.get("/admin/keys", headers=admin_headers).json()["keys"]
    assert [k["manage_collections"] for k in listed] == [True]


@pytest.mark.parametrize("allowed", [None, [], ["*"], [f"{DEV}.*", "*"], ["signals.x"], [".*"], ["a b.*"]])
def test_issue_manage_key_requires_prefix_scopes(client, admin_headers, allowed):
    r = _issue(client, admin_headers, allowed=allowed, manage=True)
    assert r.status_code == 422, r.text


def test_regular_key_issue_unchanged(client, admin_headers):
    r = _issue(client, admin_headers, allowed=[f"{DEV}.*"])
    assert r.status_code == 200
    assert "manage_collections" not in r.json()
    listed = client.get("/admin/keys", headers=admin_headers).json()["keys"][0]
    assert "manage_collections" not in listed


# ---------- R1: 생성·삭제 권한 ----------

def test_manage_key_creates_and_deletes_inside_prefix(client, admin_headers, respx_mock_embeddings):
    key = _manage_key(client, admin_headers)
    h = {"X-API-Key": key}
    r = _create(client, h, COLL, store_text=False)
    assert r.status_code == 200, r.text
    assert r.json()["store_text"] is False and r.json()["model"] == "bge-m3"

    listed = client.get("/v1/kb/collections", headers=h).json()["collections"]
    assert [(c["name"], c["store_text"]) for c in listed] == [(COLL, False)]

    r = client.delete(f"/v1/kb/collections/{COLL}", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["deleted_qdrant"] is True and r.json()["deleted_meta"] is True
    # 범위 안이지만 없는 이름은 404(존재 여부를 알려도 되는 자기 영역)
    assert client.delete(f"/v1/kb/collections/{COLL}", headers=h).status_code == 404


@pytest.mark.parametrize("name", [
    "secondbrain.prod.p-1",       # 다른 환경 접두사
    "news.macro",                 # 다른 프로젝트
    "secondbrain.dev.",           # 접두사 자체
    "secondbrain.devx.p-1",       # 점 경계를 넘는 유사 접두사
    "secondbrain",
])
def test_manage_key_denied_outside_prefix(client, admin_headers, respx_mock_embeddings, name):
    key = _manage_key(client, admin_headers)
    h = {"X-API-Key": key}
    assert _create(client, h, name).status_code == 403
    # 삭제도 존재 여부와 무관하게 403(404 로 존재를 알려 주지 않는다)
    assert client.delete(f"/v1/kb/collections/{name}", headers=h).status_code == 403
    assert client.delete(f"/v1/kb/collections/{name}?force=true", headers=h).status_code == 403


def test_manage_key_cannot_delete_other_collection_even_if_exists(client, admin_headers, respx_mock_embeddings):
    assert _create(client, admin_headers, "news.macro").status_code == 200
    key = _manage_key(client, admin_headers)
    r = client.delete("/v1/kb/collections/news.macro", headers={"X-API-Key": key})
    assert r.status_code == 403
    names = [c["name"] for c in client.get("/v1/kb/collections", headers={"X-API-Key": key}).json()["collections"]]
    assert names == []  # 범위 밖 컬렉션은 목록에도 안 보인다(기존 동작)
    admin_list = client.get("/v1/kb/collections", headers={"X-API-Key": _issue(client, admin_headers).json()["key"]})
    assert [c["name"] for c in admin_list.json()["collections"]] == ["news.macro"]


@pytest.mark.parametrize("allowed", [[f"{DEV}.*"], ["*"], [COLL]])
def test_non_manage_keys_cannot_create_or_delete(client, admin_headers, respx_mock_embeddings, allowed):
    """접두사·전체 허용·정확 이름 키 모두 manage 플래그가 없으면 403 — 기존 키 권한 불변."""
    key = _issue(client, admin_headers, allowed=allowed).json()["key"]
    h = {"X-API-Key": key}
    assert _create(client, h, COLL).status_code == 403
    assert _create(client, admin_headers, COLL).status_code == 200
    assert client.delete(f"/v1/kb/collections/{COLL}", headers=h).status_code == 403
    assert client.post(f"/v1/kb/{COLL}/delete-by-filter", headers=h, json={"filter": {"a": 1}}).status_code == 403


def test_invalid_or_disabled_key_gets_403(client, admin_headers, respx_mock_embeddings):
    assert _create(client, {"X-API-Key": "mk_nope"}, COLL).status_code == 403
    key = _manage_key(client, admin_headers)
    assert client.delete(f"/admin/keys/{key}", headers=admin_headers).status_code == 200
    r = _create(client, {"X-API-Key": key}, COLL)
    assert r.status_code == 403
    assert key not in r.text


def test_admin_header_takes_precedence(client, admin_headers, respx_mock_embeddings):
    """X-Admin-Token 이 있으면 관리자 검사만 — 잘못된 토큰이면 유효한 관리 키가 같이 와도 403."""
    key = _manage_key(client, admin_headers)
    r = _create(client, {"X-Admin-Token": "wrong", "X-API-Key": key}, COLL)
    assert r.status_code == 403
    assert _create(client, admin_headers, "news.macro").status_code == 200  # 관리자 경로 그대로


def test_no_credentials_unchanged(client):
    assert client.post("/v1/kb/collections", json={"name": COLL}).status_code == 403
    assert client.delete(f"/v1/kb/collections/{COLL}").status_code == 403


def test_manage_key_model_restricted(client, admin_headers, respx_mock_embeddings):
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, h, COLL, model="llama3.1:70b").status_code == 400
    assert _create(client, h, COLL, model="nomic-embed-text").status_code == 200
    assert _create(client, h, f"{DEV}.p-2", model="bge-m3").status_code == 200
    # 관리자는 제한 없음(기존 동작)
    assert _create(client, admin_headers, "x.custom", model="some-embed").status_code == 200


def test_manage_key_collection_limit(client, admin_headers, respx_mock_embeddings, monkeypatch):
    monkeypatch.setattr(kb_routes, "KEY_MANAGED_COLLECTION_LIMIT", 2)
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, h, f"{DEV}.p-1").status_code == 200
    assert _create(client, h, f"{DEV}.p-2").status_code == 200
    r = _create(client, h, f"{DEV}.p-3")
    assert r.status_code == 409 and "limit" in r.json()["detail"]
    # 이미 있는 이름은 상한이 아니라 기존 409(이미 존재)
    assert "already exists" in _create(client, h, f"{DEV}.p-1").json()["detail"]
    # 관리자는 상한 대상이 아니다
    assert _create(client, admin_headers, f"{DEV}.p-3").status_code == 200


def test_manage_key_force_deletes_orphan_inside_prefix(
    client, admin_headers, respx_mock_embeddings, fake_redis, qdrant_inmemory
):
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, h, COLL).status_code == 200

    async def _drop():
        await fake_redis.delete(f"kbcoll:{COLL}")
        await fake_redis.srem("kbindex", COLL)

    _run(_drop())
    r = client.delete(f"/v1/kb/collections/{COLL}?force=true", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["deleted_qdrant"] is True and r.json()["deleted_meta"] is False
    assert _run(qdrant_inmemory.collection_exists(collection_name=COLL)) is False


def test_manage_audit_log_has_no_key_or_text(client, admin_headers, respx_mock_embeddings, caplog):
    key = _manage_key(client, admin_headers)
    with caplog.at_level("INFO", logger="app.kb.audit"):
        assert _create(client, {"X-API-Key": key}, COLL).status_code == 200
        client.delete(f"/v1/kb/collections/{COLL}", headers={"X-API-Key": key})
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("kb.manage")]
    assert len(lines) == 2 and "op=create" in lines[0] and "op=delete" in lines[1]
    assert all(key not in ln for ln in lines)


def test_audit_logger_emits_without_global_logging_config():
    """운영(:8000)은 app.* 로깅 설정이 없다 — 감사 로거가 자기 핸들러로 INFO 를 내보내야 한다."""
    import io
    import logging

    audit = logging.getLogger("app.kb.audit")
    assert audit.level == logging.INFO and audit.handlers
    handler = audit.handlers[0]
    buf = io.StringIO()
    old = handler.setStream(buf)
    try:
        kb_routes._audit_manage("create", COLL, {"actor": "key", "key_id": "abc123def456", "project": "p", "key": "mk_secret"})
        kb_routes._audit_manage("create", COLL, {"actor": "admin"})  # 관리자 경로는 남기지 않는다
    finally:
        handler.setStream(old)
    out = buf.getvalue()
    assert out.count("kb.manage op=create") == 1 and "key_id=abc123def456" in out and "mk_secret" not in out


# ---------- R2: 본문 미저장 ----------

def test_store_text_false_collection_keeps_no_text(
    client, admin_headers, respx_mock_embeddings, qdrant_inmemory
):
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, h, COLL, store_text=False).status_code == 200
    secret = "비밀 노트 본문 — 이 문장은 Qdrant 에 남으면 안 된다"
    r = client.post(f"/v1/kb/{COLL}/upsert", headers=h, json={"items": [
        {"id": PID[0], "text": secret, "metadata": {"project_id": "p-1", "note_id": "n1", "revision": 3, "chunk": 0, "vis": "project"}},
        {"id": PID[1], "text": "두 번째 조각", "metadata": {"project_id": "p-1", "note_id": "n1", "revision": 3, "chunk": 1, "vis": "project"}},
    ]})
    assert r.status_code == 200, r.text
    assert r.json() == {"upserted": 2, "ids": PID[:2], "store_text": False}

    payloads = _payloads(qdrant_inmemory, COLL)
    assert set(payloads) == set(PID[:2])
    for pl in payloads.values():
        assert "text" not in pl
        assert secret not in repr(pl)
        assert pl["metadata"]["project_id"] == "p-1" and "ingested_at" in pl["metadata"]

    r = client.post(f"/v1/kb/{COLL}/search", headers=h, json={"query": secret, "top_k": 5, "filter": {"project_id": "p-1"}})
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert len(hits) == 2
    for hit in hits:
        assert set(hit) == {"id", "score", "metadata"}
    assert secret not in r.text


def test_store_text_false_requires_ids_before_embedding(client, admin_headers, respx_mock_embeddings):
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, h, COLL, store_text=False).status_code == 200
    calls_before = respx_mock_embeddings.calls.call_count
    r = client.post(f"/v1/kb/{COLL}/upsert", headers=h, json={"items": [
        {"id": PID[0], "text": "a"}, {"text": "b"},
    ]})
    assert r.status_code == 422 and "id is required" in r.json()["detail"]
    assert respx_mock_embeddings.calls.call_count == calls_before  # 거부할 요청으로 임베딩을 부르지 않는다


def test_store_text_true_into_no_text_collection_is_409(client, admin_headers, respx_mock_embeddings, qdrant_inmemory):
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, h, COLL, store_text=False).status_code == 200
    calls_before = respx_mock_embeddings.calls.call_count
    r = client.post(f"/v1/kb/{COLL}/upsert", headers=h, json={"store_text": True, "items": [{"id": PID[0], "text": "x"}]})
    assert r.status_code == 409
    assert respx_mock_embeddings.calls.call_count == calls_before
    assert _payloads(qdrant_inmemory, COLL) == {}
    # 명시 false 는 허용
    r = client.post(f"/v1/kb/{COLL}/upsert", headers=h, json={"store_text": False, "items": [{"id": PID[0], "text": "x"}]})
    assert r.status_code == 200 and r.json()["store_text"] is False


def test_default_collection_behaviour_unchanged(client, admin_headers, issued_key, respx_mock_embeddings, qdrant_inmemory):
    """기본(store_text 미지정) 컬렉션·upsert 는 본문 저장 + 검색 text 반환 — 기존 클라이언트 계약."""
    assert _create(client, admin_headers, "docs.voicevault").status_code == 200
    h = {"X-API-Key": issued_key["key"]}
    r = client.post("/v1/kb/docs.voicevault/upsert", headers=h, json={"items": [{"text": "회의록 요약 본문", "metadata": {"m": 1}}]})
    assert r.status_code == 200
    assert r.json()["store_text"] is True and r.json()["upserted"] == 1
    (pl,) = _payloads(qdrant_inmemory, "docs.voicevault").values()
    assert pl["text"] == "회의록 요약 본문"
    hit = client.post("/v1/kb/docs.voicevault/search", headers=h, json={"query": "회의록", "top_k": 1}).json()["hits"][0]
    assert list(hit) == ["id", "score", "text", "metadata"]
    assert hit["text"] == "회의록 요약 본문"


def test_per_upsert_no_text_in_regular_collection(client, admin_headers, issued_key, respx_mock_embeddings, qdrant_inmemory):
    """일반 컬렉션에 upsert 단위로 미저장 — 그 point 만 text 생략, 나머지는 그대로."""
    assert _create(client, admin_headers, "mixed.c").status_code == 200
    h = {"X-API-Key": issued_key["key"]}
    assert client.post("/v1/kb/mixed.c/upsert", headers=h, json={"items": [{"id": PID[0], "text": "보이는 본문"}]}).status_code == 200
    assert client.post("/v1/kb/mixed.c/upsert", headers=h, json={"store_text": False, "items": [{"id": PID[1], "text": "숨는 본문"}]}).status_code == 200
    payloads = _payloads(qdrant_inmemory, "mixed.c")
    assert payloads[PID[0]]["text"] == "보이는 본문" and "text" not in payloads[PID[1]]
    hits = {h_["id"]: h_ for h_ in client.post("/v1/kb/mixed.c/search", headers=h, json={"query": "본문", "top_k": 5}).json()["hits"]}
    assert hits[PID[0]]["text"] == "보이는 본문"
    assert "text" not in hits[PID[1]]


def test_legacy_collection_meta_reads_as_store_text_true(client, admin_headers, issued_key, respx_mock_embeddings, fake_redis):
    assert _create(client, admin_headers, "news.macro").status_code == 200
    _run(fake_redis.hdel("kbcoll:news.macro", "store_text"))  # task-014 이전 메타 재현
    stats = client.get("/v1/kb/news.macro/stats", headers={"X-API-Key": issued_key["key"]}).json()
    assert stats["store_text"] is True
    r = client.post("/v1/kb/news.macro/upsert", headers={"X-API-Key": issued_key["key"]}, json={"items": [{"text": "x"}]})
    assert r.json()["store_text"] is True


@pytest.mark.asyncio
async def test_chat_and_analyze_skip_textless_hits(monkeypatch):
    """미저장 컬렉션을 kb_collections 로 넘겨도 KeyError 없이 주입 0건."""
    import app.kb as kb_module
    from app.routes.analyze import _gather_kb_context
    from app.routes.chat import _gather_kb_context_for_chat

    async def _search(collection, query, top_k=5, filter_=None):
        return [{"id": "1", "score": 0.9, "metadata": {"note_id": "n1"}}]

    monkeypatch.setattr(kb_module, "search", _search)
    text, used = await _gather_kb_context_for_chat(
        collections=[COLL], query="q", top_k=3, max_chars=1000, allowed_scopes=["*"],
    )
    assert text == "" and used == [{"collection": COLL, "hit_count": 0}]
    text, used = await _gather_kb_context([COLL], "q", top_k=3, allowed_scopes=["*"])
    assert text == "" and used == [{"collection": COLL, "hit_count": 0}]


# ---------- R3: 메타 필터 삭제 ----------

def _seed_three(client, h):
    items = [
        {"id": PID[0], "text": "a", "metadata": {"note_id": "n1", "chunk": 0}},
        {"id": PID[1], "text": "b", "metadata": {"note_id": "n1", "chunk": 1}},
        {"id": PID[2], "text": "c", "metadata": {"note_id": "n2", "chunk": 0}},
    ]
    r = client.post(f"/v1/kb/{COLL}/upsert", headers=h, json={"items": items})
    assert r.status_code == 200, r.text


def test_delete_by_filter_removes_only_matching(client, admin_headers, respx_mock_embeddings, qdrant_inmemory):
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, h, COLL, store_text=False).status_code == 200
    _seed_three(client, h)
    r = client.post(f"/v1/kb/{COLL}/delete-by-filter", headers=h, json={"filter": {"note_id": "n1"}})
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True, "deleted": 2}
    assert set(_payloads(qdrant_inmemory, COLL)) == {PID[2]}
    # 일치 0 건도 200
    assert client.post(f"/v1/kb/{COLL}/delete-by-filter", headers=h, json={"filter": {"note_id": "zz"}}).json()["deleted"] == 0
    # 목록·범위 조건
    _seed_three(client, h)
    r = client.post(f"/v1/kb/{COLL}/delete-by-filter", headers=h, json={"filter": {"note_id": ["n1", "n2"], "chunk": {"gte": 1}}})
    assert r.json()["deleted"] == 1
    assert set(_payloads(qdrant_inmemory, COLL)) == {PID[0], PID[2]}


@pytest.mark.parametrize("flt", [
    {}, {"note_id": None}, {"note_id": []}, {"note_id": {"eq": "n1"}}, {"note_id": {"gte": "a", "x": 1}},
    {"note_id": "n1", "bad": {"foo": 1}}, {"note_id": [{"a": 1}]}, {"chunk": {"gte": True}}, {"": "x"},
    # REV-014-1 M1: 엄격 검사를 지나 Qdrant 모델에서 500 이 나던 값
    {"chunk": 1.5}, {"note_id": [1, "x"]}, {"note_id": [True]}, {"chunk": {"gte": "x"}},
    {"chunk": {"gte": 1, "lt": "2026-01-01"}}, {"note_id": ["a", ["b"]]},
    # REV-014-2 N1 · Codex C2-4: int64 밖 정수(OverflowError·서버 거부 대신 400)
    {"chunk": 2 ** 63}, {"chunk": [2 ** 63]}, {"chunk": {"gte": 10 ** 400}}, {"chunk": {"lt": -(2 ** 63) - 1}},
])
def test_delete_by_filter_rejects_unusable_filter(client, admin_headers, respx_mock_embeddings, qdrant_inmemory, flt):
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, h, COLL).status_code == 200
    _seed_three(client, h)
    r = client.post(f"/v1/kb/{COLL}/delete-by-filter", headers=h, json={"filter": flt})
    assert r.status_code == 400, (flt, r.text)
    assert len(_payloads(qdrant_inmemory, COLL)) == 3  # 아무것도 지우지 않았다


@pytest.mark.parametrize("raw", ['{"filter": {"chunk": {"gte": NaN}}}', '{"filter": {"chunk": {"lt": Infinity}}}'])
def test_delete_by_filter_rejects_non_finite(client, admin_headers, respx_mock_embeddings, qdrant_inmemory, raw):
    h = {"X-API-Key": _manage_key(client, admin_headers), "Content-Type": "application/json"}
    assert _create(client, h, COLL).status_code == 200
    _seed_three(client, h)
    r = client.post(f"/v1/kb/{COLL}/delete-by-filter", headers=h, content=raw)
    assert r.status_code in (400, 422), r.text
    assert len(_payloads(qdrant_inmemory, COLL)) == 3


def test_delete_by_filter_date_range_and_bool(client, admin_headers, respx_mock_embeddings, qdrant_inmemory):
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, h, COLL).status_code == 200
    items = [
        {"id": PID[0], "text": "a", "metadata": {"d": "2026-01-01T00:00:00Z", "pinned": True}},
        {"id": PID[1], "text": "b", "metadata": {"d": "2026-06-01T00:00:00Z", "pinned": False}},
    ]
    assert client.post(f"/v1/kb/{COLL}/upsert", headers=h, json={"items": items}).status_code == 200
    r = client.post(f"/v1/kb/{COLL}/delete-by-filter", headers=h, json={"filter": {"d": {"lt": "2026-03-01T00:00:00Z"}}})
    assert r.status_code == 200 and r.json()["deleted"] == 1
    r = client.post(f"/v1/kb/{COLL}/delete-by-filter", headers=h, json={"filter": {"pinned": False}})
    assert r.status_code == 200 and r.json()["deleted"] == 1
    assert _payloads(qdrant_inmemory, COLL) == {}


def test_delete_by_filter_scope_and_existence(client, admin_headers, issued_key, respx_mock_embeddings):
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, admin_headers, "news.macro").status_code == 200
    assert client.post("/v1/kb/news.macro/delete-by-filter", headers=h, json={"filter": {"a": 1}}).status_code == 403
    # 일반 전체 허용 키는 필터 삭제 불가(기존 키에 한 번에 지우는 능력을 새로 주지 않는다)
    assert client.post("/v1/kb/news.macro/delete-by-filter", headers={"X-API-Key": issued_key["key"]}, json={"filter": {"a": 1}}).status_code == 403
    # 관리자는 가능
    assert client.post("/v1/kb/news.macro/delete-by-filter", headers=admin_headers, json={"filter": {"a": 1}}).status_code == 200
    # 범위 안 없는 컬렉션 404, 본문 누락 422
    assert client.post(f"/v1/kb/{DEV}.nope/delete-by-filter", headers=h, json={"filter": {"a": 1}}).status_code == 404
    assert client.post(f"/v1/kb/{COLL}/delete-by-filter", headers=h, json={}).status_code == 422


def test_manage_key_regular_routes_scoped(client, admin_headers, respx_mock_embeddings):
    """관리 키의 일반 라우트(upsert·search·stats·item 삭제)는 기존 범위 검사 그대로."""
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    assert _create(client, admin_headers, "news.macro").status_code == 200
    assert client.post("/v1/kb/news.macro/search", headers=h, json={"query": "x"}).status_code == 403
    assert client.post("/v1/kb/news.macro/upsert", headers=h, json={"items": [{"text": "x"}]}).status_code == 403
    assert client.get("/v1/kb/news.macro/stats", headers=h).status_code == 403
    assert client.delete(f"/v1/kb/news.macro/items/{PID[0]}", headers=h).status_code == 403


# ---------- Codex C2 반영 ----------

def _enable_cache(monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("RESPONSE_CACHE_TTL", "300")
    get_settings.cache_clear()


def test_search_cache_invalidated_by_store_text_false_overwrite(
    client, admin_headers, issued_key, respx_mock_embeddings, monkeypatch
):
    """C2-1: 캐시가 켜져 있어도, 같은 id 를 본문 미저장으로 덮으면 옛 text 가 캐시로 나오지 않는다."""
    _enable_cache(monkeypatch)
    assert _create(client, admin_headers, "mixed.c").status_code == 200
    h = {"X-API-Key": issued_key["key"]}
    body = {"query": "본문", "top_k": 5}
    assert client.post("/v1/kb/mixed.c/upsert", headers=h, json={"items": [{"id": PID[0], "text": "옛 본문"}]}).status_code == 200
    first = client.post("/v1/kb/mixed.c/search", headers=h, json=body).json()
    assert first["hits"][0]["text"] == "옛 본문" and "cached" not in first
    again = client.post("/v1/kb/mixed.c/search", headers=h, json=body).json()
    assert again.get("cached") is True  # 캐시가 실제로 켜져 있다
    assert client.post("/v1/kb/mixed.c/upsert", headers=h, json={"store_text": False, "items": [{"id": PID[0], "text": "옛 본문"}]}).status_code == 200
    after = client.post("/v1/kb/mixed.c/search", headers=h, json=body)
    assert "옛 본문" not in after.text and "cached" not in after.json()
    # 필터 삭제·단건 삭제·컬렉션 재생성도 세대를 올린다
    for op in (
        lambda: client.post("/v1/kb/mixed.c/delete-by-filter", headers=admin_headers, json={"filter": {"x": 1}}),
        lambda: client.delete(f"/v1/kb/mixed.c/items/{PID[1]}", headers=h),
    ):
        client.post("/v1/kb/mixed.c/search", headers=h, json=body)  # 캐시 채움
        op()
        assert "cached" not in client.post("/v1/kb/mixed.c/search", headers=h, json=body).json()


def test_search_cache_not_revived_after_recreate(client, admin_headers, issued_key, respx_mock_embeddings, monkeypatch):
    _enable_cache(monkeypatch)
    h = {"X-API-Key": issued_key["key"]}
    body = {"query": "본문", "top_k": 5}
    assert _create(client, admin_headers, "re.c").status_code == 200
    client.post("/v1/kb/re.c/upsert", headers=h, json={"items": [{"id": PID[0], "text": "지워질 본문"}]})
    client.post("/v1/kb/re.c/search", headers=h, json=body)
    assert client.delete("/v1/kb/collections/re.c", headers=admin_headers).status_code == 200
    assert _create(client, admin_headers, "re.c", store_text=False).status_code == 200
    r = client.post("/v1/kb/re.c/search", headers=h, json=body)
    assert r.json() == {"hits": []}


@pytest.mark.parametrize("change", [{"created_at": "recreated"}, {"store_text": False}])
def test_upsert_rechecks_collection_before_write(
    client, admin_headers, issued_key, respx_mock_embeddings, qdrant_inmemory, monkeypatch, change
):
    """C2-2: 임베딩 중 컬렉션이 재생성(또는 미저장 정책으로 바뀜)되면 쓰지 않고 409."""
    import app.kb as kb_module
    assert _create(client, admin_headers, "race.c").status_code == 200
    real = kb_module.get_collection_meta
    calls = {"n": 0}

    async def _meta(name):
        calls["n"] += 1
        m = await real(name)
        return {**m, **change} if calls["n"] >= 2 and m else m

    monkeypatch.setattr(kb_module, "get_collection_meta", _meta)
    r = client.post("/v1/kb/race.c/upsert", headers={"X-API-Key": issued_key["key"]}, json={"items": [{"id": PID[0], "text": "본문"}]})
    assert r.status_code == 409 and "recreated" in r.json()["detail"]
    assert _payloads(qdrant_inmemory, "race.c") == {}


def test_key_create_lock_rejects_concurrent_create(client, admin_headers, respx_mock_embeddings, fake_redis):
    """C2-3: 같은 관리 범위의 생성이 진행 중이면 409 — 개수 확인~생성 사이 동시 요청으로 상한을 넘지 않게."""
    from app.store import key_id_of
    h = {"X-API-Key": _manage_key(client, admin_headers)}
    lock_key = "kb:manage-create:" + key_id_of(f"{DEV}.*")
    _run(fake_redis.set(lock_key, "someone-else", ex=60))
    r = _create(client, h, COLL)
    assert r.status_code == 409 and "in progress" in r.json()["detail"]
    assert _run(fake_redis.get(lock_key)) == "someone-else"  # 남의 잠금은 건드리지 않는다
    _run(fake_redis.delete(lock_key))
    assert _create(client, h, COLL).status_code == 200
    assert _run(fake_redis.exists(lock_key)) == 0  # 끝나면 풀린다
    assert _create(client, h, COLL).status_code == 409  # 이미 있음 — 실패 경로도 잠금을 푼다
    assert _run(fake_redis.exists(lock_key)) == 0
