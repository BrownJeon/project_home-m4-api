"""Redis 연결 + API key·rate limit 영속 데이터.

키 스키마:
  apikey:<key_value>   → hash {project, created_at, rpm, rpd, disabled, allowed_collections, key_id,
                                manage_collections}
  apikey:index         → set of all keys (관리용)
  rl:min:<key>:<minute_bucket> → counter (TTL 90s)
  rl:day:<key>:<day>           → counter (TTL 25h)
  usage:<key>:<day>            → counter (관리자 통계)
  rl:obs:<minute_bucket>       → counter (관측 토큰 분당 상한, TTL 90s)
  metr:<day> / metr:max:<day>  → 요청 계량 (app/metering.py 참조)

key_id (task-006): sha256(key) hex 앞 12자. 관측 경로·계량에서 키 원문 대신 쓰는 식별자.
발급 시 apikey 해시에 저장하고, 그 이전 키는 조회 때 계산한다(마이그레이션 불필요).

allowed_collections 정책 (B-7 Phase 1.5):
- 빈 문자열 또는 "*"  → 모든 컬렉션 허용 (하위호환, default)
- "news.*,signals.tradinginvest" → comma 구분, prefix wildcard 지원
- 매칭: 와일드카드 "*", prefix "<x>.*", exact 매치

manage_collections (task-014):
- "1" 이면 관리자 토큰 없이 **자기 접두사 범위 안에서만** KB 컬렉션 생성·삭제·필터 삭제 가능.
- 필드가 없거나 "0" 이면 불가(기존 키 전부) — 기존 키의 권한은 넓어지지 않는다.
- 발급 때 켜려면 allowed_collections 가 전부 "<접두사>.*" 꼴이어야 한다(admin 라우트가 검증).
  "*"·정확 이름 범위는 관리 권한을 주지 않는다(collection_in_manage_scope).
"""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import Optional

import redis.asyncio as redis_async

from .config import get_settings

_pool: Optional[redis_async.Redis] = None


def get_redis() -> redis_async.Redis:
    global _pool
    if _pool is None:
        _pool = redis_async.from_url(get_settings().redis_url, decode_responses=True)
    return _pool


def key_id_of(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]


def _new_key_value(prefix: str = "mk") -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


async def create_api_key(
    project: str,
    rpm: Optional[int] = None,
    rpd: Optional[int] = None,
    allowed_collections: Optional[list[str]] = None,
    manage_collections: bool = False,
) -> dict:
    s = get_settings()
    r = get_redis()
    key = _new_key_value()
    now = datetime.now(timezone.utc).isoformat()
    # allowed_collections: None 또는 빈 리스트 → "*" (전체 허용, 하위호환)
    scopes = allowed_collections if allowed_collections else ["*"]
    payload = {
        "project": project,
        "created_at": now,
        "rpm": str(rpm or s.default_rate_limit_per_min),
        "rpd": str(rpd or s.default_rate_limit_per_day),
        "disabled": "0",
        "allowed_collections": json.dumps(scopes, ensure_ascii=False),
        "key_id": key_id_of(key),
        "manage_collections": "1" if manage_collections else "0",
    }
    pipe = r.pipeline()
    pipe.hset(f"apikey:{key}", mapping=payload)
    pipe.sadd("apikey:index", key)
    await pipe.execute()
    out = {
        "key": key,
        "project": project,
        "created_at": now,
        "rpm": int(payload["rpm"]),
        "rpd": int(payload["rpd"]),
        "disabled": "0",
        "allowed_collections": scopes,
    }
    # 관리 키일 때만 필드를 보탠다 — 일반 키 발급 응답 형태는 그대로(test_admin_outputs_unchanged_by_key_id).
    if manage_collections:
        out["manage_collections"] = True
    return out


async def get_api_key(key: str) -> Optional[dict]:
    r = get_redis()
    data = await r.hgetall(f"apikey:{key}")
    if not data:
        return None
    raw_scopes = data.get("allowed_collections", "")
    try:
        scopes = json.loads(raw_scopes) if raw_scopes else ["*"]
    except json.JSONDecodeError:
        scopes = ["*"]
    if not scopes:  # 빈 리스트도 하위호환 = 전체 허용
        scopes = ["*"]
    return {
        "project": data.get("project", ""),
        "created_at": data.get("created_at", ""),
        "rpm": int(data.get("rpm", "0") or 0),
        "rpd": int(data.get("rpd", "0") or 0),
        "disabled": data.get("disabled", "0") == "1",
        "allowed_collections": scopes,
        # 필드 없음(task-014 이전 발급 키) = 관리 권한 없음
        "manage_collections": data.get("manage_collections", "0") == "1",
    }


