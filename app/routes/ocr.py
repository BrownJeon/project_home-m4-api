"""OCR 전용 진입점의 라우트 (task-013) — app/ocr_main.py 만 등록한다. :8000 앱(app/main.py)에는 없다.

POST /v1/ocr/image 처리 순서 (계약 §3-2·§4·§5·§6, C1 지적 1·2 반영):
  ① 출발 주소 허용 목록(request.client.host — X-Forwarded-For 는 보지 않는다, 서버는 proxy_headers=False) → 403
  ② require_api_key(X-API-Key, 분당·일 상한, 계량 key_id)                                             → 401/429
  ③ X-Request-Id 형식 · Content-Length 필수(청크 전송·0바이트 거부) · 20MB · X-OCR-Deadline-Ms        → 400/413
  ④ 처리 슬롯(동시 N, 대기 상한) — **본문을 읽기 전에** 잡는다                                         → 503 ocr_busy
  ⑤ 본문 스트림 읽기(누적 상한 + 수신 전체 시간 상한)                                                  → 413/408
  ⑥ 매직 바이트                                                                                        → 415
  ⑦ 도우미 실행(처리 상한 = min(서버 상한, X-OCR-Deadline-Ms))                                          → 계약 §5-1 / §5-3
     도우미 대기 중 클라이언트 연결이 끊기면 도우미 그룹을 종료하고 슬롯을 바로 돌려준다(C2 Codex 지적 2,
     로그 status=499 error=ocr_client_disconnected — 받을 사람이 없는 응답이라 계약 식별자는 아니다)

로그는 요청당 1줄, 계약 §8 의 허용 필드만(인식 글자·좌표·신뢰도·이미지·파일명·출발 주소 없음).
Cache-Control: no-store 는 app/ocr_main.py 의 바깥 ASGI 래퍼가 모든 응답에 붙인다.
"""
from __future__ import annotations

import asyncio
import logging
import math
import re
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.requests import ClientDisconnect

from ..auth import require_admin, require_api_key
from ..ocr import (
    ERROR_BAD_REQUEST,
    ERROR_BUSY,
    ERROR_FORBIDDEN_ORIGIN,
    ERROR_TOO_LARGE,
    ERROR_UNSUPPORTED,
    ERROR_UPLOAD_TIMEOUT,
    OcrError,
    OcrRuntime,
    sniff_format,
)
from ..store import get_redis

logger = logging.getLogger(__name__)

router = APIRouter()

SCHEMA_VERSION = 1
NOTICE_NO_TEXT = "NO_TEXT"
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9-]{26,36}$")
_DIGITS_RE = re.compile(r"^[0-9]{1,15}$")
_MB = 1024 * 1024
# 로그용 식별자 — 끊긴 클라이언트에게는 응답이 닿지 않으므로 계약 §5-3 표에는 넣지 않는다.
ERROR_CLIENT_DISCONNECTED = "ocr_client_disconnected"


def runtime_of(request: Request) -> OcrRuntime:
    return request.app.state.ocr


def _http(status: int, error: str, message: str, headers: dict[str, str] | None = None) -> HTTPException:
    return HTTPException(status_code=status, detail={"error": error, "message": message}, headers=headers)


def _fmt_ms(v: float | None) -> str:
    return "-" if v is None else f"{v:.1f}"


class _Ctx:
    """요청당 로그 1줄의 필드 — 계약 §8 의 허용 목록만 둔다."""

    __slots__ = ("request_id", "key_id", "status", "error", "fmt", "size_mb", "pixels", "lines",
                 "queue_ms", "recognize_ms", "total_ms", "exit_code", "active")

    def __init__(self) -> None:
        self.request_id = "-"
        self.key_id = "-"
        self.status = 500
        self.error = "-"
        self.fmt = "-"
        self.size_mb = "-"
        self.pixels = "-"
        self.lines = "-"
        self.queue_ms: float | None = None
        self.recognize_ms: float | None = None
        self.total_ms: float | None = None
        self.exit_code = "-"
        self.active = 0

    def emit(self) -> None:
        logger.info(
            "ocr.request request_id=%s key_id=%s status=%d error=%s format=%s size_mb=%s pixels=%s "
            "lines=%s queue_ms=%s recognize_ms=%s total_ms=%s exit=%s active=%d",
            self.request_id, self.key_id, self.status, self.error, self.fmt, self.size_mb, self.pixels,
            self.lines, _fmt_ms(self.queue_ms), _fmt_ms(self.recognize_ms), _fmt_ms(self.total_ms),
            self.exit_code, self.active,
        )


async def require_allowed_origin(request: Request) -> None:
    """① 출발 주소. 인증·Redis 보다 먼저 — 허용 밖 주소는 키 상한·계량 키를 건드리지도 못한다."""
    request.state.ocr_t0 = time.perf_counter()
    host = request.client.host if request.client else None
    if not runtime_of(request).origin_allowed(host):
        ctx = _Ctx()
        ctx.status, ctx.error = 403, ERROR_FORBIDDEN_ORIGIN
        ctx.emit()
        raise _http(403, ERROR_FORBIDDEN_ORIGIN, "client address is not allowed")


