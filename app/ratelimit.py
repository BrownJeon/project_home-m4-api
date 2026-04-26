"""Redis 기반 sliding window rate limit (분 + 일 단위 카운터)."""
from __future__ import annotations

from datetime import datetime, timezone

from .store import get_redis


async def check_rate_limit(key: str, rpm: int, rpd: int) -> tuple[bool, int]:
    """
    Returns (allowed, retry_after_seconds)
    """
    r = get_redis()
    now = datetime.now(timezone.utc)
    minute_bucket = now.strftime("%Y%m%d%H%M")
    day_bucket = now.strftime("%Y%m%d")

    min_key = f"rl:min:{key}:{minute_bucket}"
    day_key = f"rl:day:{key}:{day_bucket}"

    pipe = r.pipeline()
    pipe.incr(min_key)
    pipe.expire(min_key, 90)
    pipe.incr(day_key)
    pipe.expire(day_key, 60 * 60 * 25)
    res = await pipe.execute()

    cur_min = int(res[0])
    cur_day = int(res[2])

    if cur_min > rpm:
        return False, 60 - now.second
    if cur_day > rpd:
        # 다음 day까지 남은 초
        seconds_left = (24 * 3600) - (now.hour * 3600 + now.minute * 60 + now.second)
        return False, seconds_left
    return True, 0
