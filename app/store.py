"""Redis 연결 + API key·rate limit 영속 데이터.

키 스키마:
  apikey:<key_value>   → hash {project, created_at, rpm, rpd, disabled}
  apikey:index         → set of all keys (관리용)
  rl:min:<key>:<minute_bucket> → counter (TTL 90s)
  rl:day:<key>:<day>           → counter (TTL 25h)
  usage:<key>:<day>            → counter (관리자 통계)
"""
from __future__ import annotations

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


def _new_key_value(prefix: str = "mk") -> str:
    return f"{prefix}_{secrets.token_urlsafe(32)}"


async def create_api_key(
    project: str,
    rpm: Optional[int] = None,
    rpd: Optional[int] = None,
) -> dict:
    s = get_settings()
    r = get_redis()
    key = _new_key_value()
    now = datetime.now(timezone.utc).isoformat()
    payload = {
        "project": project,
        "created_at": now,
        "rpm": str(rpm or s.default_rate_limit_per_min),
        "rpd": str(rpd or s.default_rate_limit_per_day),
        "disabled": "0",
    }
    pipe = r.pipeline()
    pipe.hset(f"apikey:{key}", mapping=payload)
    pipe.sadd("apikey:index", key)
    await pipe.execute()
    return {"key": key, **payload, "rpm": int(payload["rpm"]), "rpd": int(payload["rpd"])}


async def get_api_key(key: str) -> Optional[dict]:
    r = get_redis()
    data = await r.hgetall(f"apikey:{key}")
    if not data:
        return None
    return {
        "project": data.get("project", ""),
        "created_at": data.get("created_at", ""),
        "rpm": int(data.get("rpm", "0") or 0),
        "rpd": int(data.get("rpd", "0") or 0),
        "disabled": data.get("disabled", "0") == "1",
    }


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
            out.append({"key_preview": k[:8] + "..." + k[-4:], **info})
    return out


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
