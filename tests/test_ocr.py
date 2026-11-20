"""task-013 OCR 전용 진입점 — 도우미 대역(파이썬 가짜 실행 파일)으로 라우트·실행 모듈을 검증한다.

가짜 도우미는 입력 바이트 앞부분의 표지(MODE:…)로 동작을 고른다. 인식 결과에는 일부러
눈에 띄는 글자(SECRET_TEXT)·좌표(SECRET_COORD)를 넣어, 로그·계량·오류 바디에 새지 않는지 단언한다.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sys
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import store
from app.config import get_settings
from app.ocr import OcrError, OcrRuntime, run_process, sniff_format, validate_output
from app.ocr_main import create_asgi_app

SECRET_TEXT = "SECRET_글자_7f3a"
SECRET_COORD = 0.123457
REQUEST_ID = "01JDTESTREQUESTID000000001"
PNG = b"\x89PNG\r\n\x1a\n"

FAKE_HELPER = r'''#!{python} -I
import json, os, subprocess, sys, time

PID_DIR = {pid_dir!r}
SECRET = {secret!r}
COORD = {coord!r}
args = sys.argv[1:]

if "--version" in args:
    print("9.9.9-fake")
    sys.exit(0)
if "--self-test" in args:
    print(json.dumps({{"self_test": "pass", "expected": 2, "matched": 2, "line_count": 2, "recognize_ms": 12.5}}))
    sys.exit(0)

data = sys.stdin.buffer.read()
head = data[:256]

def has(mode):
    return ("MODE:" + mode + ";").encode() in head

def engine():
    return {{"name": "apple-vision", "request": "VNRecognizeTextRequest", "revision": 3,
             "os_version": "Version 26.4.1 (Build fake)", "recognition_level": "accurate",
             "languages": ["ko-KR", "en-US"], "language_correction": False,
             "automatic_language_detection": False}}

def line(text, x=COORD):
    return {{"text": text, "confidence": 0.5, "box": {{"x": x, "y": 0.2, "w": 0.3, "h": 0.05}}}}

def emit(lines, version="9.9.9-fake"):
    out = {{"helper_version": version, "engine": engine(),
            "image": {{"format": "png", "bytes": len(data), "pixel_width": 640, "pixel_height": 480,
                      "exif_orientation": 1}},
            "lines": lines, "recognize_ms": 3.25}}
    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    sys.exit(0)

for code in (10, 11, 12, 20, 99):
    if has("EXIT%d" % code):
        sys.stderr.write("stderr leak " + SECRET + "\n")
        sys.exit(code)
if has("SLEEP_CHILD"):
    child = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(60)"])
    with open(os.path.join(PID_DIR, "child.pid"), "w") as f:
        f.write(str(child.pid))
    with open(os.path.join(PID_DIR, "self.pid"), "w") as f:
        f.write(str(os.getpid()))
    time.sleep(60)
if has("FLOOD"):
    with open(os.path.join(PID_DIR, "self.pid"), "w") as f:
        f.write(str(os.getpid()))
    chunk = b"x" * 1048576
    while True:
        sys.stdout.buffer.write(chunk)
if has("HUGEINT"):
    emit([{{"text": SECRET, "confidence": 10 ** 400, "box": {{"x": 0.1, "y": 0.2, "w": 0.3, "h": 0.05}}}}])
if has("NANTOKEN"):
    sys.stdout.write('{{"helper_version": "9.9.9-fake", "recognize_ms": NaN}}')
    sys.exit(0)
if has("SLOW"):
    time.sleep(1.0)
if has("EMPTY"):
    emit([])
if has("BADJSON"):
    sys.stdout.write("not json " + SECRET)
    sys.exit(0)
if has("BADBOX"):
    emit([line(SECRET, x=1.5)])
if has("VERSION"):
    emit([line(SECRET)], version="0.0.1-other")
emit([line(SECRET), line("second line")])
'''


def _sha256(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def image(mode: str = "OK", magic: bytes = PNG, size: int = 0) -> bytes:
    body = magic + f"MODE:{mode};".encode()
    if size > len(body):
        body += b"\0" * (size - len(body))
    return body


@pytest.fixture
def fake_helper(tmp_path):
    pid_dir = tmp_path / "pids"
    pid_dir.mkdir()
    path = tmp_path / "fake-ocr-helper"
    path.write_text(FAKE_HELPER.format(
        python=sys.executable, pid_dir=str(pid_dir), secret=SECRET_TEXT, coord=SECRET_COORD,
    ))
    path.chmod(0o700)
    return SimpleNamespace(path=str(path), sha=_sha256(str(path)), pid_dir=pid_dir)


@pytest.fixture
def make_app(monkeypatch, fake_helper):
    def _make(**overrides):
        env = {
            "OCR_HELPER_PATH": fake_helper.path,
            "OCR_HELPER_SHA256": fake_helper.sha,
            "OCR_ALLOWED_CLIENT_IPS": "127.0.0.1,::1",
        }
        env.update({k.upper(): str(v) for k, v in overrides.items()})
        for k, v in env.items():
            monkeypatch.setenv(k, v)
        get_settings.cache_clear()
        return create_asgi_app()
    return _make


@pytest.fixture
async def api_key() -> str:
    info = await store.create_api_key("pytest-ocr")
    return info["key"]


def _client(app, host: str = "127.0.0.1") -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(host, 40000), raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="https://ocr.test")


def _headers(key: str | None, **extra: str) -> dict[str, str]:
    h = {"X-Request-Id": REQUEST_ID, "Content-Type": "application/octet-stream"}
    if key is not None:
        h["X-API-Key"] = key
    h.update(extra)
    return h


async def _post(app, key, body=None, *, host="127.0.0.1", **headers):
    async with _client(app, host) as c:
        return await c.post("/v1/ocr/image", content=image() if body is None else body,
                            headers=_headers(key, **headers))


def _err(r) -> str:
    return r.json()["detail"]["error"]


# ---------------------------------------------------------------- 성공·빈 결과


async def test_success_matches_contract_shape(make_app, api_key):
    r = await _post(make_app(), api_key)
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    body = r.json()
    assert body["schema_version"] == 1
    assert body["request_id"] == REQUEST_ID
    assert body["engine"] == {
        "name": "apple-vision", "request": "VNRecognizeTextRequest", "revision": 3,
        "os_version": "Version 26.4.1 (Build fake)", "recognition_level": "accurate",
        "languages": ["ko-KR", "en-US"], "language_correction": False,
        "automatic_language_detection": False, "helper_version": "9.9.9-fake",
    }
    assert body["image"]["format"] == "png" and body["image"]["pixel_width"] == 640
    assert body["line_count"] == 2
    assert [ln["index"] for ln in body["lines"]] == [0, 1]
    assert body["lines"][0]["text"] == SECRET_TEXT
    assert set(body["lines"][0]["box"]) == {"x", "y", "w", "h"}
    assert body["notices"] == []
    assert set(body["timing_ms"]) == {"queue", "recognize", "total"}
    assert body["timing_ms"]["recognize"] == 3.2 or body["timing_ms"]["recognize"] == 3.3


async def test_empty_result_is_200_with_no_text_notice(make_app, api_key):
    r = await _post(make_app(), api_key, image("EMPTY"))
    assert r.status_code == 200
    body = r.json()
    assert body["lines"] == [] and body["line_count"] == 0
    assert body["notices"] == ["NO_TEXT"]


# ---------------------------------------------------------------- 요청 검증(③)


async def test_body_over_limit_is_413_before_reading(make_app, api_key, fake_helper):
    app = make_app(ocr_max_body_bytes=1000)
    r = await _post(app, api_key, image(size=1001))
    assert r.status_code == 413 and _err(r) == "ocr_image_too_large"
    r = await _post(app, api_key, image(size=1000))
    assert r.status_code == 200


async def test_chunked_body_without_content_length_is_400(make_app, api_key):
    async def gen():
        yield image()

    async with _client(make_app()) as c:
        r = await c.post("/v1/ocr/image", content=gen(), headers=_headers(api_key))
    assert r.status_code == 400 and _err(r) == "ocr_bad_request"


async def test_empty_body_is_400(make_app, api_key):
    r = await _post(make_app(), api_key, b"")
    assert r.status_code == 400 and _err(r) == "ocr_bad_request"


@pytest.mark.parametrize("rid", [None, "short", "01JDTESTREQUESTID00000000/", "x" * 37, "01JDTEST REQUESTID000000001"])
async def test_bad_request_id_is_400(make_app, api_key, rid):
    headers = _headers(api_key)
    if rid is None:
        headers.pop("X-Request-Id")
    else:
        headers["X-Request-Id"] = rid
    async with _client(make_app()) as c:
        r = await c.post("/v1/ocr/image", content=image(), headers=headers)
    assert r.status_code == 400 and _err(r) == "ocr_bad_request"


@pytest.mark.parametrize("value", ["abc", "0", "-5", "1.5"])
async def test_bad_deadline_header_is_400(make_app, api_key, value):
    r = await _post(make_app(), api_key, **{"X-OCR-Deadline-Ms": value})
    assert r.status_code == 400 and _err(r) == "ocr_bad_request"


async def test_unsupported_magic_is_415_without_running_helper(make_app, api_key, monkeypatch):
    app = make_app()
    called = []

    async def fake_run(*a, **k):  # pragma: no cover — 불리면 실패
        called.append(1)
        raise AssertionError("helper must not run")

    monkeypatch.setattr(app.app.state.ocr.helper, "run", fake_run)
    r = await _post(app, api_key, b"GIF89a" + b"\0" * 32)
    assert r.status_code == 415 and _err(r) == "ocr_unsupported_format"
    assert called == []


# ---------------------------------------------------------------- 도우미 종료 코드·출력 검증


@pytest.mark.parametrize("mode,status,error", [
    ("EXIT10", 422, "ocr_image_undecodable"),
    ("EXIT11", 415, "ocr_unsupported_format"),
    ("EXIT12", 422, "ocr_image_dimensions_exceeded"),
    ("EXIT20", 500, "ocr_engine_error"),
    ("EXIT99", 500, "ocr_engine_error"),
    ("BADJSON", 500, "ocr_engine_error"),
    ("BADBOX", 500, "ocr_engine_error"),
    ("VERSION", 500, "ocr_engine_error"),
    ("HUGEINT", 500, "ocr_engine_error"),
    ("NANTOKEN", 500, "ocr_engine_error"),
])
async def test_helper_failures_map_to_contract_errors(make_app, api_key, mode, status, error):
    r = await _post(make_app(), api_key, image(mode))
    assert r.status_code == status and _err(r) == error
    assert r.headers["cache-control"] == "no-store"
    # 오류 바디에 인식 글자·도우미 표준 오류·내부 경로가 없다.
    assert SECRET_TEXT not in r.text
    assert "stderr" not in r.text and "fake-ocr-helper" not in r.text
    assert set(r.json()["detail"]) == {"error", "message"}


async def test_line_count_over_limit_is_engine_error(make_app, api_key):
    r = await _post(make_app(ocr_max_lines=1), api_key)
    assert r.status_code == 500 and _err(r) == "ocr_engine_error"


async def test_missing_helper_is_503(make_app, api_key, tmp_path):
    r = await _post(make_app(ocr_helper_path=str(tmp_path / "nope")), api_key)
    assert r.status_code == 503 and _err(r) == "ocr_unavailable"


async def test_sha_mismatch_or_unset_is_503(make_app, api_key):
    r = await _post(make_app(ocr_helper_sha256="0" * 64), api_key)
    assert r.status_code == 503 and _err(r) == "ocr_unavailable"
    r = await _post(make_app(ocr_helper_sha256=""), api_key)
    assert r.status_code == 503 and _err(r) == "ocr_unavailable"


async def test_helper_replaced_after_start_is_rehashed(make_app, api_key, fake_helper):
    app = make_app()
    assert (await _post(app, api_key)).status_code == 200
    with open(fake_helper.path, "a") as f:
        f.write("\n# replaced\n")
    r = await _post(app, api_key)
    assert r.status_code == 503 and _err(r) == "ocr_unavailable"


# ---------------------------------------------------------------- 시간 상한·프로세스 그룹


def _gone(pid: int, within: float = 5.0) -> bool:
    deadline = time.monotonic() + within
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


async def test_timeout_kills_whole_process_group(make_app, api_key, fake_helper):
    app = make_app(ocr_process_timeout_seconds=1.5)
    started = time.monotonic()
    r = await _post(app, api_key, image("SLEEP_CHILD"))
    assert r.status_code == 504 and _err(r) == "ocr_timeout"
    assert time.monotonic() - started < 10
    self_pid = int((fake_helper.pid_dir / "self.pid").read_text())
    child_pid = int((fake_helper.pid_dir / "child.pid").read_text())
    # 도우미가 띄운 자식(손자 프로세스)까지 사라진다 — 그룹 단위 SIGKILL.
    assert _gone(self_pid), "helper process survived"
    assert _gone(child_pid), "helper child process survived"
    assert app.app.state.ocr.active == 0
    # 슬롯이 반환됐다 — 다음 요청이 바로 처리된다.
    assert (await _post(app, api_key)).status_code == 200


async def test_client_deadline_shortens_but_never_extends(make_app, api_key, fake_helper):
    app = make_app(ocr_process_timeout_seconds=20)
    started = time.monotonic()
    r = await _post(app, api_key, image("SLEEP_CHILD"), **{"X-OCR-Deadline-Ms": "800"})
    assert r.status_code == 504
    assert time.monotonic() - started < 8
    assert _gone(int((fake_helper.pid_dir / "child.pid").read_text()))


# ---------------------------------------------------------------- 동시성·느린 업로드(C1-1)


async def test_saturated_slots_return_503_busy(make_app, api_key):
    app = make_app(ocr_max_concurrency=1, ocr_queue_wait_seconds=0.2)
    async with _client(app) as c:
        rs = await asyncio.gather(*[
            c.post("/v1/ocr/image", content=image("SLOW"), headers=_headers(api_key)) for _ in range(2)
        ])
    codes = sorted(r.status_code for r in rs)
    assert codes == [200, 503]
    busy = next(r for r in rs if r.status_code == 503)
    assert _err(busy) == "ocr_busy"
    assert int(busy.headers["retry-after"]) >= 1
    assert busy.headers["cache-control"] == "no-store"


async def test_slot_is_taken_before_body_is_read(make_app, api_key):
    """느린 업로드가 슬롯을 잡고 있는 동안 다른 요청은 대기열에서 기다린다(본문 수신 전 슬롯 확보)."""
    app = make_app(ocr_max_concurrency=1, ocr_queue_wait_seconds=0.3, ocr_upload_timeout_seconds=5)
    payload = image()

    async def slow():
        yield payload[:4]
        await asyncio.sleep(1.0)
        yield payload[4:]

    async with _client(app) as c:
        slow_req = asyncio.create_task(c.post(
            "/v1/ocr/image", content=slow(),
            headers=_headers(api_key, **{"Content-Length": str(len(payload))}),
        ))
        await asyncio.sleep(0.2)
        fast = await c.post("/v1/ocr/image", content=payload, headers=_headers(api_key))
        slow_r = await slow_req
    assert fast.status_code == 503 and _err(fast) == "ocr_busy"
    assert slow_r.status_code == 200


async def test_slow_upload_is_408_and_releases_slot(make_app, api_key):
    app = make_app(ocr_max_concurrency=1, ocr_upload_timeout_seconds=0.3)
    payload = image()

    async def trickle():
        yield payload[:4]
        await asyncio.sleep(2.0)
        yield payload[4:]

    async with _client(app) as c:
        r = await c.post("/v1/ocr/image", content=trickle(),
                         headers=_headers(api_key, **{"Content-Length": str(len(payload))}))
    assert r.status_code == 408 and _err(r) == "ocr_upload_timeout"
    assert (await _post(app, api_key)).status_code == 200


# ---------------------------------------------------------------- 출발 주소·인증(①②)


async def test_disallowed_origin_is_403_before_auth(make_app, api_key):
    app = make_app(ocr_allowed_client_ips="10.0.0.9")
    r = await _post(app, None)  # 키 없이도 403 — 출발 주소 검사가 인증보다 먼저
    assert r.status_code == 403 and _err(r) == "ocr_forbidden_origin"
    r = await _post(app, api_key)
    assert r.status_code == 403
    assert r.headers["cache-control"] == "no-store"


async def test_forged_forwarded_headers_are_ignored(make_app, api_key):
    app = make_app(ocr_allowed_client_ips="10.0.0.9")
    r = await _post(app, api_key, **{"X-Forwarded-For": "10.0.0.9", "X-Real-IP": "10.0.0.9", "Forwarded": "for=10.0.0.9"})
    assert r.status_code == 403
    app = make_app(ocr_allowed_client_ips="127.0.0.1")
    r = await _post(app, api_key, host="127.0.0.1", **{"X-Forwarded-For": "203.0.113.5"})
    assert r.status_code == 200


def test_origin_normalization():
    s = get_settings().model_copy(update={"ocr_allowed_client_ips": "127.0.0.1, ::1 ,125.177.194.26"})
    rt = OcrRuntime(s)
    assert rt.origin_allowed("127.0.0.1")
    assert rt.origin_allowed("::ffff:125.177.194.26")
    assert rt.origin_allowed("0:0:0:0:0:0:0:1")
    assert not rt.origin_allowed("125.177.194.27")
    assert not rt.origin_allowed(None)
    assert not rt.origin_allowed("")


async def test_missing_or_invalid_key_is_401(make_app):
    r = await _post(make_app(), None)
    assert r.status_code == 401
    assert r.headers["cache-control"] == "no-store"
    r = await _post(make_app(), "mk_invalid")
    assert r.status_code == 401


# ---------------------------------------------------------------- no-store·라우트 경계


async def test_every_response_is_no_store(make_app, api_key, monkeypatch):
    app = make_app()

    async def boom(*a, **k):
        raise RuntimeError("unexpected " + SECRET_TEXT)

    async with _client(app) as c:
        responses = [
            await c.get("/health"),
            await c.get("/health/deep"),
            await c.get("/nope"),
            await c.get("/v1/ocr/image"),          # 405
            await c.get("/docs"),                  # 404 — 문서 끔
            await c.get("/openapi.json"),
            await c.post("/admin/ocr/self-test"),  # 403 관리자 토큰 없음
        ]
        monkeypatch.setattr(app.app.state.ocr.helper, "run", boom)
        responses.append(await c.post("/v1/ocr/image", content=image(), headers=_headers(api_key)))
    assert [r.status_code for r in responses] == [200, 200, 404, 405, 404, 404, 403, 500]
    for r in responses:
        assert r.headers.get("cache-control") == "no-store", r.status_code
    assert SECRET_TEXT not in responses[-1].text


def test_plain_gateway_has_no_ocr_route(client):
    r = client.post("/v1/ocr/image", content=image(), headers={"X-Request-Id": REQUEST_ID})
    assert r.status_code == 404
    assert client.post("/admin/ocr/self-test").status_code == 404


# ---------------------------------------------------------------- 로그·계량에 글자·좌표 없음


async def test_logs_and_metering_never_contain_text_or_coordinates(make_app, api_key, caplog, fake_redis):
    caplog.set_level(logging.DEBUG)
    app = make_app()
    statuses = []
    for body in (image(), image("EMPTY"), image("EXIT20"), image("BADJSON"), image("BADBOX")):
        statuses.append((await _post(app, api_key, body)).status_code)
    assert statuses == [200, 200, 500, 500, 500]

    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("ocr.request")]
    assert len(lines) == 5
    assert all(f"request_id={REQUEST_ID}" in ln for ln in lines)
    assert "status=200" in lines[0] and "lines=2" in lines[0] and "format=png" in lines[0]
    assert "exit=20" in lines[2] and "error=ocr_engine_error" in lines[2]
    text = caplog.text + "\n".join(lines)
    for needle in (SECRET_TEXT, str(SECRET_COORD), "second line", "MODE:", "stderr leak"):
        assert needle not in text, needle

    keys = await fake_redis.keys("*")
    assert any(k.startswith("metr:") for k in keys)
    dump = []
    for k in keys:
        t = await fake_redis.type(k)
        if t == "hash":
            dump += [f"{f}={v}" for f, v in (await fake_redis.hgetall(k)).items()]
        elif t == "zset":
            dump += [m for m, _ in await fake_redis.zrange(k, 0, -1, withscores=True)]
        elif t == "string":
            dump.append(str(await fake_redis.get(k)))
        dump.append(k)
    blob = "\n".join(dump)
    assert "POST /v1/ocr/image" in blob
    for needle in (SECRET_TEXT, str(SECRET_COORD), "second line"):
        assert needle not in blob, needle


# ---------------------------------------------------------------- 상태 확인·관리자 자체 시험


async def test_health_deep_reports_helper_state(make_app, tmp_path):
    async with _client(make_app()) as c:
        r = await c.get("/health/deep")
    assert r.json() == {"redis": True, "ocr": {
        "helper_present": True, "helper_version": "9.9.9-fake", "helper_sha256_ok": True}}
    async with _client(make_app(ocr_helper_sha256="f" * 64)) as c:
        r = await c.get("/health/deep")
    assert r.json()["ocr"] == {"helper_present": True, "helper_version": None, "helper_sha256_ok": False}
    async with _client(make_app(ocr_helper_path=str(tmp_path / "missing"))) as c:
        r = await c.get("/health/deep")
    assert r.json()["ocr"] == {"helper_present": False, "helper_version": None, "helper_sha256_ok": False}


async def test_health_deep_respects_origin_but_health_stays_open(make_app):
    # Reviewer L1 — /health/deep 은 출발 주소 허용 목록, /health(liveness)는 그대로.
    app = make_app()
    async with _client(app, host="10.9.9.9") as c:
        deep = await c.get("/health/deep")
        live = await c.get("/health")
    assert deep.status_code == 403 and _err(deep) == "ocr_forbidden_origin"
    assert "helper" not in deep.text and "redis" not in deep.text
    assert deep.headers["cache-control"] == "no-store"
    assert live.status_code == 200 and live.json() == {"status": "ok"}
    async with _client(app, host="::ffff:127.0.0.1") as c:
        assert (await c.get("/health/deep")).status_code == 200


async def test_admin_self_test(make_app, admin_token):
    app = make_app()
    async with _client(app) as c:
        denied = await c.post("/admin/ocr/self-test", headers={"X-Admin-Token": "wrong"})
        ok = await c.post("/admin/ocr/self-test", headers={"X-Admin-Token": admin_token})
    assert denied.status_code == 403
    assert ok.status_code == 200
    body = ok.json()
    assert body["ok"] is True and body["expected"] == 2 and body["matched"] == 2
    assert body["helper_version"] == "9.9.9-fake"
    assert ok.headers["cache-control"] == "no-store"


async def test_admin_self_test_respects_origin(make_app, admin_token):
    async with _client(make_app(ocr_allowed_client_ips="10.0.0.9")) as c:
        r = await c.post("/admin/ocr/self-test", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 403


def test_lifespan_startup_with_testclient(make_app):
    with TestClient(make_app()) as c:
        assert c.get("/health").json() == {"status": "ok"}


# ---------------------------------------------------------------- 단위: 형식 판별·출력 검증


@pytest.mark.parametrize("data,expected", [
    (b"\xff\xd8\xff\xe0rest", "jpeg"),
    (PNG + b"rest", "png"),
    (b"RIFF\0\0\0\0WEBPVP8 ", "webp"),
    (b"II*\x00rest", "tiff"),
    (b"MM\x00*rest", "tiff"),
    (b"\0\0\0\x18ftypheic\0\0\0\0mif1heic", "heic"),
    (b"\0\0\0\x18ftypmif1\0\0\0\0mif1heic", "heic"),
    (b"\0\0\0\x18ftypavif\0\0\0\0mif1avif", None),
    (b"\0\0\0\x18ftypmif1\0\0\0\0mif1avif", None),
    (b"GIF89a", None),
    (b"%PDF-1.7", None),
    (b"<svg", None),
    (b"BM", None),
    (b"", None),
])
def test_sniff_format(data, expected):
    assert sniff_format(data) == expected


def _valid_output(**over) -> dict:
    out = {
        "helper_version": "1.0.0",
        "engine": {"name": "apple-vision", "request": "VNRecognizeTextRequest", "revision": 3,
                   "os_version": "v", "recognition_level": "accurate", "languages": ["ko-KR", "en-US"],
                   "language_correction": False, "automatic_language_detection": False},
        "image": {"format": "jpeg", "bytes": 10, "pixel_width": 2, "pixel_height": 3, "exif_orientation": 6},
        "lines": [{"text": "a", "confidence": 1, "box": {"x": 0, "y": 0, "w": 1, "h": 1}, "extra": "drop"}],
        "recognize_ms": 1.0,
        "unexpected": "dropped",
    }
    out.update(over)
    return out


def test_validate_output_keeps_only_known_fields():
    res = validate_output(json.dumps(_valid_output()).encode(), helper_version="1.0.0", max_lines=5)
    assert res["lines"] == [{"index": 0, "text": "a", "confidence": 1.0, "box": {"x": 0.0, "y": 0.0, "w": 1.0, "h": 1.0}}]
    assert "unexpected" not in res and res["engine"]["helper_version"] == "1.0.0"


@pytest.mark.parametrize("over", [
    {"lines": [{"text": "a", "confidence": 1.01, "box": {"x": 0, "y": 0, "w": 0, "h": 0}}]},
    {"lines": [{"text": "a", "confidence": True, "box": {"x": 0, "y": 0, "w": 0, "h": 0}}]},
    {"lines": [{"text": "a", "confidence": 0.5, "box": {"x": -0.1, "y": 0, "w": 0, "h": 0}}]},
    {"lines": [{"text": 5, "confidence": 0.5, "box": {"x": 0, "y": 0, "w": 0, "h": 0}}]},
    {"lines": [{"text": "a", "confidence": 0.5}]},
    {"image": {"format": "gif", "bytes": 1, "pixel_width": 1, "pixel_height": 1, "exif_orientation": 1}},
    {"image": {"format": "png", "bytes": 1, "pixel_width": 1, "pixel_height": 1, "exif_orientation": 9}},
    {"engine": {"name": "other"}},
    {"recognize_ms": float("nan")},
    {"helper_version": "2.0.0"},
])
def test_validate_output_rejects_contract_violations(over):
    with pytest.raises((ValueError, TypeError)):
        validate_output(json.dumps(_valid_output(**over)).encode(), helper_version="1.0.0", max_lines=5)


def test_validate_output_rejects_too_many_lines():
    many = _valid_output(lines=[{"text": "a", "confidence": 1, "box": {"x": 0, "y": 0, "w": 0, "h": 0}}] * 6)
    with pytest.raises(ValueError):
        validate_output(json.dumps(many).encode(), helper_version="1.0.0", max_lines=5)


@pytest.mark.parametrize("over", [
    {"recognize_ms": 10 ** 400},
    {"lines": [{"text": "a", "confidence": 10 ** 400, "box": {"x": 0, "y": 0, "w": 0, "h": 0}}]},
    {"lines": [{"text": "a", "confidence": 0.5, "box": {"x": -(10 ** 400), "y": 0, "w": 0, "h": 0}}]},
])
def test_validate_output_huge_integers_are_value_errors(over):
    # Reviewer L2 — float 범위 밖 정수가 OverflowError(→ 처리 안 된 500 트레이스백)로 새지 않는다.
    with pytest.raises(ValueError):
        validate_output(json.dumps(_valid_output(**over)).encode(), helper_version="1.0.0", max_lines=5)


@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
def test_validate_output_rejects_non_finite_tokens(token):
    raw = json.dumps(_valid_output()).replace('"recognize_ms": 1.0', f'"recognize_ms": {token}').encode()
    with pytest.raises(ValueError):
        validate_output(raw, helper_version="1.0.0", max_lines=5)


def test_validate_output_deep_nesting_is_rejected():
    raw = b'{"helper_version": "1.0.0", "x": ' + b"[" * 200_000 + b"]" * 200_000 + b"}"
    with pytest.raises((ValueError, RecursionError)):
        validate_output(raw, helper_version="1.0.0", max_lines=5)


# ---------------------------------------------------------------- 도우미 출력 상한·파이프(Reviewer L5)


async def test_helper_stdout_flood_is_cut_while_reading(make_app, api_key, fake_helper):
    app = make_app(ocr_process_timeout_seconds=15)
    started = time.monotonic()
    r = await _post(app, api_key, image("FLOOD"))
    elapsed = time.monotonic() - started
    assert r.status_code == 500 and _err(r) == "ocr_engine_error"
    assert elapsed < 10, elapsed  # 처리 상한(15초)까지 기다리지 않는다 — 읽는 중에 끊는다
    assert _gone(int((fake_helper.pid_dir / "self.pid").read_text())), "flooding helper survived"
    assert app.app.state.ocr.active == 0
    assert (await _post(app, api_key)).status_code == 200


_PIPE_PROG = (
    "import sys\n"
    "sys.stdout.buffer.write(b'o' * 1_000_000); sys.stdout.flush()\n"   # 입력을 읽기 전에 출력 1MB
    "sys.stderr.buffer.write(b'e' * 5_000_000); sys.stderr.flush()\n"   # 표준 오류 5MB(DEVNULL)
    "data = sys.stdin.buffer.read()\n"
    "sys.stdout.buffer.write(str(len(data)).encode())\n"
)


async def test_run_process_feeds_stdin_and_reads_stdout_concurrently():
    payload = b"i" * (6 * 1024 * 1024)
    rc, out = await asyncio.wait_for(
        run_process([sys.executable, "-I", "-c", _PIPE_PROG], payload, 20, max_output=2 * 1024 * 1024), 30)
    assert rc == 0
    assert out.startswith(b"o" * 1_000_000) and out[1_000_000:] == str(len(payload)).encode()


async def test_run_process_output_cap_raises_engine_error():
    prog = "import sys\nwhile True: sys.stdout.buffer.write(b'x' * 65536)\n"
    with pytest.raises(OcrError) as ei:
        await run_process([sys.executable, "-I", "-c", prog], None, 20, max_output=256 * 1024)
    assert ei.value.status == 500 and ei.value.error == "ocr_engine_error"


async def test_run_process_early_exit_with_unread_stdin_is_not_an_error():
    rc, out = await run_process([sys.executable, "-I", "-c", "import sys; sys.exit(11)"], b"z" * (4 * 1024 * 1024), 10)
    assert rc == 11 and out == b""


# ---------------------------------------------------------------- 처리 중 연결 끊김(C2 Codex 지적 2)


async def test_client_disconnect_during_processing_kills_helper_and_frees_slot(make_app, api_key, fake_helper, caplog):
    caplog.set_level(logging.INFO)
    app = make_app(ocr_process_timeout_seconds=15, ocr_max_concurrency=1)
    body = image("SLEEP_CHILD")
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
        "scheme": "https", "path": "/v1/ocr/image", "raw_path": b"/v1/ocr/image", "query_string": b"",
        "root_path": "", "client": ("127.0.0.1", 40001), "server": ("ocr.test", 443),
        "headers": [(k.lower().encode(), v.encode()) for k, v in {
            **_headers(api_key), "Content-Length": str(len(body)), "Host": "ocr.test"}.items()],
    }
    child_pid_file = fake_helper.pid_dir / "child.pid"
    sent_body = False

    async def receive():
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body, "more_body": False}
        # 도우미가 자식까지 띄운 뒤에 연결을 끊는다.
        for _ in range(200):
            if child_pid_file.exists():
                break
            await asyncio.sleep(0.05)
        return {"type": "http.disconnect"}

    sent = []

    async def send(message):
        sent.append(message)

    started = time.monotonic()
    await asyncio.wait_for(app(scope, receive, send), 10)
    assert time.monotonic() - started < 8  # 처리 상한(15초)까지 기다리지 않는다
    assert _gone(int(child_pid_file.read_text())), "helper child survived disconnect"
    assert _gone(int((fake_helper.pid_dir / "self.pid").read_text())), "helper survived disconnect"
    rt = app.app.state.ocr
    assert rt.active == 0
    # 슬롯(동시 1)이 반환됐다 — 다음 요청이 대기 없이 처리된다.
    assert (await _post(app, api_key)).status_code == 200
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("ocr.request")]
    assert any("status=499" in ln and "error=ocr_client_disconnected" in ln for ln in lines), lines
    assert SECRET_TEXT not in caplog.text
