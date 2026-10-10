"""task-006 Tester(QA) 독립 검증 — Developer 시험이 다루지 않는 전수·교차 항목.

1. openapi 라우트 전수: 관측 토큰은 /observe/* 3개 외에는 아무 것도 열지 못한다(헤더 3종).
2. 응답 본문 전수 누출 검사: 키 원문·접두·미리보기·컬렉션 이름·쿼리 값·토큰 값 0.
3. /observe/* 모든 상태 코드(200·401·403·422·429·503)의 Cache-Control: no-store.
4. 계량 정확성(스크립트 트래픽 → 정확한 카운트·등급): 2xx·4xx·429·5xx(업스트림 503)·미매칭.
5. 기준선 대비 응답 형태: 계량 미들웨어가 기존 라우트 응답(상태·헤더)에 흔적을 남기지 않는다.
"""
from __future__ import annotations

import hashlib
import json
import re

import httpx
import pytest
from redis.exceptions import ResponseError

from app import metering, store
from app.config import get_settings
from app.main import app as fastapi_app

OBSERVER = "qa-observer-token-0123456789abcdef-0123456789abcdef"  # 32자 이상, ADMIN 과 다름
SECRET_A = "qa.secret-alpha-91"
SECRET_B = "qa.secret-beta-92"
HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
# 인증 없이 열려 있는 기존 라우트(task-006 이전부터). 관측 토큰이 새 권한을 주는지만 본다.
PUBLIC = {("GET", "/"), ("GET", "/health"), ("GET", "/health/deep"), ("GET", "/v1/models")}
OBSERVE_PATHS = ["/observe/keys", "/observe/usage", "/observe/summary"]


@pytest.fixture(autouse=True)
def _metering_state():
    metering._reset_state()
    yield
    metering._reset_state()


@pytest.fixture
def obs(monkeypatch) -> dict:
    monkeypatch.setenv("OBSERVER_TOKEN", OBSERVER)
    get_settings.cache_clear()
    return {"X-Observer-Token": OBSERVER}


def _kid(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def _issue(client, admin_token, project, **body) -> str:
    r = client.post("/admin/keys", headers={"X-Admin-Token": admin_token}, json={"project": project, **body})
    assert r.status_code == 200, r.text
    return r.json()["key"]


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "x", path)


def _all_operations():
    spec = fastapi_app.openapi()
    return sorted(
        (m.upper(), p) for p, ops in spec["paths"].items() for m in ops if m in HTTP_METHODS
    )


# ---------------------------------------------------------------- 1. openapi 라우트 전수

def test_openapi_inventory_is_not_trivially_small():
    ops = _all_operations()
    # 기준선(e75d44a) 40개 + /observe 3개 = 43. 전수 시험이 라우트 열거 실패로 비어 통과하는 것을 막는다.
    assert len(ops) >= 43, len(ops)
    assert {("GET", p) for p in OBSERVE_PATHS} <= set(ops)


def test_observer_token_opens_only_observe_routes(client, obs, respx_mock_ollama, admin_token):
    """모든 라우트 × 헤더 3종(X-Observer-Token / X-API-Key / X-Admin-Token)에 관측 토큰을 실어 호출."""
    problems = []
    for method, path in _all_operations():
        url = _concrete(path)
        kw = {"json": {}} if method in {"POST", "PUT", "PATCH"} else {}
        base = client.request(method, url, **kw)  # 자격 없음 기준선
        for header in ("X-Observer-Token", "X-API-Key", "X-Admin-Token"):
            r = client.request(method, url, headers={header: OBSERVER}, **kw)
            tag = f"{method} {path} via {header}"
            if path in OBSERVE_PATHS:
                want = 200 if header == "X-Observer-Token" else 401
                if r.status_code != want:
                    problems.append((tag, r.status_code, "want", want))
                continue
            if (method, path) in PUBLIC:
                if r.status_code != base.status_code:
                    problems.append((tag, "public route changed", base.status_code, r.status_code))
                continue
            # 비공개 라우트: 자격 없음과 같은 거부여야 하고, 2xx 는 절대 아니다.
            if r.status_code not in (401, 403) or r.status_code != base.status_code:
                problems.append((tag, r.status_code, "baseline", base.status_code))
            if 200 <= r.status_code < 300:
                problems.append((tag, "OPENED"))
            if OBSERVER in r.text or admin_token in r.text:
                problems.append((tag, "token echoed"))
    assert not problems, problems