def _check_request_id(request: Request) -> str:
    rid = request.headers.get("x-request-id")
    if rid is None or not _REQUEST_ID_RE.match(rid):
        raise _http(400, ERROR_BAD_REQUEST, "X-Request-Id must be 26-36 characters of [A-Za-z0-9-]")
    return rid


def _check_content_length(request: Request, max_bytes: int) -> int:
    if "transfer-encoding" in request.headers:
        raise _http(400, ERROR_BAD_REQUEST, "chunked transfer is not accepted; send Content-Length")
    raw = request.headers.get("content-length")
    if raw is None or not _DIGITS_RE.match(raw.strip()):
        raise _http(400, ERROR_BAD_REQUEST, "Content-Length header is required")
    length = int(raw.strip())
    if length == 0:
        raise _http(400, ERROR_BAD_REQUEST, "request body is empty")
    if length > max_bytes:
        raise _http(413, ERROR_TOO_LARGE, f"image exceeds {max_bytes} bytes")
    return length


def _effective_timeout(request: Request, server_max: float) -> float:
    raw = request.headers.get("x-ocr-deadline-ms")
    if raw is None:
        return server_max
    if not _DIGITS_RE.match(raw.strip()) or int(raw.strip()) == 0:
        raise _http(400, ERROR_BAD_REQUEST, "X-OCR-Deadline-Ms must be a positive integer")
    # 클라이언트는 서버 상한을 줄이기만 할 수 있다.
    return min(server_max, int(raw.strip()) / 1000.0)


async def _read_body(request: Request, expected: int, max_bytes: int, timeout: float) -> bytearray:
    buf = bytearray()

    async def consume() -> None:
        async for chunk in request.stream():
            if len(buf) + len(chunk) > min(expected, max_bytes):
                raise _http(413, ERROR_TOO_LARGE, f"image exceeds {max_bytes} bytes")
            buf.extend(chunk)

    try:
        await asyncio.wait_for(consume(), timeout)
    except TimeoutError:
        raise _http(408, ERROR_UPLOAD_TIMEOUT, "request body was not received within the time limit") from None
    except ClientDisconnect:
        raise _http(400, ERROR_BAD_REQUEST, "client disconnected before the body was complete") from None
    if len(buf) != expected:
        raise _http(400, ERROR_BAD_REQUEST, "request body length does not match Content-Length")
    return buf


async def _acquire_slot(rt: OcrRuntime) -> float:
    """처리 슬롯을 잡고 대기 시간(ms)을 돌려준다. 대기 상한 초과는 503 ocr_busy."""
    wait = rt.settings.ocr_queue_wait_seconds
    started = time.perf_counter()
    try:
        await asyncio.wait_for(rt.slots.acquire(), wait)
    except TimeoutError:
        raise _http(
            503, ERROR_BUSY, "ocr processing slots are busy",
            headers={"Retry-After": str(max(1, int(math.ceil(wait))))},
        ) from None
    return (time.perf_counter() - started) * 1000.0


class _ClientGone(Exception):
    pass


async def _wait_disconnect(request: Request) -> None:
    """본문을 다 읽은 뒤의 receive() 는 연결이 끊기거나 응답이 끝날 때까지 기다린다(uvicorn·ASGI 규칙).
    끊김이면 돌아오고, 그 밖의 메시지면 더 감시하지 않고 취소될 때까지 잠든다(바쁜 반복 없음)."""
    message = await request.receive()
    if message.get("type") == "http.disconnect":
        return
    await asyncio.Event().wait()


async def _run_watching_disconnect(request: Request, rt: OcrRuntime, body: bytearray, timeout: float):
    """도우미 실행과 연결 끊김 감시를 경합시킨다. 끊기면 도우미 작업을 취소한다 —
    app/ocr.run_process 의 취소 경로가 도우미 프로세스 그룹을 SIGKILL 하고 회수한다."""
    helper = asyncio.ensure_future(rt.helper.run(body, timeout=timeout))
    watcher = asyncio.ensure_future(_wait_disconnect(request))
    try:
        done, _ = await asyncio.wait({helper, watcher}, return_when=asyncio.FIRST_COMPLETED)
        if helper in done:
            return helper.result()
        raise _ClientGone
    finally:
        for task in (helper, watcher):
            if not task.done():
                task.cancel()
        await asyncio.gather(helper, watcher, return_exceptions=True)


def _from_ocr_error(exc: OcrError) -> HTTPException:
    headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
    return _http(exc.status, exc.error, exc.message, headers)


