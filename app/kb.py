"""Knowledge Base — Qdrant 벡터 DB wrapper.

설계:
- 컬렉션 = 도메인+프로젝트 단위 (`<domain>.<project>` 권장)
- 컬렉션 메타(임베딩 모델, dim, 생성 시각)는 Redis(`kbcoll:<name>` 해시)에 저장
  Qdrant는 자체적으로 collection-level metadata 저장이 약해서 Redis로 보강
- 임베딩 모델은 collection 생성 시 고정. 이후 변경 불가 (벡터 의미 일관성)
- Point ID: 텍스트 sha256 → UUID 변환 (Qdrant ID는 int 또는 UUID 형식만 허용)

키 스키마(Redis):
  kbcoll:<name>  → hash {model, dim, created_at}
  kbindex        → set of all collection names (관리용)
"""
from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    DatetimeRange,
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointStruct,
    Range,
    VectorParams,
)

from . import ollama_client
from .config import get_settings
from .store import get_redis

_qdrant: Optional[AsyncQdrantClient] = None


# /health/deep 의 Qdrant 프로브 상한(초). qdrant-client 는 메서드별 HTTP 타임아웃
# override 를 노출하지 않으므로 asyncio 레벨에서 자른다. 헬스체크는 빨리 실패해야
# 워치독이 장애를 관측할 수 있다 — 여기에 qdrant_timeout(30초)을 물리면 안 된다.
_PING_TIMEOUT = 5.0


def get_qdrant() -> AsyncQdrantClient:
    """전역 Qdrant 클라이언트. 운영은 URL, 테스트는 conftest에서 :memory: 인스턴스로 교체.

    timeout 을 명시하지 않으면 qdrant-client 는 REST 인자에 timeout 키를 아예 넣지 않고,
    그러면 httpx 기본값 5초(connect/read/write/pool 전부)가 적용된다 (task-002 R3-#7).
    upsert 는 최대 200 point × 1024차원을 한 번에 밀어넣으므로 5초는 근거 없이 짧다.
    """
    global _qdrant
    if _qdrant is None:
        s = get_settings()
        _qdrant = AsyncQdrantClient(url=s.qdrant_url, timeout=int(s.qdrant_timeout))
    return _qdrant


def make_point_id(text: str) -> str:
    """결정적 ID — 동일 text는 동일 UUID. 중복 upsert 시 갱신."""
    h = hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]
    return str(uuid.UUID(h))


# ---------- Collection ----------

async def create_collection(name: str, model: Optional[str] = None) -> dict:
    """컬렉션 생성. 모델·dim은 영구 고정. 이미 존재하면 ValueError."""
    s = get_settings()
    model = model or s.kb_default_embed_model
    r = get_redis()

    if await r.exists(f"kbcoll:{name}"):
        raise ValueError(f"collection {name} already exists")

    # 1) 임베딩 1회 호출로 dim 측정 — 모델별 차원이 다름 (nomic-embed-text=768 등)
    sample = await ollama_client.embeddings("dimension probe", model=model)
    dim = len(sample)
    if dim == 0:
        raise RuntimeError(f"embedding model {model} returned empty vector")

    # 2) Qdrant 컬렉션 생성
    client = get_qdrant()
    await client.create_collection(
        collection_name=name,
        vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
    )

    # 3) 메타 저장
    now = datetime.now(timezone.utc).isoformat()
    meta = {"model": model, "dim": str(dim), "created_at": now}
    pipe = r.pipeline()
    pipe.hset(f"kbcoll:{name}", mapping=meta)
    pipe.sadd("kbindex", name)
    await pipe.execute()

    return {"name": name, "model": model, "dim": dim, "created_at": now}


async def get_collection_meta(name: str) -> Optional[dict]:
    r = get_redis()
    data = await r.hgetall(f"kbcoll:{name}")
    if not data:
        return None
    return {
        "name": name,
        "model": data.get("model", ""),
        "dim": int(data.get("dim", "0") or 0),
        "created_at": data.get("created_at", ""),
    }


async def list_collections() -> list[dict]:
    r = get_redis()
    names = await r.smembers("kbindex")
    out = []
    for n in sorted(names):
        meta = await get_collection_meta(n)
        if meta:
            out.append(meta)
    return out


async def delete_collection(name: str) -> bool:
    r = get_redis()
    if not await r.exists(f"kbcoll:{name}"):
        return False
    client = get_qdrant()
    try:
        await client.delete_collection(collection_name=name)
    except Exception:
        # Qdrant 컬렉션이 이미 삭제되었거나 누락된 경우도 메타는 정리한다
        pass
    pipe = r.pipeline()
    pipe.delete(f"kbcoll:{name}")
    pipe.srem("kbindex", name)
    await pipe.execute()
    return True


# ---------- Items ----------

