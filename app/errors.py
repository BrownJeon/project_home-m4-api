"""업스트림(httpx) 예외 → 판별 가능한 HTTP 상태코드·바디 매핑 (task-002 R2).

왜 라우트 try/except 가 아니라 add_exception_handler 인가:
  이번 사고의 본질은 "`/v1/chat` **한 곳에서** 예외 처리가 누락돼 ReadTimeout 이
  500 으로 나갔다"는 것이다(실증 16건). 라우트마다 try/except 를 흩뿌리면
  `/v1/generate`·`/v1/analyze/*`·`/v1/embed`·`/v1/models`·`/v1/kb/*` 어딘가에서
  또 누락된다. 앱 전역에 한 번 등록해 누락 자체를 구조적으로 불가능하게 만든다.

상태코드 매핑:
  ReadTimeout / WriteTimeout / TimeoutException  → 504  upstream_timeout
  ConnectError / ConnectTimeout                  → 503  upstream_unavailable
  PoolTimeout                                    → 503  gateway_saturated
  HTTPStatusError                                → 502  upstream_error
  그 외 RequestError(NetworkError·ProtocolError) → 502  upstream_request_failed

바디는 FastAPI 관례(`{"detail": ...}`)를 유지하고 detail 안에 판별 구조를 넣는다.
`detail.error` 가 클라이언트가 문자열 매칭할 안정적 식별자다.

보안: 트레이스백·내부 호스트 URL·업스트림 응답 본문을 바디에 담지 않는다.
`endpoint` 는 업스트림 **경로만**(예: `/api/chat`) 노출한다.
로깅은 traceback 대신 한 줄 구조화 로그 — stderr.log 9MB 의 상당수가 traceback 이었다.
"""
from __future__ import annotations

import logging

import httpx
from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

# 클라이언트가 문자열 매칭할 안정적 식별자. 변경 시 README 표·클라이언트 동시 갱신 필요.
ERROR_UPSTREAM_TIMEOUT = "upstream_timeout"
ERROR_UPSTREAM_UNAVAILABLE = "upstream_unavailable"
ERROR_GATEWAY_SATURATED = "gateway_saturated"
ERROR_UPSTREAM_ERROR = "upstream_error"
ERROR_UPSTREAM_REQUEST_FAILED = "upstream_request_failed"


def _request_of(exc: Exception) -> httpx.Request | None:
    """httpx 예외에서 Request 회수. `.request` 는 미설정 시 RuntimeError 를 던진다."""
    try:
        return exc.request  # type: ignore[attr-defined]
    except Exception:
        return None


def _endpoint(exc: Exception) -> str | None:
    """업스트림 경로만 반환. host·port·query 는 내부 정보라 노출하지 않는다."""
    req = _request_of(exc)
    if req is None:
        return None
    try:
        return req.url.path
    except Exception:
        return None


def _effective_read_timeout(exc: Exception) -> float | None:
    """실제로 적용된 read 타임아웃. httpx 가 request.extensions 에 넣어준다."""
    req = _request_of(exc)
    if req is None:
        return None
    try:
        value = (req.extensions or {}).get("timeout", {}).get("read")
    except Exception:
        return None
    return float(value) if isinstance(value, (int, float)) else None


def _json(
    status_code: int,
    error: str,
    message: str,
    *,
    endpoint: str | None = None,
    timeout_seconds: float | None = None,
    upstream_status: int | None = None,
) -> JSONResponse:
    detail: dict = {"error": error, "message": message}
    if timeout_seconds is not None:
        detail["timeout_seconds"] = timeout_seconds
    if upstream_status is not None:
        detail["upstream_status"] = upstream_status
    if endpoint is not None:
        detail["endpoint"] = endpoint
    return JSONResponse(status_code=status_code, content={"detail": detail})


def _log(event: str, request: Request, exc: Exception, **fields) -> None:
    parts = " ".join(f"{k}={v}" for k, v in fields.items() if v is not None)
    logger.warning(
        "%s route=%s exc=%s %s",
        event, request.url.path, type(exc).__name__, parts,
    )


