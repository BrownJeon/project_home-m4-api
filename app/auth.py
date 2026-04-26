"""X-API-Key / X-Admin-Token 인증 의존성."""
from __future__ import annotations

from fastapi import Header, HTTPException, status

from .config import get_settings
from .ratelimit import check_rate_limit
from .store import get_api_key, incr_usage


async def require_api_key(
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> dict:
    if not x_api_key:
        raise HTTPException(status_code=401, detail="missing X-API-Key header")
    info = await get_api_key(x_api_key)
    if info is None or info["disabled"]:
        raise HTTPException(status_code=401, detail="invalid or disabled api key")

    allowed, retry_after = await check_rate_limit(x_api_key, info["rpm"], info["rpd"])
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
    await incr_usage(x_api_key)

    return {"key": x_api_key, **info}


def require_admin(
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> None:
    expected = get_settings().admin_token
    if not expected:
        raise HTTPException(status_code=503, detail="ADMIN_TOKEN not configured")
    if x_admin_token != expected:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="invalid admin token")