def test_non_public_routes_without_credentials_are_denied(client, obs, respx_mock_ollama):
    """PUBLIC 밖의 라우트가 자격 없이 열려 있지 않다(= 이번 변경이 새 무인증 라우트를 만들지 않았다)."""
    open_routes = []
    for method, path in _all_operations():
        if path in OBSERVE_PATHS or (method, path) in PUBLIC:
            continue
        kw = {"json": {}} if method in {"POST", "PUT", "PATCH"} else {}
        r = client.request(method, _concrete(path), **kw)
        if r.status_code not in (401, 403):
            open_routes.append((method, path, r.status_code))
    assert not open_routes, open_routes


def test_admin_token_never_opens_observe_in_any_header(client, obs, admin_token):
    """권한 분리(양방향): 관리자 토큰은 관측 경로를 열지 못하고, 관측 토큰은 관리자 경로를 열지 못한다."""
    for path in OBSERVE_PATHS:
        assert client.get(path, headers={"X-Observer-Token": admin_token}).status_code == 403, path
        assert client.get(path, headers={"X-Admin-Token": admin_token}).status_code == 401, path
        both = {"X-Observer-Token": admin_token, "X-Admin-Token": admin_token}
        assert client.get(path, headers=both).status_code == 403, path
    for method, path in (("GET", "/admin/keys"), ("POST", "/admin/keys"), ("GET", "/v1/dataset")):
        r = client.request(method, path, headers={"X-Admin-Token": OBSERVER, "X-Observer-Token": OBSERVER}, json={"project": "zz"})
        assert r.status_code == 403, (method, path, r.status_code)


# ---------------------------------------------------------------- 2. 누출 전수

def test_no_secret_leak_in_any_observe_response(client, obs, admin_token, respx_mock_ollama):
    k1 = _issue(client, admin_token, "leak-one", allowed_collections=[SECRET_A, SECRET_B + ".*"])
    k2 = _issue(client, admin_token, "leak-two", rpm=2)
    q = "secretqueryvalue_8d1f"
    for _ in range(3):
        client.post("/v1/embed", headers={"X-API-Key": k2}, json={"text": "payload-text-zz"})
    client.get(f"/v1/kb/{SECRET_A}/stats?x={q}", headers={"X-API-Key": k1})
    client.post(f"/v1/kb/{SECRET_B}.v2/search?x={q}", headers={"X-API-Key": k1}, json={"query": "payload-text-zz"})
    client.get(f"/no/such/{SECRET_A}?x={q}")
    client.get("/health", headers={"X-API-Key": "mk_attacker_supplied_value"})

    banned = [
        k1, k2, k1[:6], k2[:6], k1[-5:], k2[-5:], "mk_", "key_preview",
        SECRET_A, SECRET_B, "secret-alpha", "secret-beta", q, "payload-text-zz",
        "attacker_supplied", admin_token, OBSERVER,
        "apikey:", "metr:", "rl:obs", "localhost", "redis://", "6379", "11434",
    ]
    for path in OBSERVE_PATHS:
        params = {"days": 90} if path.endswith("usage") else {}
        r = client.get(path, headers=obs, params=params)
        assert r.status_code == 200, (path, r.text)
        text = r.text
        assert "..." not in text, path
        for b in banned:
            assert b not in text, (path, b)
    # 키는 key_id 12자 hex 로만 나타난다.
    usage = client.get("/observe/usage", headers=obs, params={"days": 1}).json()
    kids = {_kid(k1), _kid(k2)}
    assert kids <= set(usage["daily"][0]["calls_by_key"]) | {x["key_id"] for x in usage["daily"][0]["routes"]}
    for x in usage["daily"][0]["routes"]:
        assert re.fullmatch(r"[0-9a-f]{12}|-|observer", x["key_id"]), x["key_id"]
        assert SECRET_A not in x["route"] and SECRET_B not in x["route"], x["route"]


# ---------------------------------------------------------------- 3. no-store 전 상태 코드

def _store_hdr(r):
    return r.headers.get("cache-control")


