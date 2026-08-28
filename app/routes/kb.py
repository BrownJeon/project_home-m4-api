"""Knowledge Base API.

권한:
- /v1/kb/collections POST/DELETE : admin (모델·dim 영구 결정이라 보수적)
- 그 외 (upsert, search, delete item, stats, list)        : api-key

검색 응답은 결정적이므로 settings.response_cache_ttl > 0 이면 캐시 적중.
"""
from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import cache, kb
from ..auth import assert_collection_scope, require_admin, require_api_key

router = APIRouter()


# ---------- Pydantic ----------

class CreateCollectionRequest(BaseModel):
    name: str = Field(min_length=2, max_length=128, pattern=r"^[A-Za-z0-9_.\-]+$")
    model: str | None = None  # None이면 settings.kb_default_embed_model


class KbItem(BaseModel):
    id: str | None = None
    text: str = Field(min_length=1, max_length=20000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class UpsertRequest(BaseModel):
    items: list[KbItem] = Field(min_length=1, max_length=200)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top_k: int | None = Field(default=None, ge=1, le=50)
    # Phase 1.6: metadata 기반 필터.
    # 예: {"region": "us"}  /  {"region": ["us","kr"]}  /  {"date": {"gte":"2026-04-20"}}
    # 키는 자동으로 metadata.<key> 로 prefix.
    filter: dict[str, Any] | None = None


# ---------- Collection ----------

@router.post("/v1/kb/collections", dependencies=[Depends(require_admin)])
async def kb_create_collection(req: CreateCollectionRequest):
    try:
        return await kb.create_collection(req.name, model=req.model)
    except ValueError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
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


@router.delete("/v1/kb/collections/{name}", dependencies=[Depends(require_admin)])
async def kb_delete_collection(name: str):
    ok = await kb.delete_collection(name)
    if not ok:
        raise HTTPException(status_code=404, detail="collection not found")
    return {"ok": True, "deleted": name}


# ---------- Items ----------

@router.post("/v1/kb/{collection}/upsert")
async def kb_upsert(collection: str, req: UpsertRequest, key_info=Depends(require_api_key)):
    assert_collection_scope(key_info, collection)
    try:
        return await kb.upsert_items(
            collection=collection,
            items=[i.model_dump() for i in req.items],
        )
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
    except RuntimeError as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.post("/v1/kb/{collection}/search")
async def kb_search(collection: str, req: SearchRequest, key_info=Depends(require_api_key)):
    assert_collection_scope(key_info, collection)
    cache_key = cache.make_cache_key("POST", f"/v1/kb/{collection}/search", req.model_dump())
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


@router.get("/v1/kb/{collection}/stats")
async def kb_stats(collection: str, key_info=Depends(require_api_key)):
    assert_collection_scope(key_info, collection)
    try:
        return await kb.collection_stats(collection)
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e
