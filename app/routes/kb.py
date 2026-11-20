"""Knowledge Base API.

권한:
- /v1/kb/collections POST/DELETE : admin, 또는 manage_collections 키의 자기 접두사 안(task-014)
- /v1/kb/{c}/delete-by-filter    : admin, 또는 manage_collections 키의 자기 접두사 안(task-014)
- 그 외 (upsert, search, delete item, stats, list)        : api-key

검색 응답은 결정적이므로 settings.response_cache_ttl > 0 이면 캐시 적중.
"""
from __future__ import annotations

import logging
import secrets
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import cache, kb
from ..auth import assert_collection_scope, assert_manage_scope, require_api_key, require_kb_manager
from ..config import get_settings
from ..store import collection_in_manage_scope, get_redis, key_id_of

router = APIRouter()

# 관리 동작 감사 로그(task-014). :8000 앱은 app.* 로거의 출력 설정이 없어 INFO 가 버려진다(운영 실측
# 2026-11-20: 배포 뒤 키 경로 생성·삭제 4건에 감사 줄 0). 전용 로거에 stderr 핸들러를 직접 붙인다 —
# 운영에서는 워치독이 stderr 를 ~/ai-api-local-logs/stderr.log 로 보낸다. 상위 전파는 유지(시험 caplog).
audit_logger = logging.getLogger("app.kb.audit")
if not audit_logger.handlers:
    _audit_handler = logging.StreamHandler()
    _audit_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    audit_logger.addHandler(_audit_handler)
audit_logger.setLevel(logging.INFO)

# 관리 키 한 개가 자기 접두사 안에 둘 수 있는 컬렉션 수(task-014) — 키 유출 시 Qdrant 컬렉션
# 무한 생성을 막는 상한. 관리자 토큰 경로에는 적용하지 않는다.
KEY_MANAGED_COLLECTION_LIMIT = 100
# Codex C2-3: 개수 확인~생성 사이 동시 요청으로 상한을 넘지 않게 관리 범위별 Redis 잠금(워커 수와 무관).
# 이미 잠겨 있으면 기다리지 않고 409 — 클라이언트가 재시도한다. 생성의 dim 측정(임베딩) 상한 60초보다 길게.
KEY_CREATE_LOCK_TTL_S = 120


def _audit_manage(op: str, collection: str, actor: dict, **extra: Any) -> None:
    """키 경로 관리 동작 감사 로그 한 줄 — 키 원문·본문·필터 값은 남기지 않는다."""
    if actor.get("actor") != "key":
        return
    tail = "".join(f" {k}={v}" for k, v in extra.items())
    audit_logger.info(
        "kb.manage op=%s collection=%s actor=key key_id=%s project=%s%s",
        op, collection, actor.get("key_id", "?"), actor.get("project", "?"), tail,
    )


# ---------- Pydantic ----------

class CreateCollectionRequest(BaseModel):
    name: str = Field(min_length=2, max_length=128, pattern=r"^[A-Za-z0-9_.\-]+$")
    model: str | None = None  # None이면 settings.kb_default_embed_model
    # task-014: false 면 이 컬렉션은 본문을 payload 에 저장하지 않는다(생성 후 변경 불가). 기본 true.
    store_text: bool = True


class KbItem(BaseModel):
    id: str | None = None
    text: str = Field(min_length=1, max_length=20000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class UpsertRequest(BaseModel):
    items: list[KbItem] = Field(min_length=1, max_length=200)
    # task-014: None 이면 컬렉션 설정을 따른다. false 면 본문 미저장(모든 item 에 id 필수).
    store_text: bool | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top_k: int | None = Field(default=None, ge=1, le=50)
    # Phase 1.6: metadata 기반 필터.
    # 예: {"region": "us"}  /  {"region": ["us","kr"]}  /  {"date": {"gte":"2026-04-20"}}
    # 키는 자동으로 metadata.<key> 로 prefix.
    filter: dict[str, Any] | None = None


class DeleteByFilterRequest(BaseModel):
    # 예: {"note_id": "n_123"} / {"note_id": ["a","b"]} / {"revision": {"lt": 7}}
    # 빈 필터·해석 불가 항목은 400. 조건이 넓으면 전부 지워질 수 있다(빈 필터만 막는다).
    filter: dict[str, Any]


def _key_managed_model_allowed(model: str | None) -> bool:
    s = get_settings()
    return model is None or model in {s.kb_default_embed_model, s.ollama_default_embed_model}


# ---------- Collection ----------

@router.post("/v1/kb/collections")
async def kb_create_collection(req: CreateCollectionRequest, actor: dict = Depends(require_kb_manager)):
    assert_manage_scope(actor, req.name)
    if actor["actor"] == "key":
        # 임의 대형 모델을 임베딩으로 불러 모델 교체(task-004)를 일으키지 않게 임베딩 기본 모델만.
        if not _key_managed_model_allowed(req.model):
            raise HTTPException(status_code=400, detail="model not allowed for key-managed collections")
        scopes = actor.get("allowed_collections") or []
        lock_key = "kb:manage-create:" + key_id_of(",".join(sorted(scopes)))
        token = secrets.token_hex(8)
        r = get_redis()
        if not await r.set(lock_key, token, nx=True, ex=KEY_CREATE_LOCK_TTL_S):
            raise HTTPException(
                status_code=409,
                detail="another collection create for this key scope is in progress; retry",
            )
        try:
            owned = [n for n in await kb.list_collection_names() if collection_in_manage_scope(n, scopes)]
            if len(owned) >= KEY_MANAGED_COLLECTION_LIMIT and req.name not in owned:
                raise HTTPException(
                    status_code=409,
                    detail=f"collection limit reached for this key ({KEY_MANAGED_COLLECTION_LIMIT})",
                )
            return await _create_collection_or_raise(req, actor)
        finally:
            if await r.get(lock_key) == token:
                await r.delete(lock_key)
    return await _create_collection_or_raise(req, actor)


async def _create_collection_or_raise(req: CreateCollectionRequest, actor: dict) -> dict:
    try:
        created = await kb.create_collection(req.name, model=req.model, store_text=req.store_text)
        _audit_manage("create", req.name, actor, store_text=req.store_text)
        return created
    except ValueError as e:
        # OrphanCollectionError 포함 — detail 이 force 삭제 경로를 안내한다(task-005)
        raise HTTPException(status_code=409, detail=str(e)) from e
    except kb.KbQdrantError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    except httpx.HTTPError:
        # task-002 R2: dim 측정용 Ollama 임베딩 호출 실패는 전역 핸들러(app/errors.py)가
        # 504/503/502 로 구분한다. 여기서 502 로 뭉개면 원인 판별이 불가능하고,
        # 예외 문자열에 내부 호스트 URL 이 실려 나간다.
        raise
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"qdrant error: {e}") from e


