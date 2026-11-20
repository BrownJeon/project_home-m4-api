"""X-API-Key / X-Admin-Token / X-Observer-Token 인증 의존성."""
from __future__ import annotations

import secrets

from fastapi import Header, HTTPException, Request, status
from redis.exceptions import RedisError

from .config import get_settings
from .ratelimit import check_rate_limit
from .store import (
    collection_in_manage_scope,
    collection_in_scope,
    get_api_key,
    incr_observer_rate,
    incr_usage,
    key_id_of,
)

# 관측 토큰 분당 상한 — 토큰이 새도 게이트웨이에 걸 수 있는 조회 부하를 묶어 둔다.
# TheAdmin 은 1분 주기 수집이라 60 이면 여유가 크다.
OBSERVER_RATE_LIMIT_PER_MIN = 60
# 무효 토큰 시도는 분당 상한 대상이 아니다(정상 수집기를 잠그는 DoS 수단이 되지 않게).
# 대신 토큰 자체를 온라인 대입이 불가능한 길이로 강제한다(openssl rand -hex 32 = 64자).
OBSERVER_TOKEN_MIN_LENGTH = 32
# app/metering.py 가 읽는 request.state 키. 관측 토큰 요청은 키 대신 이 값으로 집계한다.
OBSERVER_KEY_ID = "observer"


def _token_equals(given: str | None, expected: str) -> bool:
    if given is None:
        return False
    return secrets.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


async def require_api_key(
    request: Request,
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> dict:
    if not x_api_key:
        raise HTTPException(status_code=401, detail="missing X-API-Key header")
    info = await get_api_key(x_api_key)
    if info is None or info["disabled"]:
        raise HTTPException(status_code=401, detail="invalid or disabled api key")
    # 유효 키만 식별자를 남긴다 — 무효 키까지 해시하면 임의 값으로 계량 필드를 무한히 늘릴 수 있다.
    # rate limit 판정 전에 남겨야 429 가 어느 키의 것인지 집계된다.
    request.state.key_id = key_id_of(x_api_key)

    allowed, retry_after = await check_rate_limit(x_api_key, info["rpm"], info["rpd"])
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="rate limit exceeded",
            headers={"Retry-After": str(retry_after)},
        )
    await incr_usage(x_api_key)

    return {"key": x_api_key, **info}


def assert_collection_scope(key_info: dict, collection: str) -> None:
    """라우트 핸들러에서 컬렉션 접근 권한 검증.

    위반 시 403. 호출 측은 require_api_key 의존성 결과를 그대로 넘기면 됨.
    """
    scopes = key_info.get("allowed_collections") or ["*"]
    if not collection_in_scope(collection, scopes):
        raise HTTPException(
            status_code=403,
            detail=f"api key not allowed to access collection '{collection}'",
        )


def require_admin(
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
) -> None:
    expected = get_settings().admin_token
    if not expected:
        raise HTTPException(status_code=503, detail="ADMIN_TOKEN not configured")
    if not _token_equals(x_admin_token, expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="invalid admin token")


async def require_kb_manager(
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
) -> dict:
    """KB 컬렉션 관리(생성·삭제·필터 삭제) 인증 — task-014.

    - `X-Admin-Token` 헤더가 있으면 관리자 검사만 한다(현행 동작, 잘못된 토큰 403).
    - 없고 `X-API-Key` 가 있으면 키 인증 뒤 `manage_collections` 플래그를 본다(없으면 403).
      무효·회수된 키도 403(자격 없음 기준선과 같게), 분당·일 상한 초과는 429.
      컬렉션 이름이 키의 접두사 범위 안인지는 이름을 아는 핸들러가 `assert_manage_scope` 로 검사한다.
    - 둘 다 없으면 현행 `require_admin` 과 같은 응답(503 미설정 / 403).
    반환: {"actor": "admin"} 또는 {"actor": "key", ...키 정보}.
    """
    if x_admin_token is not None:
        require_admin(x_admin_token)
        return {"actor": "admin"}
    if x_api_key is not None:
        try:
            info = await require_api_key(request, x_api_key)
        except HTTPException as exc:
            # 관리 라우트의 거부는 자격 없음과 같은 403 으로 통일한다 — 원래 관리자 전용이던 라우트라
            # 무효·회수된 키가 401 로 갈리면 "자격 없음 = 기준선" 불변식(test_qa_task006)이 깨진다.
            # 429(Retry-After)·503 등 인증 실패가 아닌 응답은 그대로 올린다.
            if exc.status_code == status.HTTP_401_UNAUTHORIZED:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="invalid admin token or api key",
                ) from exc
            raise
        if not info.get("manage_collections"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="api key not allowed to manage collections",
            )
        return {"actor": "key", "key_id": key_id_of(x_api_key), **info}
    require_admin(None)  # 503 또는 403 을 올린다
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="invalid admin token")


def assert_manage_scope(actor: dict, collection: str) -> None:
    """관리 대상 컬렉션이 키의 접두사 범위 안인지 — 관리자는 통과. 위반 403."""
    if actor.get("actor") == "admin":
        return
    if not collection_in_manage_scope(collection, actor.get("allowed_collections") or []):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"api key not allowed to manage collection '{collection}'",
        )


async def require_observer(
    request: Request,
    x_observer_token: str | None = Header(default=None, alias="X-Observer-Token"),
) -> None:
    """읽기 전용 관측 경로(/observe/*) 전용. 관리자 토큰으로는 열리지 않는다.

    검사 순서: 미설정 503 → 32자 미만 503 → ADMIN_TOKEN 과 같음 503 → 헤더 없음 401
    → 불일치 403 → 분당 상한 429. 길이 검사는 관리자 토큰에는 적용하지 않는다(기존 동작 유지).
    """
    def deny(code: int, detail: str, **headers: str) -> HTTPException:
        return HTTPException(status_code=code, detail=detail, headers={"Cache-Control": "no-store", **headers})

    s = get_settings()
    expected = s.observer_token
    if not expected:
        raise deny(503, "OBSERVER_TOKEN not configured")
    if len(expected) < OBSERVER_TOKEN_MIN_LENGTH:
        raise deny(503, f"OBSERVER_TOKEN too short (min {OBSERVER_TOKEN_MIN_LENGTH} chars)")
    # 같은 값이면 관측 토큰이 새는 순간 관리자 권한이 함께 샌다 — 설정 실수를 첫 호출에서 드러낸다.
    if s.admin_token and _token_equals(expected, s.admin_token):
        raise deny(503, "OBSERVER_TOKEN must differ from ADMIN_TOKEN")
    if not x_observer_token:
        raise deny(401, "missing X-Observer-Token header")
    if not _token_equals(x_observer_token, expected):
        raise deny(status.HTTP_403_FORBIDDEN, "invalid observer token")
    request.state.key_id = OBSERVER_KEY_ID
    try:
        allowed, retry_after = await incr_observer_rate(OBSERVER_RATE_LIMIT_PER_MIN)
    except RedisError as exc:
        raise deny(503, "metrics store unavailable") from exc
    if not allowed:
        raise deny(429, "observer rate limit exceeded", **{"Retry-After": str(retry_after)})
