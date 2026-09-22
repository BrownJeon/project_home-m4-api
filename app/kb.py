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

정합성(task-005):
- Redis 메타와 Qdrant 컬렉션은 별개 저장소라 한쪽만 남는 "고아" 상태가 생길 수 있다.
  삭제는 Qdrant 가 성공(또는 이미 없음)일 때만 메타를 지우고, 그 밖의 실패는 삼키지 않는다.
- 메타 없이 Qdrant 에만 남은 컬렉션은 `delete_collection(force=True)` 로만 정리한다.
  dim·모델을 알 수 없는 컬렉션을 "입양"하면 벡터 의미가 깨지므로 재생성을 강제한다.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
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

logger = logging.getLogger(__name__)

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


# ---------- Qdrant 오류 처리 ----------

class KbQdrantError(RuntimeError):
    """Qdrant 연산 실패 — 라우트가 502 로 내보내는 판별 가능한 오류.

    메시지에 내부 호스트·URL·업스트림 본문을 담지 않는다(task-002 R2). qdrant-client 예외
    문자열에는 raw response content 가 섞여 나오므로 원문은 서버 로그에만 남기고,
    클라이언트에는 `연산 + 예외종류 + 업스트림 status` 만 준다.
    """

    def __init__(self, operation: str, exc: Exception):
        self.operation = operation
        self.exc_name = type(exc).__name__
        self.status_code = getattr(exc, "status_code", None)
        detail = f"qdrant {operation} failed ({self.exc_name}"
        if isinstance(self.status_code, int):
            detail += f", upstream_status={self.status_code}"
        super().__init__(detail + ")")


class OrphanCollectionError(ValueError):
    """Redis 메타는 없는데 Qdrant 에 같은 이름의 컬렉션이 남아 있는 상태.

    ValueError 를 상속해 기존 생성 라우트의 409 경로를 그대로 타되, 메시지로 복구 방법을
    알린다. 이 상태에서는 생성(409)·upsert(404) 어느 쪽도 불가능해 클라이언트가 막힌다.
    """

    def __init__(self, name: str):
        self.name = name
        super().__init__(
            f"qdrant collection exists without metadata — "
            f"DELETE /v1/kb/collections/{name}?force=true then retry"
        )


def _is_qdrant_not_found(exc: Exception) -> bool:
    """컬렉션 없음(404/NotFound)은 삭제 관점에서 성공이다. 그 밖의 실패와 구분한다."""
    if getattr(exc, "status_code", None) == 404:
        return True
    msg = str(exc).lower()
    return "not found" in msg or "doesn't exist" in msg or "does not exist" in msg


def _log_qdrant_failure(operation: str, name: str, exc: Exception) -> None:
    # traceback 없이 한 줄 — stderr.log 비대화 방지(task-002 R2). 원문은 여기에만 남는다.
    logger.warning(
        "kb.qdrant_failed op=%s collection=%s exc=%s detail=%s",
        operation, name, type(exc).__name__, repr(str(exc)[:200].replace("\n", " ")),
    )


async def qdrant_collection_exists(name: str) -> bool:
    """Qdrant 쪽 실존 여부. 조회 자체가 실패하면 KbQdrantError 로 올린다(추정 금지).

    `collection_exists()`(REST `/collections/{n}/exists`) 대신 목록 조회를 쓴다 —
    운영 M4 에서 실제로 검증된 Qdrant 호출은 `get_collections()`(/health/deep 의 ping)뿐이고,
    컬렉션 수가 수십 규모라 비용 차이가 없다. 버전 의존성을 만들지 않는 쪽을 택했다.
    """
    try:
        res = await get_qdrant().get_collections()
    except Exception as exc:
        _log_qdrant_failure("get_collections", name, exc)
        raise KbQdrantError("collection_lookup", exc) from exc
    return any(c.name == name for c in getattr(res, "collections", []) or [])


async def _qdrant_delete_collection(name: str) -> bool:
    """Qdrant 컬렉션 삭제. 반환값은 "실제로 지웠는지".

    없으면 False(성공으로 간주), 그 밖의 실패는 KbQdrantError 로 올린다 —
    여기서 삼키면 Redis 메타만 지워져 고아 컬렉션이 생긴다(task-005 의 원인).
    """
    if not await qdrant_collection_exists(name):
        return False
    try:
        await get_qdrant().delete_collection(collection_name=name)
    except Exception as exc:
        if _is_qdrant_not_found(exc):
            return False  # 조회~삭제 사이에 사라진 경우
        _log_qdrant_failure("delete_collection", name, exc)
        raise KbQdrantError("delete_collection", exc) from exc
    return True


# ---------- Collection ----------

async def create_collection(name: str, model: Optional[str] = None) -> dict:
    """컬렉션 생성. 모델·dim은 영구 고정. 이미 존재하면 ValueError."""
    s = get_settings()
    model = model or s.kb_default_embed_model
    r = get_redis()

    if await r.exists(f"kbcoll:{name}"):
        raise ValueError(f"collection {name} already exists")

    # 0) 고아 감지 — 메타는 없지만 Qdrant 에 같은 이름이 있으면 생성은 409 로 실패한다.
    #    dim 측정(Ollama 호출) 전에 잘라 불필요한 임베딩 호출을 막고, 모호한 409 대신
    #    force 삭제 경로를 알려준다(task-005).
    if await qdrant_collection_exists(name):
        raise OrphanCollectionError(name)

    # 1) 임베딩 1회 호출로 dim 측정 — 모델별 차원이 다름 (nomic-embed-text=768 등)
    sample = await ollama_client.embeddings("dimension probe", model=model)
    dim = len(sample)
    if dim == 0:
        raise RuntimeError(f"embedding model {model} returned empty vector")

    # 2) Qdrant 컬렉션 생성 — 실패 시 메타를 남기지 않는다(고아 방지). 예외 원문에는
    #    업스트림 응답 본문이 섞이므로 KbQdrantError 로 감싸 로그에만 남긴다.
    try:
        await get_qdrant().create_collection(
            collection_name=name,
            vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
        )
    except Exception as exc:
        _log_qdrant_failure("create_collection", name, exc)
        raise KbQdrantError("create_collection", exc) from exc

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


async def delete_collection(name: str, force: bool = False) -> dict:
    """컬렉션 삭제. Qdrant 먼저, 성공했을 때만 Redis 메타를 정리한다.

    반환: {"deleted_qdrant": bool, "deleted_meta": bool}
    - Qdrant 삭제가 실패하면 KbQdrantError 를 올리고 **메타는 남긴다** — 메타만 지우면
      생성(409)·upsert(404) 모두 막히는 고아 상태가 된다(task-005).
    - force=False 이고 메타가 없으면 LookupError (기존 404 동작 유지).
    - force=True 면 메타 없이 Qdrant 에만 남은 고아도 지운다. 양쪽 다 없으면 LookupError.
    """
    r = get_redis()
    has_meta = bool(await r.exists(f"kbcoll:{name}"))
    if not has_meta and not force:
        raise LookupError(f"collection {name} not found")

    deleted_qdrant = await _qdrant_delete_collection(name)

    deleted_meta = False
    if has_meta:
        pipe = r.pipeline()
        pipe.delete(f"kbcoll:{name}")
        pipe.srem("kbindex", name)
        await pipe.execute()
        deleted_meta = True

    if not deleted_meta and not deleted_qdrant:
        # force 인데 양쪽 모두 없음 — 지울 것이 없다
        raise LookupError(f"collection {name} not found")

    return {"deleted_qdrant": deleted_qdrant, "deleted_meta": deleted_meta}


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
