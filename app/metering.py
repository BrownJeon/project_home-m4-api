"""요청 계량 (task-006) — 키·라우트·상태 등급별 호출 수와 지연.

Redis 키 스키마 (날짜는 UTC, 기존 usage:<key>:<day> 와 같은 기준, 둘 다 TTL 90일):
  metr:<YYYY-MM-DD>      hash  "<key_id>|<METHOD> <route>|<class>"     → 호출 수
                               "<key_id>|<METHOD> <route>|<class>|ms"  → 지연 합(ms, float)
  metr:max:<YYYY-MM-DD>  zset  member "<key_id>|<METHOD> <route>|<class>", score = 최대 지연(ms)
                               ZADD GT 로 원자적 최대값 갱신(Lua 불필요, Redis ≥ 6.2).
                               GT 를 거부하는 Redis 면 그 날은 max 만 건너뛰고 카운트·합은 계속 기록

  key_id : 유효 X-API-Key 면 sha256(key) 앞 12자, 관측 토큰이면 "observer", 그 외 "-"
  route  : 라우트 템플릿(/v1/kb/{collection}/search). 실제 경로의 컬렉션·파일 이름은 남기지 않는다.
           매칭 안 된 경로는 "(unmatched)"
  class  : 2xx·3xx·4xx·5xx, 429 는 4xx 와 따로 "429"

지연 = 미들웨어 진입 → 응답 시작(http.response.start) 까지. 스트리밍·파일 응답도 본문 전송
시간(클라이언트 수신 속도)은 넣지 않는다. 기록은 응답을 다 보낸 뒤 하므로 Redis 왕복이
응답 지연에 더해지지 않는다. 기록 실패는 원 요청에 영향을 주지 않는다(로그만).

Redis 가 멈춘 동안의 자원 묶음 (task-006 Reviewer·Codex C2):
  쓰기 1건은 최대 WRITE_TIMEOUT_SECONDS 동안 Redis 연결·태스크를 붙잡는다. 상한이 없으면
  동시 요청 수만큼 연결이 쌓여 fd 가 고갈되고 /health 까지 실패한다(워치독 재기동으로 번짐).
  → 동시 쓰기 MAX_INFLIGHT_WRITES 개 상한 + 연속 실패 BREAKER_FAILURES 회면 BREAKER_OPEN_SECONDS
    동안 쓰기 시도 자체를 건너뛰는 회로 차단기. 건너뛴 수는 실패 로그의 dropped= 로 남긴다.
요청 본문·쿼리·헤더 값은 기록하지 않는다.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timezone

from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import ResponseError
from redis.exceptions import TimeoutError as RedisTimeoutError

from . import store

logger = logging.getLogger(__name__)

TTL_SECONDS = 60 * 60 * 24 * 90
NO_KEY = "-"
UNMATCHED = "(unmatched)"
# 계량 쓰기가 Redis 지연에 묶여 요청 코루틴을 오래 붙잡지 않게 한다.
WRITE_TIMEOUT_SECONDS = 1.0
# Redis 장애 동안 요청마다 한 줄씩 쌓이면 stderr.log 가 금방 부푼다 — 이 간격으로 한 줄만.
_LOG_INTERVAL_SECONDS = 60.0

# 메서드는 클라이언트가 임의 문자열로 보낼 수 있다 — 표준 외는 하나로 묶어 필드 수를 묶어 둔다.
_KNOWN_METHODS = frozenset({"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"})

MAX_INFLIGHT_WRITES = 32
BREAKER_FAILURES = 3
BREAKER_OPEN_SECONDS = 10.0

_last_log = 0.0
_suppressed = 0
_inflight = 0
_consecutive_failures = 0
_open_until = 0.0
_dropped = 0
_last_drop_log = 0.0
# ZADD GT 를 거부한 Redis(< 6.2)에서 그 날은 max 기록을 건너뛴다(카운트·합은 계속).
_max_unsupported_day: str | None = None

# 회로 차단기는 Redis 에 닿지 못한 실패만 센다. 서버가 명령을 거부한 오류(ResponseError)는
# Redis 가 살아 있다는 뜻이라 세지 않는다 — 세면 오래된 Redis 에서 계량 대부분이 유실된다(QA-006-1).
_OUTAGE_ERRORS = (RedisConnectionError, RedisTimeoutError, asyncio.TimeoutError, TimeoutError, OSError)


def _reset_state() -> None:
    """테스트 격리용 — 모듈 상태(로그 간격·차단기·동시 수·건너뛴 수)를 초기값으로."""
    global _last_log, _suppressed, _inflight, _consecutive_failures, _open_until, _dropped
    global _max_unsupported_day, _last_drop_log
    _max_unsupported_day = None
    _last_drop_log = 0.0
    _last_log = 0.0
    _suppressed = 0
    _inflight = 0
    _consecutive_failures = 0
    _open_until = 0.0
    _dropped = 0


def day_of(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")


def status_class(code: int) -> str:
    if code == 429:
        return "429"
    if 100 <= code <= 599:
        return f"{code // 100}xx"
    return "other"


def metric_field(key_id: str, method: str, route: str, cls: str) -> str:
    return f"{key_id}|{method} {route}|{cls}"


def route_template(scope: dict) -> str:
    route = scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) and path else UNMATCHED


def _method_of(scope: dict) -> str:
    m = str(scope.get("method", "")).upper()
    return m if m in _KNOWN_METHODS else "OTHER"


async def record(day: str, key_id: str, method: str, route: str, cls: str, ms: float) -> None:
    r = store.get_redis()
    field = metric_field(key_id, method, route, cls)
    ms = round(max(ms, 0.0), 3)
    global _max_unsupported_day
    with_max = _max_unsupported_day != day
    # transaction=False: 한 명령이 실패해도(예: 오래된 Redis 의 ZADD GT) 나머지는 반영된다.
    pipe = r.pipeline(transaction=False)
    pipe.hincrby(f"metr:{day}", field, 1)
    pipe.hincrbyfloat(f"metr:{day}", f"{field}|ms", ms)
    pipe.expire(f"metr:{day}", TTL_SECONDS)
    if with_max:
        pipe.zadd(f"metr:max:{day}", {field: ms}, gt=True)
        pipe.expire(f"metr:max:{day}", TTL_SECONDS)
    res = await pipe.execute(raise_on_error=False)
    errors = [x for x in res if isinstance(x, Exception)]
    if with_max and _is_gt_unsupported(res):
        # 플래그가 서기 전에 이미 with_max=True 로 나간 동시 쓰기들이 있다 — 로그는 하루 1줄만.
        if _max_unsupported_day != day:
            _max_unsupported_day = day
            logger.warning("metering_max_disabled reason=zadd_gt_rejected day=%s (Redis < 6.2?)", day)
        errors = [x for i, x in enumerate(res) if isinstance(x, Exception) and i != 3]
    if errors:
        raise errors[0]


def _is_gt_unsupported(res: list) -> bool:
    """ZADD … GT 만 문법 오류로 거부됐을 때만 '이 Redis 는 GT 미지원'으로 본다.

    READONLY·OOM·NOPERM 처럼 일시적이거나 다른 이유의 거부로 그 날 max 를 끄면, 장애가 풀린 뒤에도
    재기동 전까지 max 가 비게 된다 — 같은 파이프라인의 앞 명령들이 성공했는지까지 확인한다.
    """
    zadd = res[3]
    if not isinstance(zadd, ResponseError):
        return False
    if any(isinstance(x, Exception) for x in res[:3]):
        return False
    return "syntax" in str(zadd).lower()


def _log_failure(exc: BaseException) -> None:
    global _last_log, _suppressed, _dropped
    now = time.monotonic()
    if now - _last_log < _LOG_INTERVAL_SECONDS:
        _suppressed += 1
        return
    # 예외 메시지는 남기지 않는다 — Redis URL·호스트가 섞일 수 있다.
    logger.warning(
        "metering_write_failed error=%s suppressed=%d dropped=%d",
        type(exc).__name__, _suppressed, _dropped,
    )
    _last_log = now
    _suppressed = 0
    _dropped = 0


def _maybe_report_dropped() -> None:
    """실패가 없어도 건너뛴 쓰기가 있으면 1분 1줄로 알린다(QA-006-2 — 기동 직후 버스트 등)."""
    global _last_drop_log, _dropped
    if not _dropped:
        return
    now = time.monotonic()
    # 드롭 보고는 자기 시각만 쓴다 — _last_log 를 쓰면 바로 뒤따르는 실패 로그(원인 error=…)가 가려진다.
    # 최근 실패 로그가 있으면 그 줄이 dropped 를 함께 싣고 나가므로 따로 내지 않는다.
    if now - _last_drop_log < _LOG_INTERVAL_SECONDS or now - _last_log < _LOG_INTERVAL_SECONDS:
        return
    logger.warning("metering_dropped dropped=%d", _dropped)
    _last_drop_log = now
    _dropped = 0


def _note_success() -> None:
    global _consecutive_failures
    _consecutive_failures = 0


def _note_failure() -> None:
    global _consecutive_failures, _open_until
    _consecutive_failures += 1
    if _consecutive_failures >= BREAKER_FAILURES:
        # 열림 시간이 지나면 다음 요청이 다시 시도한다(반열림) — 성공하면 _note_success 로 닫힌다.
        _open_until = time.monotonic() + BREAKER_OPEN_SECONDS
        _consecutive_failures = 0


class MeteringMiddleware:
    """순수 ASGI 미들웨어. BaseHTTPMiddleware 는 스트리밍 응답을 버퍼링·래핑하므로 쓰지 않는다."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # 라우터가 scope 를 복사하더라도 의존성이 쓰는 state dict 는 같은 객체를 가리키게 한다.
        state = scope.setdefault("state", {})
        start = time.perf_counter()
        status_code: int | None = None
        latency_ms = 0.0

        async def send_wrapper(message):
            nonlocal status_code, latency_ms
            if message["type"] == "http.response.start" and status_code is None:
                status_code = int(message["status"])
                latency_ms = (time.perf_counter() - start) * 1000.0
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            # 응답 전에 터진 예외는 바깥 ServerErrorMiddleware 가 500 으로 내보낸다.
            if status_code is None:
                status_code = 500
                latency_ms = (time.perf_counter() - start) * 1000.0
            raise
        finally:
            if status_code is not None:
                await self._safe_record(scope, state, status_code, latency_ms)

    async def _safe_record(self, scope, state, status_code: int, latency_ms: float) -> None:
        global _inflight, _dropped
        if time.monotonic() < _open_until or _inflight >= MAX_INFLIGHT_WRITES:
            _dropped += 1
            _maybe_report_dropped()
            return
        _inflight += 1
        try:
            key_id = state.get("key_id") if isinstance(state, dict) else None
            await asyncio.wait_for(
                record(
                    day_of(),
                    key_id if isinstance(key_id, str) and key_id else NO_KEY,
                    _method_of(scope),
                    route_template(scope),
                    status_class(status_code),
                    latency_ms,
                ),
                WRITE_TIMEOUT_SECONDS,
            )
            _note_success()
            _maybe_report_dropped()
        except Exception as exc:  # noqa: BLE001 — 계량은 어떤 이유로도 원 요청을 깨면 안 된다
            if isinstance(exc, _OUTAGE_ERRORS):
                _note_failure()
            _log_failure(exc)
        finally:
            _inflight -= 1


# ---------------------------------------------------------------- 조회 (관측 경로용)

async def read_days(days: list[str]) -> dict[str, list[dict]]:
    """{day: [{key_id, route, status_class, count, total_ms, max_ms}]} — Redis 왕복 1회."""
    r = store.get_redis()
    pipe = r.pipeline(transaction=False)
    for d in days:
        pipe.hgetall(f"metr:{d}")
        pipe.zrange(f"metr:max:{d}", 0, -1, withscores=True)
    res = await pipe.execute()

    out: dict[str, list[dict]] = {}
    for i, d in enumerate(days):
        h: dict = res[2 * i] or {}
        maxes = {m: float(s) for m, s in (res[2 * i + 1] or [])}
        rows = []
        for field, val in h.items():
            if field.endswith("|ms"):
                continue
            parts = field.split("|")
            if len(parts) != 3:
                continue
            key_id, route, cls = parts
            rows.append({
                "key_id": key_id,
                "route": route,
                "status_class": cls,
                "count": int(val),
                "total_ms": float(h.get(f"{field}|ms", 0) or 0),
                "max_ms": round(maxes.get(field, 0.0), 1),
            })
        rows.sort(key=lambda x: (x["key_id"], x["route"], x["status_class"]))
        out[d] = rows
    return out
