"""task-006 — 읽기 전용 관측 경로(/observe/*)와 X-Observer-Token.

권한 분리(관측 토큰 ↔ 관리자 토큰), 응답에 키 원문·미리보기·컬렉션 이름 0, days 경계, 분당 상한.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

import pytest

from redis.exceptions import ConnectionError as RedisConnectionError

from app import auth, metering, store
from app.config import get_settings
from app.routes import observe as observe_routes

OBSERVER = "test-observer-token-cafebabe-0123456789abcdef"  # 32자 이상
ENDPOINTS = ["/observe/keys", "/observe/usage", "/observe/summary"]
SECRET_COLLECTION = "secret.alpha-77"


@pytest.fixture(autouse=True)
def _metering_state():
    metering._reset_state()
    yield
    metering._reset_state()


@pytest.fixture
def observer(monkeypatch) -> dict:
    monkeypatch.setenv("OBSERVER_TOKEN", OBSERVER)
    get_settings.cache_clear()
    return {"X-Observer-Token": OBSERVER}


def _kid(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def _issue(client, admin_token, project: str, **body) -> str:
    r = client.post("/admin/keys", headers={"X-Admin-Token": admin_token}, json={"project": project, **body})
    assert r.status_code == 200, r.text
    return r.json()["key"]


# ---------------------------------------------------------------- 인증·권한

@pytest.mark.parametrize("path", ENDPOINTS)
def test_unconfigured_503(client, monkeypatch, path):
    monkeypatch.setenv("OBSERVER_TOKEN", "")
    get_settings.cache_clear()
    r = client.get(path, headers={"X-Observer-Token": "anything"})
    assert r.status_code == 503
    assert "OBSERVER_TOKEN" in r.json()["detail"]
    assert r.headers["cache-control"] == "no-store"


def test_same_value_as_admin_token_refused(client, monkeypatch):
    same = "same-value-for-both-tokens-0123456789"  # 32자 이상 — 길이 검사 뒤의 분기를 본다
    monkeypatch.setenv("ADMIN_TOKEN", same)
    monkeypatch.setenv("OBSERVER_TOKEN", same)
    get_settings.cache_clear()
    r = client.get("/observe/keys", headers={"X-Observer-Token": same})
    assert r.status_code == 503
    assert "differ" in r.json()["detail"]


@pytest.mark.parametrize("path", ENDPOINTS)
def test_missing_token_401(client, observer, path):
    r = client.get(path)
    assert r.status_code == 401
    assert "X-Observer-Token" in r.json()["detail"]
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ENDPOINTS)
def test_wrong_token_403(client, observer, path):
    r = client.get(path, headers={"X-Observer-Token": OBSERVER + "x"})
    assert r.status_code == 403


def test_non_ascii_token_403_not_500(client, observer):
    r = client.get("/observe/keys", headers={"X-Observer-Token": "t\xe9st".encode("latin-1")})
    assert r.status_code == 403


@pytest.mark.parametrize("path", ENDPOINTS)
def test_admin_token_cannot_open_observe(client, observer, admin_token, path):
    # 관리자 토큰을 관측 헤더에 넣어도, 관리자 헤더로 보내도 열리지 않는다.
    assert client.get(path, headers={"X-Observer-Token": admin_token}).status_code == 403
    assert client.get(path, headers={"X-Admin-Token": admin_token}).status_code == 401


def test_api_key_cannot_open_observe(client, observer, issued_key):
    r = client.get("/observe/keys", headers={"X-API-Key": issued_key["key"]})
    assert r.status_code == 401


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("POST", "/admin/keys", {"project": "evil"}),
        ("GET", "/admin/keys", None),
        ("DELETE", "/admin/keys/mk_whatever", None),
        ("GET", "/admin/usage/mk_whatever", None),
        ("POST", "/v1/kb/collections", {"name": "evil"}),
        ("DELETE", "/v1/kb/collections/evil", None),
        ("GET", "/v1/dataset", None),
        ("POST", "/v1/news/fetch", {}),
    ],
)
def test_observer_token_cannot_write_or_admin(client, observer, method, path, body):
    for headers in ({"X-Admin-Token": OBSERVER}, {"X-Observer-Token": OBSERVER, "X-Admin-Token": OBSERVER}):
        r = client.request(method, path, headers=headers, json=body)
        assert r.status_code == 403, (method, path, r.status_code, r.text)


def test_observer_token_is_not_an_api_key(client, observer):
    r = client.post("/v1/embed", headers={"X-API-Key": OBSERVER}, json={"text": "x"})
    assert r.status_code == 401


def test_compare_digest_used(client, observer, admin_token, monkeypatch):
    calls = []
    real = auth.secrets.compare_digest

    def spy(a, b):
        calls.append(1)
        return real(a, b)

    monkeypatch.setattr(auth.secrets, "compare_digest", spy)
    assert client.get("/observe/keys", headers={"X-Observer-Token": OBSERVER}).status_code == 200
    n_obs = len(calls)
    assert n_obs >= 1
    assert client.get("/admin/keys", headers={"X-Admin-Token": admin_token}).status_code == 200
    assert len(calls) > n_obs


# ---------------------------------------------------------------- /observe/keys

def test_keys_fields_and_no_secrets(client, observer, admin_token):
    k_all = _issue(client, admin_token, "alpha")
    k_scoped = _issue(client, admin_token, "beta", rpm=7, rpd=70,
                      allowed_collections=[SECRET_COLLECTION, "news.*"])
    client.delete(f"/admin/keys/{k_all}", headers={"X-Admin-Token": admin_token})

    r = client.get("/observe/keys", headers=observer)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    keys = {k["key_id"]: k for k in r.json()["keys"]}
    assert set(keys) == {_kid(k_all), _kid(k_scoped)}

    a, b = keys[_kid(k_all)], keys[_kid(k_scoped)]
    assert set(a) == {"key_id", "project", "created_at", "disabled", "rpm", "rpd", "allowed_collections"}
    assert a["project"] == "alpha" and a["disabled"] is True and a["allowed_collections"] == "all"
    assert b["project"] == "beta" and b["disabled"] is False
    assert (b["rpm"], b["rpd"], b["allowed_collections"]) == (7, 70, 2)

    text = r.text
    for k in (k_all, k_scoped):
        assert k not in text
        assert k[:8] not in text and k[-4:] + '"' not in text
    assert "key_preview" not in text and "..." not in text
    assert SECRET_COLLECTION not in text and "news." not in text


async def test_key_id_stored_on_issue_and_computed_for_legacy(client, observer, admin_token, fake_redis):
    new = _issue(client, admin_token, "fresh")
    assert await fake_redis.hget(f"apikey:{new}", "key_id") == _kid(new)

    legacy = "mk_legacy_key_without_key_id_field"
    await fake_redis.hset(f"apikey:{legacy}", mapping={
        "project": "legacy", "created_at": "2026-01-01T00:00:00+00:00",
        "rpm": "60", "rpd": "100", "disabled": "0", "allowed_collections": '["*"]',
    })
    await fake_redis.sadd("apikey:index", legacy)

    ids = {k["key_id"]: k["project"] for k in client.get("/observe/keys", headers=observer).json()["keys"]}
    assert ids[_kid(legacy)] == "legacy"
    assert ids[_kid(new)] == "fresh"


# ---------------------------------------------------------------- /observe/usage

@pytest.mark.parametrize("days,status", [(None, 200), (1, 200), (90, 200), (0, 422), (91, 422), ("abc", 422), (-1, 422)])
def test_usage_days_bounds(client, observer, days, status):
    params = {} if days is None else {"days": days}
    r = client.get("/observe/usage", headers=observer, params=params)
    assert r.status_code == status, r.text
    if status == 200:
        body = r.json()
        n = 7 if days is None else days
        assert body["days"] == n and len(body["daily"]) == n
        today = datetime.now(timezone.utc).date()
        assert body["to"] == today.isoformat()
        assert body["from"] == (today - timedelta(days=n - 1)).isoformat()


def test_usage_contents(client, observer, admin_token, respx_mock_ollama):
    key = _issue(client, admin_token, "gamma", allowed_collections=[SECRET_COLLECTION])
    h = {"X-API-Key": key}
    client.post("/v1/embed", headers=h, json={"text": "a"})
    client.post("/v1/embed", headers=h, json={"text": "b"})
    client.get(f"/v1/kb/{SECRET_COLLECTION}/stats", headers=h)

    r = client.get("/observe/usage", headers=observer, params={"days": 1})
    assert r.status_code == 200
    day = r.json()["daily"][0]
    kid = _kid(key)
    assert day["calls_by_key"] == {kid: 3}
    rows = {(x["key_id"], x["route"], x["status_class"]): x for x in day["routes"]}
    embed = rows[(kid, "POST /v1/embed", "2xx")]
    assert embed["count"] == 2 and embed["avg_ms"] >= 0 and embed["max_ms"] >= 0
    assert (kid, "GET /v1/kb/{collection}/stats", "4xx") in rows

    text = r.text
    assert key not in text and key[:8] not in text
    assert SECRET_COLLECTION not in text


# ---------------------------------------------------------------- /observe/summary

def test_summary_totals_and_top_routes(client, observer, admin_token, respx_mock_ollama):
    key = _issue(client, admin_token, "delta", rpm=3)
    h = {"X-API-Key": key}
    for _ in range(3):
        assert client.post("/v1/embed", headers=h, json={"text": "a"}).status_code == 200
    assert client.post("/v1/embed", headers=h, json={"text": "a"}).status_code == 429
    client.get("/health")
    client.get("/nope")

    r = client.get("/observe/summary", headers=observer)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    s = r.json()
    t = s["today"]
    # /admin/keys 발급 1 + embed 4 + /health 1 + /nope 1 (이 summary 요청 자체는 응답 후 기록)
    assert t["total"] == 7
    assert t["rate_limited_429"] == 1
    assert t["errors_4xx"] == 1
    assert t["errors_5xx"] == 0 and t["error_rate"] == 0.0
    assert t["client_error_rate"] == round(1 / 7, 4)
    assert s["last_7_days"]["total"] == 7

    top = s["top_routes_by_key"]
    assert top[_kid(key)][0] == {"route": "POST /v1/embed", "count": 4}
    assert len(top[_kid(key)]) <= 5
    assert key not in r.text


def test_observe_requests_metered_as_observer(client, observer, fake_redis):
    client.get("/observe/keys", headers=observer)
    r = client.get("/observe/summary", headers=observer)
    assert r.json()["top_routes_by_key"]["observer"] == [{"route": "GET /observe/keys", "count": 1}]


def test_top_routes_capped_at_5(client, observer, admin_token, respx_mock_ollama):
    key = _issue(client, admin_token, "many")
    h = {"X-API-Key": key}
    for p in ["/v1/embed", "/v1/generate", "/v1/chat", "/v1/analyze/trading-signal",
              "/v1/analyze/news-sentiment", "/v1/kb/x/search"]:
        client.post(p, headers=h, json={})
    top = client.get("/observe/summary", headers=observer).json()["top_routes_by_key"][_kid(key)]
    assert len(top) == 5


# ---------------------------------------------------------------- 분당 상한

def test_default_observer_rate_limit_is_60():
    assert auth.OBSERVER_RATE_LIMIT_PER_MIN == 60


def test_observer_rate_limit(client, observer, monkeypatch):
    # 60회를 다 돌리면 분 경계를 넘어 카운터가 초기화될 수 있다 — 상한을 줄여 같은 분 안에서 확인.
    monkeypatch.setattr(auth, "OBSERVER_RATE_LIMIT_PER_MIN", 3)
    for i in range(auth.OBSERVER_RATE_LIMIT_PER_MIN):
        assert client.get("/observe/keys", headers=observer).status_code == 200, i
    r = client.get("/observe/keys", headers=observer)
    assert r.status_code == 429
    assert 0 <= int(r.headers["retry-after"]) <= 60


def test_invalid_tokens_do_not_consume_observer_quota(client, observer, monkeypatch):
    monkeypatch.setattr(auth, "OBSERVER_RATE_LIMIT_PER_MIN", 3)
    for _ in range(auth.OBSERVER_RATE_LIMIT_PER_MIN + 5):
        assert client.get("/observe/keys", headers={"X-Observer-Token": "bad"}).status_code == 403
    assert client.get("/observe/keys", headers=observer).status_code == 200


# ---------------------------------------------------------------- Reviewer·Codex C2 보강 (D-2·D-3·D-4)

@pytest.mark.parametrize("length,status", [(31, 503), (32, 200)])
def test_observer_token_min_length(client, monkeypatch, admin_token, length, status):
    token = "o" * length
    monkeypatch.setenv("OBSERVER_TOKEN", token)
    get_settings.cache_clear()
    r = client.get("/observe/keys", headers={"X-Observer-Token": token})
    assert r.status_code == status, r.text
    if status == 503:
        assert "too short" in r.json()["detail"]
        assert r.headers["cache-control"] == "no-store"
    # 관리자 경로는 길이 규칙과 무관(conftest ADMIN_TOKEN 은 32자 미만)
    assert len(admin_token) < 32
    assert client.get("/admin/keys", headers={"X-Admin-Token": admin_token}).status_code == 200


def test_short_token_checked_before_header(client, monkeypatch):
    monkeypatch.setenv("OBSERVER_TOKEN", "short")
    get_settings.cache_clear()
    assert client.get("/observe/keys").status_code == 503


@pytest.mark.parametrize("days", [0, 91, "abc"])
def test_observe_422_is_no_store(client, observer, days):
    r = client.get("/observe/usage", headers=observer, params={"days": days})
    assert r.status_code == 422
    assert r.headers["cache-control"] == "no-store"
    assert isinstance(r.json()["detail"], list)


def test_other_422_unchanged(client, issued_key):
    r = client.post("/v1/embed", headers={"X-API-Key": issued_key["key"]}, json={})
    assert r.status_code == 422
    assert "cache-control" not in r.headers
    assert isinstance(r.json()["detail"], list)


def test_utc_day_even_when_local_tz_is_kst(client, observer, monkeypatch, fake_redis):
    import time as _time
    from datetime import datetime as real_datetime

    fixed = real_datetime(2026, 10, 10, 16, 30, tzinfo=timezone.utc)  # KST 2026-10-11 01:30

    class FakeDatetime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return fixed.astimezone().replace(tzinfo=None)
            return fixed.astimezone(tz)

    monkeypatch.setenv("TZ", "Asia/Seoul")
    _time.tzset()
    try:
        assert fixed.astimezone().strftime("%Y-%m-%d") == "2026-10-11"  # 로컬 기준이면 다음 날
        monkeypatch.setattr(metering, "datetime", FakeDatetime)
        monkeypatch.setattr(observe_routes, "datetime", FakeDatetime)
        assert client.get("/health").status_code == 200
        r = client.get("/observe/usage", headers=observer, params={"days": 1})
        assert r.json()["to"] == "2026-10-10"
    finally:
        monkeypatch.delenv("TZ")
        _time.tzset()


async def test_utc_day_written_to_redis(client, observer, monkeypatch, fake_redis):
    import time as _time
    from datetime import datetime as real_datetime

    fixed = real_datetime(2026, 10, 10, 16, 30, tzinfo=timezone.utc)

    class FakeDatetime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return fixed.astimezone().replace(tzinfo=None)
            return fixed.astimezone(tz)

    monkeypatch.setenv("TZ", "Asia/Seoul")
    _time.tzset()
    try:
        monkeypatch.setattr(metering, "datetime", FakeDatetime)
        client.get("/health")
    finally:
        monkeypatch.delenv("TZ")
        _time.tzset()
    assert await fake_redis.hget("metr:2026-10-10", "-|GET /health|2xx") == "1"
    assert not await fake_redis.exists("metr:2026-10-11")


@pytest.mark.parametrize("path,target,attr", [
    ("/observe/keys", observe_routes, "list_keys_for_observer"),
    ("/observe/usage", metering, "read_days"),
    ("/observe/summary", metering, "read_days"),
])
def test_observe_redis_failure_503(client, observer, monkeypatch, path, target, attr):
    async def broken(*a, **k):
        raise RedisConnectionError("redis://secret-host:6379 refused")

    monkeypatch.setattr(target, attr, broken)
    r = client.get(path, headers=observer)
    assert r.status_code == 503
    assert r.headers["cache-control"] == "no-store"
    assert "secret-host" not in r.text and "refused" not in r.text


def test_observe_usage_calls_failure_503(client, observer, monkeypatch):
    async def broken(*a, **k):
        raise RedisConnectionError("redis://secret-host:6379 refused")

    monkeypatch.setattr(observe_routes, "daily_calls_by_key_id", broken)
    r = client.get("/observe/usage", headers=observer)
    assert r.status_code == 503 and "secret-host" not in r.text


def test_observer_auth_redis_failure_503(client, observer, monkeypatch):
    class Broken:
        def pipeline(self, *a, **k):
            raise RedisConnectionError("redis://secret-host:6379 refused")

    monkeypatch.setattr(store, "get_redis", lambda: Broken())
    r = client.get("/observe/keys", headers=observer)
    assert r.status_code == 503
    assert r.headers["cache-control"] == "no-store"
    assert "secret-host" not in r.text


async def test_usage_avg_and_max_exact(client, observer, fake_redis):
    day = metering.day_of()
    field = "abc123abc123|GET /v1/models|2xx"
    await fake_redis.hset(f"metr:{day}", mapping={field: "4", f"{field}|ms": "100"})
    await fake_redis.zadd(f"metr:max:{day}", {field: 70.5})
    r = client.get("/observe/usage", headers=observer, params={"days": 1})
    rows = {(x["key_id"], x["route"], x["status_class"]): x for x in r.json()["daily"][0]["routes"]}
    row = rows[("abc123abc123", "GET /v1/models", "2xx")]
    assert row["count"] == 4
    assert row["avg_ms"] == 25.0
    assert row["max_ms"] == 70.5


async def test_observer_rate_counter_ttl(client, observer, fake_redis):
    assert client.get("/observe/keys", headers=observer).status_code == 200
    names = await fake_redis.keys("rl:obs:*")
    assert len(names) == 1
    ttl = await fake_redis.ttl(names[0])
    assert 0 < ttl <= 90