@router.get("/v1/kb/collections")
async def kb_list_collections(key_info=Depends(require_api_key)):
    """키의 scope 안에 있는 컬렉션만 노출 (정보 누출 방지)."""
    from ..store import collection_in_scope
    all_colls = await kb.list_collections()
    scopes = key_info.get("allowed_collections") or ["*"]
    visible = [c for c in all_colls if collection_in_scope(c["name"], scopes)]
    return {"collections": visible}


@router.delete("/v1/kb/collections/{name}")
async def kb_delete_collection(
    name: str,
    force: bool = Query(
        default=False,
        description="메타(Redis)가 없어도 Qdrant 에 남은 고아 컬렉션을 삭제한다",
    ),
    actor: dict = Depends(require_kb_manager),
):
    """컬렉션 삭제. Qdrant 삭제 실패는 502 로 알리고 메타를 남긴다(task-005).

    `force=true` 는 메타 없이 Qdrant 에만 남은 고아 컬렉션 정리용 — 지운 대상을
    `deleted_qdrant`/`deleted_meta` 로 돌려준다.

    관리 키는 자기 접두사 안의 이름만 지울 수 있다(task-014). 범위 검사는 존재 여부보다 먼저 —
    범위 밖 이름에 404/403 차이로 존재를 알려 주지 않는다.
    """
    assert_manage_scope(actor, name)
    try:
        result = await kb.delete_collection(name, force=force)
    except LookupError as e:
        raise HTTPException(status_code=404, detail="collection not found") from e
    except kb.KbQdrantError as e:
        # 메타는 남아 있다 — 재시도로 복구 가능. 메시지에 내부 호스트 URL 은 없다.
        raise HTTPException(status_code=502, detail=str(e)) from e
    _audit_manage("delete", name, actor, force=force)
    return {"ok": True, "deleted": name, **result}


# ---------- Items ----------

@router.post("/v1/kb/{collection}/upsert")
async def kb_upsert(collection: str, req: UpsertRequest, key_info=Depends(require_api_key)):
    assert_collection_scope(key_info, collection)
    try:
        return await kb.upsert_items(
            collection=collection,
            items=[i.model_dump() for i in req.items],
            store_text=req.store_text,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except (kb.StoreTextConflict, kb.CollectionChanged) as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    except kb.StoreTextIdRequired as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.post("/v1/kb/{collection}/search")
async def kb_search(collection: str, req: SearchRequest, key_info=Depends(require_api_key)):
    assert_collection_scope(key_info, collection)
    cache_key = None
    if cache.cache_enabled():
        # 컬렉션 세대를 키에 넣는다(task-014 Codex C2-1) — 쓰기 뒤 옛 검색 응답을 다시 읽지 않게.
        gen = await kb.get_generation(collection)
        cache_key = cache.make_cache_key(
            "POST", f"/v1/kb/{collection}/search", {"req": req.model_dump(), "gen": gen},
        )
        cached = await cache.get_cached(cache_key)
        if cached is not None:
            return {**cached, "cached": True}
    try:
        hits = await kb.search(
            collection=collection,
            query=req.query,
            top_k=req.top_k,
            filter_=req.filter,
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    body = {"hits": hits}
    if cache_key is not None:
        await cache.set_cached(cache_key, body)
    return body


@router.delete("/v1/kb/{collection}/items/{point_id}")
async def kb_delete_item(collection: str, point_id: str, key_info=Depends(require_api_key)):
    assert_collection_scope(key_info, collection)
    try:
        await kb.delete_item(collection, point_id)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    return {"ok": True, "deleted": point_id}


@router.post("/v1/kb/{collection}/delete-by-filter")
async def kb_delete_by_filter(
    collection: str, req: DeleteByFilterRequest, actor: dict = Depends(require_kb_manager),
):
    """metadata 필터로 point 삭제(task-014, R3). 관리자 또는 관리 키의 자기 접두사 안만."""
    assert_manage_scope(actor, collection)
    try:
        deleted = await kb.delete_by_filter(collection, req.filter)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except kb.InvalidFilter as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except kb.KbQdrantError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
    _audit_manage("delete_by_filter", collection, actor, deleted=deleted)
    return {"ok": True, "deleted": deleted}


@router.get("/v1/kb/{collection}/stats")
async def kb_stats(collection: str, key_info=Depends(require_api_key)):
    assert_collection_scope(key_info, collection)
    try:
        return await kb.collection_stats(collection)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