async def upsert_items(
    collection: str,
    items: list[dict[str, Any]],
) -> dict:
    """items: [{id?, text, metadata?}]. id 없으면 sha256 기반 결정적 UUID."""
    meta = await get_collection_meta(collection)
    if meta is None:
        raise LookupError(f"collection {collection} not found")

    if not items:
        return {"upserted": 0, "ids": []}

    # 일괄 임베딩 호출 — 현 ollama_client는 단발만 지원하므로 순차 호출.
    # 향후 대량 처리 시 ollama batch 또는 비동기 gather 도입 검토.
    now_iso = datetime.now(timezone.utc).isoformat()
    points: list[PointStruct] = []
    out_ids: list[str] = []
    for it in items:
        text = it["text"]
        vec = await ollama_client.embeddings(text, model=meta["model"])
        if len(vec) != meta["dim"]:
            raise RuntimeError(
                f"embedding dim {len(vec)} != collection dim {meta['dim']} (model={meta['model']})"
            )
        pid = it.get("id") or make_point_id(text)
        # 클라이언트가 ingested_at을 명시했으면 존중(백필 시나리오), 아니면 서버 시각 주입
        client_meta = dict(it.get("metadata", {}))
        client_meta.setdefault("ingested_at", now_iso)
        payload = {"text": text, "metadata": client_meta}
        points.append(PointStruct(id=pid, vector=vec, payload=payload))
        out_ids.append(pid)

    client = get_qdrant()
    await client.upsert(collection_name=collection, points=points)
    return {"upserted": len(points), "ids": out_ids}


def _build_qdrant_filter(filter_dict: Optional[dict]) -> Optional[Filter]:
    """클라이언트 dict → Qdrant Filter.

    매칭 규칙 (key 는 자동으로 'metadata.<key>' prefix):
    - {"region": "us"}                    → exact match
    - {"region": ["us", "kr"]}            → any-of
    - {"date": {"gte": "2026-04-20"}}     → range
        - 값이 숫자면 Range, 문자열(ISO 날짜)이면 DatetimeRange 자동 선택
    """
    if not filter_dict:
        return None
    conditions = []
    for key, val in filter_dict.items():
        path = f"metadata.{key}"
        if isinstance(val, dict):
            range_kwargs = {op: val[op] for op in ("gte", "lte", "gt", "lt") if op in val}
            if range_kwargs:
                sample = next(iter(range_kwargs.values()))
                if isinstance(sample, (int, float)) and not isinstance(sample, bool):
                    conditions.append(FieldCondition(key=path, range=Range(**range_kwargs)))
                else:
                    # 문자열 → ISO 날짜로 가정. Qdrant DatetimeRange 가 처리.
                    conditions.append(FieldCondition(key=path, range=DatetimeRange(**range_kwargs)))
        elif isinstance(val, list):
            conditions.append(FieldCondition(key=path, match=MatchAny(any=val)))
        elif val is not None:
            conditions.append(FieldCondition(key=path, match=MatchValue(value=val)))
    return Filter(must=conditions) if conditions else None


async def search(
    collection: str,
    query: str,
    top_k: Optional[int] = None,
    filter_: Optional[dict] = None,
) -> list[dict]:
    meta = await get_collection_meta(collection)
    if meta is None:
        raise LookupError(f"collection {collection} not found")

    s = get_settings()
    k = top_k or s.kb_default_top_k

    qvec = await ollama_client.embeddings(query, model=meta["model"])
    client = get_qdrant()
    qfilter = _build_qdrant_filter(filter_)
    # query_points는 1.10+ API. legacy search() 도 동일 동작.
    res = await client.query_points(
        collection_name=collection,
        query=qvec,
        limit=k,
        with_payload=True,
        query_filter=qfilter,
    )
    points = getattr(res, "points", res)  # 일부 클라이언트 버전 호환
    hits = []
    for p in points:
        payload = p.payload or {}
        hits.append({
            "id": str(p.id),
            "score": float(p.score),
            "text": payload.get("text", ""),
            "metadata": payload.get("metadata", {}),
        })
    return hits


async def delete_item(collection: str, point_id: str) -> bool:
    meta = await get_collection_meta(collection)
    if meta is None:
        raise LookupError(f"collection {collection} not found")
    client = get_qdrant()
    await client.delete(collection_name=collection, points_selector=[point_id])
    return True


async def collection_stats(collection: str) -> dict:
    meta = await get_collection_meta(collection)
    if meta is None:
        raise LookupError(f"collection {collection} not found")
    client = get_qdrant()
    info = await client.get_collection(collection_name=collection)
    return {
        **meta,
        "points_count": getattr(info, "points_count", None),
        "vectors_count": getattr(info, "vectors_count", None),
        "status": str(getattr(info, "status", "")),
    }


async def ping() -> bool:
    """Qdrant 연결 확인 — /health/deep 용. _PING_TIMEOUT 초 안에 응답 없으면 False."""
    try:
        await asyncio.wait_for(get_qdrant().get_collections(), timeout=_PING_TIMEOUT)
        return True
    except Exception:
        return False
