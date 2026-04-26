"""응답 캐시 — Redis 기반.

키 스키마:
  cache:<sha256(method|path|json.dumps(body, sort_keys=True))>

정책:
- `RESPONSE_CACHE_TTL=0` (기본) → 모든 호출에서 우회. 코드는 그대로 통과.
- 결정적 응답(임베딩)에만 적용. chat/generate/analyze 같은 비결정적 응답에는 사용하지 말 것.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Optional

from .config import get_settings
from .store import get_redis


def make_cache_key(method: str, path: str, body: Any) -> str:
    payload = f"{method.upper()}|{path}|{json.dumps(body, sort_keys=True, ensure_ascii=False)}"
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"cache:{digest}"


def cache_enabled() -> bool:
    return get_settings().response_cache_ttl > 0


async def get_cached(key: str) -> Optional[dict]:
    if not cache_enabled():
        return None
    raw = await get_redis().get(key)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return None


async def set_cached(key: str, value: dict) -> None:
    ttl = get_settings().response_cache_ttl
    if ttl <= 0:
        return
    await get_redis().set(key, json.dumps(value, ensure_ascii=False), ex=ttl)