def collection_in_scope(collection: str, allowed: list[str]) -> bool:
    """컬렉션 이름이 허용 scope 안에 있는지 검사.

    매칭 규칙:
    - "*"            → 항상 매치
    - "news.*"       → "news.macro", "news.us_market" 등 prefix 매치
    - "signals.x"    → exact 매치
    """
    for scope in allowed:
        if scope == "*":
            return True
        if scope.endswith(".*"):
            prefix = scope[:-1]  # "news." 유지 (마지막 *만 제거)
            if collection.startswith(prefix):
                return True
        elif scope == collection:
            return True
    return False


def is_manage_prefix_scope(scope: str) -> bool:
    """관리 권한을 줄 수 있는 범위인가 — "<접두사>.*" 꼴이고 접두사가 비어 있지 않다.

    "*"·".*"·정확 이름은 False. 접두사 문자는 컬렉션 이름 규칙과 같아야 한다.
    """
    if not scope.endswith(".*") or len(scope) <= 2:
        return False
    prefix = scope[:-2]
    return all(c.isascii() and (c.isalnum() or c in "_.-") for c in prefix)


def collection_in_manage_scope(collection: str, allowed: list[str]) -> bool:
    """키가 이 컬렉션을 **관리**(생성·삭제·필터 삭제)할 수 있는 범위인가.

    접근 범위(collection_in_scope)보다 좁다: "*"·정확 이름은 관리 근거가 되지 않고,
    접두사 범위 안이면서 접두사보다 긴 이름만 허용한다("secondbrain.dev." 자체는 불가).
    """
    for scope in allowed:
        if not is_manage_prefix_scope(scope):
            continue
        prefix = scope[:-1]  # "secondbrain.dev." — 마지막 '*' 만 제거
        if collection.startswith(prefix) and len(collection) > len(prefix):
            return True
    return False


async def disable_api_key(key: str) -> bool:
    r = get_redis()
    if not await r.exists(f"apikey:{key}"):
        return False
    await r.hset(f"apikey:{key}", "disabled", "1")
    return True


async def list_api_keys() -> list[dict]:
    r = get_redis()
    keys = await r.smembers("apikey:index")
    out = []
    for k in keys:
        info = await get_api_key(k)
        if info is not None:
            # 키 값은 일부만 노출 (전체 노출은 보안 위험)
            row = {"key_preview": k[:8] + "..." + k[-4:], **info}
            # 관리 키만 manage_collections 를 보인다 — 일반 키 목록 형태는 그대로(task-014).
            if not row.get("manage_collections"):
                row.pop("manage_collections", None)
            out.append(row)
    return out


async def list_keys_for_observer() -> list[dict]:
    """관측용 키 목록 — 키 원문·미리보기·컬렉션 이름을 담지 않는다."""
    r = get_redis()
    out = []
    for k in await r.smembers("apikey:index"):
        info = await get_api_key(k)
        if info is None:
            continue
        scopes = info["allowed_collections"]
        out.append({
            "key_id": key_id_of(k),
            "project": info["project"],
            "created_at": info["created_at"],
            "disabled": info["disabled"],
            "rpm": info["rpm"],
            "rpd": info["rpd"],
            "allowed_collections": "all" if "*" in scopes else len(scopes),
        })
    out.sort(key=lambda x: (x["project"], x["created_at"], x["key_id"]))
    return out


async def daily_calls_by_key_id(days: list[str]) -> dict[str, dict[str, int]]:
    """기존 usage:<key>:<day> 카운터를 key_id 기준으로 묶는다 → {day: {key_id: calls}}."""
    r = get_redis()
    keys = sorted(await r.smembers("apikey:index"))
    out: dict[str, dict[str, int]] = {d: {} for d in days}
    if not keys or not days:
        return out
    names = [f"usage:{k}:{d}" for d in days for k in keys]
    vals = await r.mget(names)
    i = 0
    for d in days:
        for k in keys:
            v = vals[i]
            i += 1
            if v:
                out[d][key_id_of(k)] = int(v)
    return out


async def incr_observer_rate(limit_per_min: int) -> tuple[bool, int]:
    """관측 토큰 요청 분당 상한. (허용 여부, Retry-After 초)."""
    r = get_redis()
    now = datetime.now(timezone.utc)
    bucket = f"rl:obs:{now.strftime('%Y%m%d%H%M')}"
    pipe = r.pipeline()
    pipe.incr(bucket)
    pipe.expire(bucket, 90)
    cur, _ = await pipe.execute()
    if int(cur) > limit_per_min:
        return False, 60 - now.second
    return True, 0


async def get_usage(key: str, day: str) -> int:
    r = get_redis()
    val = await r.get(f"usage:{key}:{day}")
    return int(val) if val else 0


async def incr_usage(key: str) -> None:
    r = get_redis()
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    pipe = r.pipeline()
    pipe.incr(f"usage:{key}:{day}")
    pipe.expire(f"usage:{key}:{day}", 60 * 60 * 24 * 90)  # 90일 보관
    await pipe.execute()