@router.post("/v1/ocr/image", dependencies=[Depends(require_allowed_origin)])
async def ocr_image(request: Request, key_info: dict = Depends(require_api_key)) -> JSONResponse:
    rt = runtime_of(request)
    s = rt.settings
    t0 = getattr(request.state, "ocr_t0", None) or time.perf_counter()
    ctx = _Ctx()
    key_id = getattr(request.state, "key_id", None)
    ctx.key_id = key_id if isinstance(key_id, str) and key_id else "-"
    ctx.active = rt.active
    try:
        rid = _check_request_id(request)
        ctx.request_id = rid
        length = _check_content_length(request, s.ocr_max_body_bytes)
        ctx.size_mb = str(length // _MB)
        timeout = _effective_timeout(request, s.ocr_process_timeout_seconds)

        ctx.queue_ms = await _acquire_slot(rt)
        try:
            body = await _read_body(request, length, s.ocr_max_body_bytes, s.ocr_upload_timeout_seconds)
            fmt = sniff_format(body)
            if fmt is None:
                raise _http(415, ERROR_UNSUPPORTED, "image format is not supported")
            ctx.fmt = fmt
            rt.active += 1
            ctx.active = rt.active
            try:
                result, rc = await _run_watching_disconnect(request, rt, body, timeout)
            finally:
                rt.active -= 1
                del body
        finally:
            rt.slots.release()

        ctx.exit_code = str(rc)
        image = result["image"]
        lines = result["lines"]
        ctx.pixels = f"{image['pixel_width']}x{image['pixel_height']}"
        ctx.lines = str(len(lines))
        ctx.recognize_ms = result["recognize_ms"]
        total_ms = (time.perf_counter() - t0) * 1000.0
        ctx.total_ms = total_ms
        ctx.status = 200
        return JSONResponse({
            "schema_version": SCHEMA_VERSION,
            "request_id": rid,
            "engine": result["engine"],
            "image": image,
            "lines": lines,
            "line_count": len(lines),
            "notices": [] if lines else [NOTICE_NO_TEXT],
            "timing_ms": {
                "queue": round(ctx.queue_ms, 1),
                "recognize": round(result["recognize_ms"], 1),
                "total": round(total_ms, 1),
            },
        })
    except _ClientGone:
        # 응답을 받을 클라이언트가 없다 — 로그 1줄(finally)만 남기고 고정 응답으로 끝낸다.
        ctx.status, ctx.error = 499, ERROR_CLIENT_DISCONNECTED
        raise _http(499, ERROR_CLIENT_DISCONNECTED, "client disconnected during processing") from None
    except OcrError as exc:
        ctx.status, ctx.error = exc.status, exc.error
        if exc.exit_code is not None:
            ctx.exit_code = str(exc.exit_code)
        raise _from_ocr_error(exc) from None
    except HTTPException as exc:
        ctx.status = exc.status_code
        detail = exc.detail
        ctx.error = detail.get("error", "-") if isinstance(detail, dict) else "-"
        raise
    finally:
        if ctx.total_ms is None:
            ctx.total_ms = (time.perf_counter() - t0) * 1000.0
        ctx.emit()


@router.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@router.get("/health/deep", dependencies=[Depends(require_allowed_origin)])
async def deep_health(request: Request) -> dict:
    """Redis(인증·상한·계량 저장소)와 도우미 상태. Vision 은 돌리지 않는다(자체 시험은 관리자 경로).

    인증은 두지 않지만 /v1/ocr/image 와 같은 출발 주소 허용 목록을 적용한다(Reviewer L1) — 허용 밖은 403
    ocr_forbidden_origin 이고 Redis ping 도 하지 않는다. /health(liveness)는 워치독·앱 회로 차단기용이라 열어 둔다.
    """
    out: dict = {"redis": False}
    try:
        await get_redis().ping()
        out["redis"] = True
    except Exception:  # noqa: BLE001
        pass
    st = await runtime_of(request).helper.status()
    out["ocr"] = {
        "helper_present": st.present,
        "helper_version": st.version,
        "helper_sha256_ok": st.sha256_ok,
    }
    return out


@router.post("/admin/ocr/self-test", dependencies=[Depends(require_allowed_origin), Depends(require_admin)])
async def ocr_self_test(request: Request) -> dict:
    """내장 합성 이미지 1장을 실제 Vision 으로 읽는다. 결과는 일치 여부·개수만(글자 원문 없음)."""
    rt = runtime_of(request)
    t0 = time.perf_counter()
    queue_ms = await _acquire_slot(rt)
    try:
        rt.active += 1
        try:
            result = await rt.helper.self_test(timeout=rt.settings.ocr_process_timeout_seconds)
        finally:
            rt.active -= 1
    except OcrError as exc:
        logger.info("ocr.self_test status=%d error=%s exit=%s", exc.status, exc.error, exc.exit_code)
        raise _from_ocr_error(exc) from None
    finally:
        rt.slots.release()
    total_ms = (time.perf_counter() - t0) * 1000.0
    logger.info(
        "ocr.self_test status=200 ok=%d matched=%d expected=%d lines=%d exit=%d",
        int(result["ok"]), result["matched"], result["expected"], result["line_count"], result["exit_code"],
    )
    return {
        "ok": result["ok"],
        "expected": result["expected"],
        "matched": result["matched"],
        "line_count": result["line_count"],
        "helper_version": result["helper_version"],
        "timing_ms": {
            "queue": round(queue_ms, 1),
            "recognize": None if result["recognize_ms"] is None else round(result["recognize_ms"], 1),
            "total": round(total_ms, 1),
        },
    }
