"""task-006 — 요청 계량 미들웨어(app/metering.py).

라우트 템플릿만 기록되는지, 상태 등급·지연·TTL, Redis 장애 격리, 스트리밍 응답 처리.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError

from app import metering, store
from app.metering import MeteringMiddleware

SECRET_COLLECTION = "secret.alpha-77"


@pytest.fixture(autouse=True)
def _metering_state():
    """차단기·동시 수·로그 간격은 모듈 상태 — 테스트 사이에 새지 않게 앞뒤로 초기화."""
    metering._reset_state()
    yield
    metering._reset_state()


def _day() -> str:
    return metering.day_of()


async def _hash(fake_redis) -> dict:
    return await fake_redis.hgetall(f"metr:{_day()}")


async def _maxes(fake_redis) -> dict:
    return dict(await fake_redis.zrange(f"metr:max:{_day()}", 0, -1, withscores=True))


def _kid(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:12]


# ---------------------------------------------------------------- 실제 앱 경유

async def test_route_template_recorded_not_actual_path(client, issued_key, fake_redis):
    key = issued_key["key"]
    r = client.get(f"/v1/kb/{SECRET_COLLECTION}/stats", headers={"X-API-Key": key})
    assert r.status_code == 404

    h = await _hash(fake_redis)
    field = f"{_kid(key)}|GET /v1/kb/{{collection}}/stats|4xx"
    assert h[field] == "1"
    assert field in await _maxes(fake_redis)
    dump = repr(h) + repr(await _maxes(fake_redis))
    assert SECRET_COLLECTION not in dump
    assert key not in dump


async def test_unmatched_path_and_unknown_method(client, fake_redis):
    assert client.get(f"/no/such/{SECRET_COLLECTION}").status_code == 404
    client.request("BREW", "/health")
    h = await _hash(fake_redis)
    assert h["-|GET (unmatched)|4xx"] == "1"
    assert any(f.startswith("-|OTHER ") for f in h)
    assert SECRET_COLLECTION not in repr(h)


async def test_health_counted_without_key(client, fake_redis):
    for _ in range(3):
        assert client.get("/health").status_code == 200
    h = await _hash(fake_redis)
    assert h["-|GET /health|2xx"] == "3"
    assert float(h["-|GET /health|2xx|ms"]) >= 0


async def test_invalid_key_is_not_hashed(client, fake_redis):
    r = client.post("/v1/embed", headers={"X-API-Key": "mk_attacker_value"}, json={"text": "x"})
    assert r.status_code == 401
    h = await _hash(fake_redis)
    assert h["-|POST /v1/embed|4xx"] == "1"
    assert _kid("mk_attacker_value") not in repr(h)


async def test_429_separate_from_4xx_and_attributed_to_key(client, admin_token, fake_redis, respx_mock_ollama):
    key = client.post(
        "/admin/keys", headers={"X-Admin-Token": admin_token}, json={"project": "rl", "rpm": 1}
    ).json()["key"]
    assert client.post("/v1/embed", headers={"X-API-Key": key}, json={"text": "a"}).status_code == 200
    assert client.post("/v1/embed", headers={"X-API-Key": key}, json={"text": "b"}).status_code == 429
    h = await _hash(fake_redis)
    kid = _kid(key)
    assert h[f"{kid}|POST /v1/embed|2xx"] == "1"
    assert h[f"{kid}|POST /v1/embed|429"] == "1"
    assert f"{kid}|POST /v1/embed|4xx" not in h


async def test_ttl_90_days(client, fake_redis):
    client.get("/health")
    ninety = 60 * 60 * 24 * 90
    for name in (f"metr:{_day()}", f"metr:max:{_day()}"):
        ttl = await fake_redis.ttl(name)
        assert ninety - 60 <= ttl <= ninety, (name, ttl)


async def test_existing_usage_counter_unchanged(client, issued_key, fake_redis, respx_mock_ollama):
    key = issued_key["key"]
    client.post("/v1/embed", headers={"X-API-Key": key}, json={"text": "a"})
    day = _day()
    assert await fake_redis.get(f"usage:{key}:{day}") == "1"


# ---------------------------------------------------------------- 단독 앱(지연·500·스트리밍)

def _mini_app() -> FastAPI:
    app = FastAPI()

    @app.get("/sleep/{ms}")
    async def sleep(ms: int, request: Request):
        request.state.key_id = "k1"
        await asyncio.sleep(ms / 1000)
        return {"ok": True}

    @app.get("/boom")
    async def boom():
        raise RuntimeError("boom")

    @app.get("/stream")
    async def stream():
        async def gen():
            yield b"first"
            await asyncio.sleep(0.4)
            yield b"second"
        return StreamingResponse(gen(), media_type="text/plain")

    app.add_middleware(MeteringMiddleware)
    return app


async def test_latency_sum_count_max(fake_redis):
    with TestClient(_mini_app()) as c:
        # 큰 값 먼저 — 마지막 값으로 덮어쓰는 구현(ZADD GT 누락)을 잡는다.
        c.get("/sleep/120")
        c.get("/sleep/30")
    h = await _hash(fake_redis)
    field = "k1|GET /sleep/{ms}|2xx"
    assert h[field] == "2"
    total = float(h[f"{field}|ms"])
    assert 150 <= total < 1500, total
    mx = (await _maxes(fake_redis))[field]
    assert 120 <= mx < total, mx


async def test_unhandled_exception_counted_as_5xx(fake_redis):
    with TestClient(_mini_app(), raise_server_exceptions=False) as c:
        assert c.get("/boom").status_code == 500
    assert (await _hash(fake_redis))["-|GET /boom|5xx"] == "1"


async def test_streaming_latency_is_time_to_response_start(fake_redis):
    with TestClient(_mini_app()) as c:
        r = c.get("/stream")
        assert r.text == "firstsecond"
    h = await _hash(fake_redis)
    field = "-|GET /stream|2xx"
    assert h[field] == "1"
    # 본문 전송(0.4초 대기 포함)은 지연에 넣지 않는다.
    assert float(h[f"{field}|ms"]) < 300


# ---------------------------------------------------------------- Redis 장애 격리

class _BrokenPipe:
    def __getattr__(self, name):
        return lambda *a, **k: None

    async def execute(self, *a, **k):
        raise RedisConnectionError("redis://secret-host:6379 down")


class _BrokenRedis:
    def pipeline(self, *a, **k):
        return _BrokenPipe()


def test_redis_failure_does_not_break_request(client, monkeypatch, caplog):
    monkeypatch.setattr(store, "get_redis", lambda: _BrokenRedis())
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        r1 = client.get("/health")
        r2 = client.get("/health")
    assert r1.status_code == 200 and r1.json() == {"status": "ok"}
    assert r2.status_code == 200
    lines = [rec.getMessage() for rec in caplog.records if rec.name == "app.metering"]
    assert len(lines) == 1, lines  # 장애 중에는 간격당 한 줄
    assert "ConnectionError" in lines[0]
    assert "secret-host" not in lines[0]


def test_slow_redis_write_times_out(client, monkeypatch):
    async def hang(*a, **k):
        await asyncio.sleep(5)

    monkeypatch.setattr(metering, "record", hang)
    monkeypatch.setattr(metering, "WRITE_TIMEOUT_SECONDS", 0.05)
    t0 = time.monotonic()
    assert client.get("/health").status_code == 200
    assert time.monotonic() - t0 < 2


@pytest.mark.parametrize(
    "code,cls",
    [(200, "2xx"), (204, "2xx"), (301, "3xx"), (401, "4xx"), (404, "4xx"), (429, "429"), (500, "5xx"), (504, "5xx")],
)
def test_status_class(code, cls):
    assert metering.status_class(code) == cls


# ---------------------------------------------------------------- 동시 쓰기 상한·회로 차단기 (D-1)

class _Clock:
    """metering.time 대역 — monotonic 만 앞으로 옮기고 perf_counter 는 실제 값."""

    def __init__(self):
        self.offset = 0.0

    def monotonic(self):
        return time.monotonic() + self.offset

    def perf_counter(self):
        return time.perf_counter()


async def test_inflight_writes_capped(monkeypatch, caplog):
    from app.main import app as real_app

    active = 0
    peak = 0
    attempts = 0

    async def blocked(*a, **k):
        nonlocal active, peak, attempts
        attempts += 1
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(5)
        finally:
            active -= 1

    monkeypatch.setattr(metering, "record", blocked)
    monkeypatch.setattr(metering, "WRITE_TIMEOUT_SECONDS", 0.3)
    transport = httpx.ASGITransport(app=real_app)
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
            rs = await asyncio.gather(*[c.get("/health") for _ in range(200)])
    assert all(r.status_code == 200 for r in rs)
    assert peak == metering.MAX_INFLIGHT_WRITES, peak
    assert metering._inflight == 0
    # 건너뛴 수는 첫 실패 로그 줄에 실려 나가며 초기화된다.
    lines = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    reported = sum(int(m) for line in lines for m in re.findall(r"dropped=(\d+)", line))
    assert reported + metering._dropped + attempts == 200
    assert reported + metering._dropped > 0


def _counting_record(monkeypatch, outcome: dict):
    calls = []

    async def fake(*a, **k):
        calls.append(1)
        if outcome["fail"]:
            raise RedisConnectionError("redis://secret-host:6379 down")

    monkeypatch.setattr(metering, "record", fake)
    return calls


def test_breaker_opens_after_3_failures_and_recovers(client, monkeypatch):
    clock = _Clock()
    monkeypatch.setattr(metering, "time", clock)
    outcome = {"fail": True}
    calls = _counting_record(monkeypatch, outcome)

    for _ in range(metering.BREAKER_FAILURES):
        assert client.get("/health").status_code == 200
    assert len(calls) == 3
    for _ in range(10):  # 열림 동안은 쓰기 시도 자체가 없다
        assert client.get("/health").status_code == 200
    assert len(calls) == 3
    assert metering._dropped == 10

    clock.offset = metering.BREAKER_OPEN_SECONDS + 0.5  # 열림 시간 경과 → 반열림
    outcome["fail"] = False
    assert client.get("/health").status_code == 200
    assert len(calls) == 4
    assert metering._consecutive_failures == 0
    assert client.get("/health").status_code == 200
    assert len(calls) == 5


def test_half_open_needs_3_new_failures(client, monkeypatch):
    """열릴 때 카운터를 0 으로 — 반열림 뒤 실패 1번에 곧바로 다시 열리지 않는다."""
    clock = _Clock()
    monkeypatch.setattr(metering, "time", clock)
    calls = _counting_record(monkeypatch, {"fail": True})
    for _ in range(3):
        client.get("/health")
    clock.offset = metering.BREAKER_OPEN_SECONDS + 0.5
    client.get("/health")                      # 반열림 실패 1
    client.get("/health")                      # 실패 2 — 아직 시도한다
    assert len(calls) == 5
    client.get("/health")                      # 실패 3 → 다시 열림
    client.get("/health")
    assert len(calls) == 6


def test_success_resets_failure_count(client, monkeypatch):
    outcome = {"fail": True}
    calls = _counting_record(monkeypatch, outcome)
    client.get("/health")
    client.get("/health")              # 실패 2
    outcome["fail"] = False
    client.get("/health")              # 성공 → 0
    outcome["fail"] = True
    client.get("/health")
    client.get("/health")              # 실패 2 — 아직 닫힘
    client.get("/health")              # 3번째 실패에서 열림(이 호출은 시도됨)
    assert len(calls) == 6
    client.get("/health")
    assert len(calls) == 6


def test_dropped_reported_in_log_line(client, monkeypatch, caplog):
    clock = _Clock()
    monkeypatch.setattr(metering, "time", clock)
    _counting_record(monkeypatch, {"fail": True})
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        for _ in range(3):
            client.get("/health")       # 첫 실패에서 1줄, 이후 2건 suppressed, 차단기 열림
        for _ in range(5):
            client.get("/health")       # 건너뜀 5
        clock.offset = 61.0             # 로그 간격·열림 시간 모두 경과
        client.get("/health")           # 다시 실패 → 두 번째 줄
    lines = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    assert len(lines) == 2, lines
    assert "dropped=0" in lines[0]
    assert "dropped=5" in lines[1] and "suppressed=2" in lines[1]
    for line in lines:
        assert "secret-host" not in line and "down" not in line
    assert metering._dropped == 0


# ---------------------------------------------------------------- Tester 결함 반영 (QA-006-1·QA-006-2)

from redis.exceptions import ResponseError  # noqa: E402


class _GtRejectingPipe:
    """명령별 거부 흉내. 기본은 Redis < 6.2: 다른 명령은 반영되고 ZADD … GT 자리만 문법 오류."""

    def __init__(self, real_pipe, owner):
        self._p = real_pipe
        self._ops: list = []
        self._o = owner

    def __getattr__(self, name):
        def queue(*a, **k):
            self._ops.append(name)
            if name == "zadd":
                self._o.counter["zadd"] += 1
            if name not in self._o.reject:
                getattr(self._p, name)(*a, **k)
        return queue

    async def execute(self, raise_on_error=True):
        if self._o.delay:
            await asyncio.sleep(self._o.delay)
        real = iter(await self._p.execute(raise_on_error=raise_on_error))
        out = [self._o.reject[n] if n in self._o.reject else next(real) for n in self._ops]
        if raise_on_error and any(isinstance(x, Exception) for x in out):
            raise next(x for x in out if isinstance(x, Exception))
        return out


class _GtRejectingRedis:
    def __init__(self, real, reject=None, delay=0.0):
        self._real = real
        self.counter = {"zadd": 0}
        self.reject = {"zadd": ResponseError("ERR syntax error")} if reject is None else reject
        self.delay = delay

    def pipeline(self, *a, **k):
        return _GtRejectingPipe(self._real.pipeline(*a, **k), self)


async def test_zadd_gt_rejected_keeps_counts_and_skips_max_for_the_day(client, fake_redis, monkeypatch, caplog):
    fake = _GtRejectingRedis(fake_redis)
    monkeypatch.setattr(store, "get_redis", lambda: fake)
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        for _ in range(30):
            assert client.get("/health").status_code == 200
    day = _day()
    h = await fake_redis.hgetall(f"metr:{day}")
    assert h["-|GET /health|2xx"] == "30"           # 카운트 유실 0
    assert float(h["-|GET /health|2xx|ms"]) >= 0
    assert await fake_redis.ttl(f"metr:{day}") > 0
    assert not await fake_redis.exists(f"metr:max:{day}")
    assert fake.counter["zadd"] == 1                  # 첫 거부 뒤 그 날은 ZADD 를 보내지 않는다
    assert metering._max_unsupported_day == day
    assert metering._open_until == 0.0               # 차단기 미개방
    msgs = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    assert sum("metering_max_disabled" in m for m in msgs) == 1
    assert not any("metering_write_failed" in m for m in msgs)


def test_response_error_does_not_trip_breaker(client, monkeypatch, caplog):
    calls = []

    async def rejected(*a, **k):
        calls.append(1)
        raise ResponseError("ERR unknown command")

    monkeypatch.setattr(metering, "record", rejected)
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        for _ in range(10):
            assert client.get("/health").status_code == 200
    assert len(calls) == 10                            # 3회 뒤에도 계속 시도
    assert metering._open_until == 0.0
    msgs = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    assert len(msgs) == 1 and "error=ResponseError" in msgs[0]


def test_dropped_reported_without_failures(client, monkeypatch, caplog):
    clock = _Clock()
    monkeypatch.setattr(metering, "time", clock)
    monkeypatch.setattr(metering, "_inflight", metering.MAX_INFLIGHT_WRITES)  # 포화 흉내
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        for _ in range(5):
            assert client.get("/health").status_code == 200   # 첫 건에서 1줄, 나머지 4건 누적
        metering._inflight = 0
        clock.offset = 61.0
        assert client.get("/health").status_code == 200       # 성공 쓰기 뒤 요약 1줄
    msgs = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    assert msgs == ["metering_dropped dropped=1", "metering_dropped dropped=4"], msgs


# ---------------------------------------------------------------- Reviewer N-1~N-4

from redis.exceptions import NoPermissionError, OutOfMemoryError, ReadOnlyError  # noqa: E402

_CMDS = ("hincrby", "hincrbyfloat", "expire", "zadd")


@pytest.mark.parametrize("reject", [
    {c: ReadOnlyError("You can't write against a read only replica.") for c in _CMDS},
    {c: OutOfMemoryError("command not allowed when used memory > 'maxmemory'.") for c in _CMDS},
    {"zadd": NoPermissionError("this user has no permissions to run the 'zadd' command")},
    {"zadd": ResponseError("ERR syntax error"), "hincrby": ResponseError("WRONGTYPE Operation against a key")},
], ids=["readonly-all", "oom-all", "noperm-zadd", "syntax-but-other-failed"])
async def test_transient_rejection_does_not_disable_max(client, fake_redis, monkeypatch, caplog, reject):
    """N-1: 일시 거부·다른 이유의 거부로 그 날 max 를 끄지 않는다 — 장애가 풀리면 max 가 다시 기록돼야 한다."""
    fake = _GtRejectingRedis(fake_redis, reject=reject)
    monkeypatch.setattr(store, "get_redis", lambda: fake)
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        for _ in range(3):
            assert client.get("/health").status_code == 200
    assert metering._max_unsupported_day is None
    assert metering._open_until == 0.0
    msgs = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    assert not any("metering_max_disabled" in m for m in msgs)
    assert any("metering_write_failed" in m for m in msgs)

    fake.reject = {}                                   # 장애 해소
    client.get("/health")
    assert await fake_redis.exists(f"metr:max:{_day()}")


async def test_max_disabled_logged_once_under_concurrency(fake_redis, monkeypatch, caplog):
    """N-2: 플래그가 서기 전에 날아간 동시 쓰기들이 각자 경고를 내지 않는다."""
    from app.main import app as real_app

    fake = _GtRejectingRedis(fake_redis, delay=0.05)
    monkeypatch.setattr(store, "get_redis", lambda: fake)
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=real_app), base_url="http://t") as c:
            rs = await asyncio.gather(*[c.get("/health") for _ in range(20)])
    assert all(r.status_code == 200 for r in rs)
    assert fake.counter["zadd"] > 1                    # 실제로 동시에 with_max=True 로 나갔다
    msgs = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    assert sum("metering_max_disabled" in m for m in msgs) == 1, msgs
    assert (await fake_redis.hgetall(f"metr:{_day()}"))["-|GET /health|2xx"] == "20"


def test_drop_report_does_not_hide_first_failure_cause(client, monkeypatch, caplog):
    """N-3: 첫 드롭 보고가 바로 뒤 실패 로그(원인 error=…)를 간격 규칙으로 가리지 않는다."""
    async def timeout(*a, **k):
        raise asyncio.TimeoutError()

    monkeypatch.setattr(metering, "record", timeout)
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        metering._inflight = metering.MAX_INFLIGHT_WRITES
        client.get("/health")                          # 드롭 → metering_dropped dropped=1
        metering._inflight = 0
        client.get("/health")                          # 실패 → 원인이 즉시 보여야 한다
    msgs = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    assert msgs[0] == "metering_dropped dropped=1"
    assert len(msgs) == 2 and "error=TimeoutError" in msgs[1], msgs


async def _hang(*a, **k):
    await asyncio.sleep(5)


def _raiser(exc):
    async def f(*a, **k):
        raise exc
    return f


@pytest.mark.parametrize("make_record,opens", [
    (lambda: _hang, True),                                               # (C) wait_for 타임아웃
    (lambda: _raiser(asyncio.TimeoutError()), True),                     # (C) asyncio.TimeoutError
    (lambda: _raiser(OSError(24, "Too many open files")), True),         # (D) 원시 OSError(EMFILE)
    (lambda: _raiser(RedisConnectionError("x")), True),
    (lambda: _raiser(ResponseError("ERR unknown command")), False),
    (lambda: _raiser(ValueError("bug")), False),
], ids=["wait_for-timeout", "asyncio-timeout", "oserror-emfile", "redis-connection", "response-error", "code-bug"])
def test_breaker_classification(client, monkeypatch, caplog, make_record, opens):
    """N-4: 어떤 실패가 차단기를 여는지 표로 고정. 여는 것=Redis 에 닿지 못함, 열지 않는 것=거부·버그."""
    monkeypatch.setattr(metering, "WRITE_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(metering, "record", make_record())
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        for _ in range(metering.BREAKER_FAILURES):
            assert client.get("/health").status_code == 200
    assert (metering._open_until > 0) is opens
    msgs = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    assert len(msgs) == 1 and msgs[0].startswith("metering_write_failed error=")


async def test_non_zadd_response_error_logged_not_breaker(client, fake_redis, monkeypatch, caplog):
    """N-4(H): ZADD 외 명령의 ResponseError 는 삼키지 않고 로그로 이어지며, 차단기는 열지 않는다."""
    fake = _GtRejectingRedis(fake_redis, reject={"hincrby": ResponseError("WRONGTYPE Operation against a key")})
    monkeypatch.setattr(store, "get_redis", lambda: fake)
    with caplog.at_level(logging.WARNING, logger="app.metering"):
        for _ in range(5):
            assert client.get("/health").status_code == 200
    msgs = [r.getMessage() for r in caplog.records if r.name == "app.metering"]
    assert msgs == ["metering_write_failed error=ResponseError suppressed=0 dropped=0"], msgs
    assert metering._open_until == 0.0
    assert metering._max_unsupported_day is None
    assert fake.counter["zadd"] == 5                    # 매번 시도(차단 없음)