def test_no_store_on_every_observe_status(client, monkeypatch, admin_token):
    seen = {}

    def hit(tag, **kw):
        r = client.get(kw.pop("path", "/observe/keys"), **kw)
        seen[tag] = r.status_code
        assert _store_hdr(r) == "no-store", (tag, r.status_code, dict(r.headers))
        return r

    # 503 미설정
    monkeypatch.setenv("OBSERVER_TOKEN", "")
    get_settings.cache_clear()
    assert hit("unset", headers={"X-Observer-Token": "x"}).status_code == 503
    # 503 31자
    monkeypatch.setenv("OBSERVER_TOKEN", "a" * 31)
    get_settings.cache_clear()
    assert hit("short31", headers={"X-Observer-Token": "a" * 31}).status_code == 503
    # 503 ADMIN 과 같음(32자 이상)
    same = "s" * 40
    monkeypatch.setenv("OBSERVER_TOKEN", same)
    monkeypatch.setenv("ADMIN_TOKEN", same)
    get_settings.cache_clear()
    assert hit("same", headers={"X-Observer-Token": same}).status_code == 503
    # 정상 구성
    monkeypatch.setenv("ADMIN_TOKEN", admin_token)
    monkeypatch.setenv("OBSERVER_TOKEN", OBSERVER)
    get_settings.cache_clear()
    assert hit("none").status_code == 401
    assert hit("wrong", headers={"X-Observer-Token": OBSERVER + "!"}).status_code == 403
    assert hit("ok", headers={"X-Observer-Token": OBSERVER}).status_code == 200
    assert hit("ok-usage", path="/observe/usage", headers={"X-Observer-Token": OBSERVER}).status_code == 200
    assert hit("422", path="/observe/usage?days=0", headers={"X-Observer-Token": OBSERVER}).status_code == 422
    assert hit("422b", path="/observe/usage?days=abc", headers={"X-Observer-Token": OBSERVER}).status_code == 422
    assert hit("422c", path="/observe/usage?days=91", headers={"X-Observer-Token": OBSERVER}).status_code == 422


def test_observer_rate_limit_boundary_60_then_429(client, obs):
    codes = [client.get("/observe/summary", headers=obs).status_code for _ in range(61)]
    assert codes[:60] == [200] * 60, codes
    r = client.get("/observe/summary", headers=obs)
    assert codes[60] == 429 and r.status_code == 429
    assert _store_hdr(r) == "no-store"
    assert 1 <= int(r.headers["retry-after"]) <= 60
    # 틀린 토큰은 한도 소진 상태에서도 429 가 아니라 403(상한을 소진하지도, 가려지지도 않음).
    assert client.get("/observe/summary", headers={"X-Observer-Token": "z" * 40}).status_code == 403
    assert client.get("/observe/summary").status_code == 401


def test_other_422_has_no_cache_control_added(client, admin_token):
    r = client.post("/admin/keys", headers={"X-Admin-Token": admin_token}, json={})
    assert r.status_code == 422
    assert "cache-control" not in r.headers


# ---------------------------------------------------------------- 4. 계량 정확성

async def _metr(fake_redis) -> dict:
    return await fake_redis.hgetall(f"metr:{metering.day_of()}")


async def test_scripted_traffic_exact_counts(client, obs, admin_token, fake_redis, respx_mock_ollama):
    k = _issue(client, admin_token, "exact", rpm=4)   # /admin/keys 호출 1건(키 없음 '-')
    kid = _kid(k)
    hdr = {"X-API-Key": k}
    # 4 허용(rpm=4) — 2xx 2건 + 업스트림 불통 503 2건 → 5xx 2건
    assert client.post("/v1/embed", headers=hdr, json={"text": "a"}).status_code == 200
    assert client.post("/v1/embed", headers=hdr, json={"text": "b"}).status_code == 200
    respx_mock_ollama.post("/api/embeddings").mock(side_effect=httpx.ConnectError("down"))
    codes_503 = [client.post("/v1/embed", headers=hdr, json={"text": f"c{i}"}).status_code for i in range(2)]
    assert codes_503 == [503, 503]
    # 429 3건
    assert [client.post("/v1/embed", headers=hdr, json={"text": "d"}).status_code for _ in range(3)] == [429] * 3
    # 키 있음 + 404(컬렉션 없음) 1건 — rpm 소진 상태라 429 가 됨. 다른 키로 확인한다.
    k2 = _issue(client, admin_token, "exact2")        # '-' +1
    kid2 = _kid(k2)
    assert client.get(f"/v1/kb/{SECRET_A}/stats", headers={"X-API-Key": k2}).status_code == 404
    # 무인증
    assert client.get("/health").status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get(f"/nowhere/{SECRET_A}").status_code == 404
    assert client.post("/v1/embed", json={"text": "x"}).status_code == 401  # 키 없음 → 401, '-'

    h = await _metr(fake_redis)
    counts = {f: int(v) for f, v in h.items() if not f.endswith("|ms")}
    expect = {
        f"{kid}|POST /v1/embed|2xx": 2,
        f"{kid}|POST /v1/embed|5xx": 2,
        f"{kid}|POST /v1/embed|429": 3,
        f"{kid2}|GET /v1/kb/{{collection}}/stats|4xx": 1,
        "-|POST /admin/keys|2xx": 2,
        "-|GET /health|2xx": 2,
        "-|GET (unmatched)|4xx": 1,
        "-|POST /v1/embed|4xx": 1,
    }
    assert counts == expect, {"got": counts, "want": expect}
    # 429 는 4xx 로 병합되지 않았다
    assert f"{kid}|POST /v1/embed|4xx" not in h
    # 지연 합 필드는 카운트 필드와 1:1 이고 음수가 없다
    for f in expect:
        assert float(h[f"{f}|ms"]) >= 0
    # 기존 usage 카운터는 인증 통과(429 제외) 건만: 4건(2xx 2 + 5xx 2). 429 3건은 포함 안 됨
    day = metering.day_of()
    assert await fake_redis.get(f"usage:{k}:{day}") == "4"
    # 같은 숫자가 관측 경로에서도 보인다
    u = client.get("/observe/usage", headers=obs, params={"days": 1}).json()["daily"][0]
    assert u["calls_by_key"][kid] == 4
    rows = {(x["key_id"], x["route"], x["status_class"]): x for x in u["routes"]}
    assert rows[(kid, "POST /v1/embed", "429")]["count"] == 3
    assert rows[(kid, "POST /v1/embed", "2xx")]["count"] == 2