async def _handle_timeout(request: Request, exc: Exception) -> JSONResponse:
    seconds = _effective_read_timeout(exc)
    endpoint = _endpoint(exc)
    _log("upstream.timeout", request, exc, endpoint=endpoint, timeout=seconds)
    hint = f"{seconds:g} seconds" if seconds is not None else "the configured timeout"
    return _json(
        504,
        ERROR_UPSTREAM_TIMEOUT,
        f"upstream service did not respond within {hint}. "
        "Retry with a smaller prompt, or raise the budget via the "
        "X-LLM-Read-Timeout request header (server-capped).",
        endpoint=endpoint,
        timeout_seconds=seconds,
    )


async def _handle_unavailable(request: Request, exc: Exception) -> JSONResponse:
    endpoint = _endpoint(exc)
    _log("upstream.unavailable", request, exc, endpoint=endpoint)
    return _json(
        503,
        ERROR_UPSTREAM_UNAVAILABLE,
        "upstream service is unreachable.",
        endpoint=endpoint,
    )


async def _handle_pool(request: Request, exc: Exception) -> JSONResponse:
    endpoint = _endpoint(exc)
    _log("gateway.saturated", request, exc, endpoint=endpoint)
    return _json(
        503,
        ERROR_GATEWAY_SATURATED,
        "gateway connection pool is saturated. Retry shortly.",
        endpoint=endpoint,
    )


async def _handle_status(request: Request, exc: httpx.HTTPStatusError) -> JSONResponse:
    upstream_status = exc.response.status_code if exc.response is not None else None
    endpoint = _endpoint(exc)
    # 업스트림 본문은 서버 로그에만 — 모델명·경로 등 내부 정보가 섞여 나올 수 있다.
    body_head = ""
    try:
        body_head = (exc.response.text or "")[:200].replace("\n", " ")
    except Exception:
        pass
    _log(
        "upstream.status", request, exc,
        endpoint=endpoint, upstream_status=upstream_status, body=repr(body_head),
    )
    return _json(
        502,
        ERROR_UPSTREAM_ERROR,
        "upstream service returned an error.",
        endpoint=endpoint,
        upstream_status=upstream_status,
    )


async def _handle_request_error(request: Request, exc: Exception) -> JSONResponse:
    endpoint = _endpoint(exc)
    _log("upstream.request_failed", request, exc, endpoint=endpoint)
    return _json(
        502,
        ERROR_UPSTREAM_REQUEST_FAILED,
        "upstream request failed before a complete response was received.",
        endpoint=endpoint,
    )


# Starlette 는 type(exc).__mro__ 순서로 핸들러를 찾는다 — 등록 순서와 무관하게
# 가장 구체적인 클래스가 이긴다. ConnectTimeout/PoolTimeout 은 TimeoutException 의
# 서브클래스지만 각자 등록돼 있어 504 가 아니라 503 으로 간다.
_HANDLERS: tuple[tuple[type[Exception], object], ...] = (
    (httpx.ConnectTimeout, _handle_unavailable),
    (httpx.ConnectError, _handle_unavailable),
    (httpx.PoolTimeout, _handle_pool),
    (httpx.TimeoutException, _handle_timeout),
    (httpx.HTTPStatusError, _handle_status),
    # 남은 RequestError 계열(ReadError·RemoteProtocolError 등) 포괄 — 500 으로 새지 않게.
    (httpx.RequestError, _handle_request_error),
)


# task-006: /observe/* 는 성공·오류 모두 no-store. 라우터 의존성이 단 헤더는 검증 오류(422)
# 응답에 붙지 않으므로 여기서 보강한다. 다른 경로의 422 는 FastAPI 기본 응답 그대로.
_NO_STORE_PREFIX = "/observe/"


async def _handle_validation(request: Request, exc: RequestValidationError):
    response = await request_validation_exception_handler(request, exc)
    if request.url.path.startswith(_NO_STORE_PREFIX):
        response.headers["Cache-Control"] = "no-store"
    return response


def install_error_handlers(app: FastAPI) -> None:
    for exc_type, handler in _HANDLERS:
        app.add_exception_handler(exc_type, handler)  # type: ignore[arg-type]
    app.add_exception_handler(RequestValidationError, _handle_validation)  # type: ignore[arg-type]