async def test_ttl_and_utc_day_of_written_keys(client, fake_redis):
    from datetime import datetime, timezone
    client.get("/health")
    today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ninety = 60 * 60 * 24 * 90
    for name in (f"metr:{today_utc}", f"metr:max:{today_utc}"):
        assert await fake_redis.exists(name) == 1, name
        assert ninety - 120 <= await fake_redis.ttl(name) <= ninety, name
    keys = sorted([k async for k in fake_redis.scan_iter("metr:*")])
    assert keys == sorted([f"metr:{today_utc}", f"metr:max:{today_utc}"])


async def test_day_key_is_utc_even_if_local_clock_is_kst(client, fake_redis, monkeypatch):
    """로컬 시각(KST 01:30, 다음 날)이 아니라 UTC(전날 16:30Z) 일자로 기록 — 기존 usage:* 와 같은 기준."""
    from datetime import datetime as real_dt, timedelta, timezone

    class FakeDT(real_dt):
        @classmethod
        def now(cls, tz=None):
            utc = real_dt(2026, 10, 10, 16, 30, 0, tzinfo=timezone.utc)
            return utc if tz is not None else (utc + timedelta(hours=9)).replace(tzinfo=None)

    monkeypatch.setattr(metering, "datetime", FakeDT)
    assert metering.day_of() == "2026-10-10"
    client.get("/health")
    assert await fake_redis.exists("metr:2026-10-10") == 1
    assert await fake_redis.exists("metr:2026-10-11") == 0


# ---------------------------------------------------------------- 5. 기존 라우트 응답 형태(계량이 흔적을 남기지 않음)

def test_existing_routes_shape_has_no_metering_footprint(client, admin_token, respx_mock_ollama):
    """상태·헤더 이름 집합. (기준선 대비 본문/헤더 바이트 비교는 별도 스크립트 m4qa/cmp_baseline.py)"""
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert not any(h.lower().startswith(("x-metr", "x-observer", "server-timing")) for h in r.headers)
    r = client.post("/v1/embed", json={"text": "x"})
    assert r.status_code == 401
    assert json.loads(r.text) == {"detail": "missing X-API-Key header"}
    r = client.get("/admin/keys")
    assert r.status_code == 403
    r = client.get("/admin/keys", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 200 and set(r.json()) == {"keys"}


# ---------------------------------------------------------------- 6. 알려진 결함 (QA-006-1)

class _GtRejectingRedis:
    """Redis < 6.2 흉내: 파이프라인의 다른 명령은 반영되고, `ZADD ... GT` 응답만 ERR syntax error."""

    def __init__(self, real):
        self._real = real

    def pipeline(self, *a, **k):
        p = self._real.pipeline(*a, **k)
        orig_execute = p.execute

        async def execute(*ea, **ek):
            await orig_execute(*ea, **ek)
            raise ResponseError("ERR syntax error")

        p.execute = execute
        return p


async def test_redis_below_6_2_responseerror_does_not_trip_breaker(client, fake_redis, monkeypatch):
    monkeypatch.setattr(store, "get_redis", lambda: _GtRejectingRedis(fake_redis))
    for _ in range(30):
        assert client.get("/health").status_code == 200
    h = await fake_redis.hgetall(f"metr:{metering.day_of()}")
    assert int(h["-|GET /health|2xx"]) >= 28
