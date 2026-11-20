"""task-013 실제 Swift 도우미 + Apple Vision 경로 (macOS 전용).

scripts/build-ocr-helper.sh 로 도우미를 tmp 경로(OCR_HELPER_DIR)에 컴파일한 뒤
① 도우미 자체 시험 ② 합성 PNG(순수 파이썬으로 만든 큰 블록 글자) 1장을 /v1/ocr/image 로 읽기
③ 디코드 전 픽셀 상한·깨진 파일·형식 위반의 실제 종료 코드 매핑을 확인한다.
swiftc 가 없는 환경(Ubuntu 등)이나 OCR_SKIP_REAL_HELPER=1 이면 건너뛴다.
"""
from __future__ import annotations

import os
import platform
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import httpx
import pytest

from app import store
from app.config import get_settings
from app.ocr_main import create_asgi_app

REPO = Path(__file__).resolve().parent.parent
REQUEST_ID = "01JDREALHELPERTEST00000001"

pytestmark = pytest.mark.skipif(
    platform.system() != "Darwin" or shutil.which("swiftc") is None or os.environ.get("OCR_SKIP_REAL_HELPER") == "1",
    reason="real OCR helper needs macOS + swiftc",
)

# 5x7 블록 글꼴 — Vision 이 읽을 수 있게 크게 확대해 그린다.
_FONT = {
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "4": ["00010", "00110", "01010", "10010", "11111", "00010", "00010"],
    "7": ["11111", "00001", "00010", "00100", "01000", "01000", "01000"],
    " ": ["00000"] * 7,
}


def _png(width: int, height: int, rows: list[bytes]) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\x00" + r for r in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)  # 8비트 회색조
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def _text_png(text: str, scale: int = 14) -> bytes:
    margin = 4 * scale
    glyph_w = 6 * scale
    width = margin * 2 + glyph_w * len(text)
    height = margin * 2 + 7 * scale
    rows = []
    for y in range(height):
        row = bytearray(b"\xff" * width)
        gy = (y - margin) // scale
        if 0 <= gy < 7 and y >= margin:
            for i, ch in enumerate(text):
                bits = _FONT[ch][gy]
                for gx, bit in enumerate(bits):
                    if bit == "1":
                        x0 = margin + i * glyph_w + gx * scale
                        row[x0:x0 + scale] = b"\x00" * scale
        rows.append(bytes(row))
    return _png(width, height, rows)


def _blank_png(width: int, height: int) -> bytes:
    return _png(width, height, [b"\xff" * width] * height)


def _bomb_png(width: int, height: int) -> bytes:
    """유효한 흰 PNG — 압축본은 작지만 풀면 크다(압축 폭탄). 헤더 속성으로 디코드 전에 거부돼야 한다."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    comp = zlib.compressobj(9)
    row = b"\x00" + b"\xff" * width
    idat = b"".join(comp.compress(row) for _ in range(height)) + comp.flush()
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


@pytest.fixture(scope="module")
def real_helper(tmp_path_factory):
    out_dir = os.environ.get("OCR_HELPER_TEST_DIR") or str(tmp_path_factory.mktemp("ocr-helper-build"))
    run = subprocess.run(
        ["bash", str(REPO / "scripts/build-ocr-helper.sh"), "--self-test"],
        env={**os.environ, "OCR_HELPER_DIR": out_dir},
        capture_output=True, text=True, timeout=600,
    )
    assert run.returncode == 0, run.stderr[-2000:]
    values = dict(line.split("=", 1) for line in run.stdout.strip().splitlines() if "=" in line)
    assert (Path(out_dir) / "current").is_symlink()
    assert (os.stat(out_dir).st_mode & 0o777) == 0o700
    # 같은 소스로 다시 부르면 컴파일을 건너뛴다.
    again = subprocess.run(["bash", str(REPO / "scripts/build-ocr-helper.sh")],
                           env={**os.environ, "OCR_HELPER_DIR": out_dir}, capture_output=True, text=True, timeout=120)
    assert again.returncode == 0 and "compile skipped" in again.stderr
    return values["OCR_HELPER_PATH"], values["OCR_HELPER_SHA256"]


def test_helper_cli_contract(real_helper):
    path, _ = real_helper
    assert subprocess.run([path, "--version"], capture_output=True, text=True).stdout.strip() == "1.0.0"
    st = subprocess.run([path, "--self-test"], capture_output=True, text=True, timeout=60)
    assert st.returncode == 0 and '"self_test":"pass"' in st.stdout
    cases = [
        (b"GIF89a" + b"\0" * 64, 11, "unsupported_format"),
        (b"\xff\xd8\xff\xe0" + b"\0" * 64, 10, "undecodable"),          # JPEG 머리만, 몸통 없음
        (_bomb_png(12_001, 10), 12, "dimensions_exceeded"),       # 긴 변 초과
        (_bomb_png(8_000, 8_000), 12, "dimensions_exceeded"),     # 64MP > 60MP
        (b"", 11, "unsupported_format"),
    ]
    for data, code, tag in cases:
        r = subprocess.run([path], input=data, capture_output=True, timeout=60)
        assert r.returncode == code, (tag, r.returncode)
        assert r.stdout == b""
        assert r.stderr.decode().strip() == tag  # 표준 오류는 고정 코드 한 줄
    r = subprocess.run([path, "--max-bytes", "10"], input=b"\x89PNG\r\n\x1a\n" + b"\0" * 20, capture_output=True)
    assert r.returncode == 13
    r = subprocess.run([path, "--bogus"], capture_output=True)
    assert r.returncode == 2


@pytest.fixture
def real_app(monkeypatch, real_helper):
    path, sha = real_helper
    monkeypatch.setenv("OCR_HELPER_PATH", path)
    monkeypatch.setenv("OCR_HELPER_SHA256", sha)
    monkeypatch.setenv("OCR_ALLOWED_CLIENT_IPS", "127.0.0.1")
    get_settings.cache_clear()
    return create_asgi_app()


async def _post(app, key, data):
    transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 40001))
    async with httpx.AsyncClient(transport=transport, base_url="https://ocr.test", timeout=60) as c:
        return await c.post("/v1/ocr/image", content=data, headers={
            "X-API-Key": key, "X-Request-Id": REQUEST_ID, "Content-Type": "application/octet-stream"})


async def test_real_vision_reads_synthetic_image(real_app):
    key = (await store.create_api_key("pytest-ocr-real"))["key"]
    r = await _post(real_app, key, _text_png("HELLO 47"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["engine"]["helper_version"] == "1.0.0"
    assert body["engine"]["languages"] == ["ko-KR", "en-US"]
    assert body["image"]["format"] == "png" and body["image"]["exif_orientation"] == 1
    assert body["line_count"] >= 1
    seen = "".join(ln["text"] for ln in body["lines"]).replace(" ", "").upper()
    # 블록 글꼴의 O 는 D 로 읽힐 수 있어(언어 교정 끔) HELL·47 만 단언한다.
    assert "HELL" in seen and "47" in seen, seen
    for ln in body["lines"]:
        b = ln["box"]
        assert 0 <= b["x"] <= 1 and 0 <= b["y"] <= 1 and b["x"] + b["w"] <= 1.0001 and b["y"] + b["h"] <= 1.0001
        assert 0 <= ln["confidence"] <= 1
    # 왼쪽 위 원점: 글자 띠는 이미지 가운데쯤(위 여백 4칸 / 전체 15칸)
    assert 0.15 < body["lines"][0]["box"]["y"] < 0.45
    assert body["timing_ms"]["recognize"] > 0

    blank = await _post(real_app, key, _blank_png(400, 200))
    assert blank.status_code == 200 and blank.json()["notices"] == ["NO_TEXT"]

    bomb = await _post(real_app, key, _bomb_png(8_000, 8_000))
    assert bomb.status_code == 422 and bomb.json()["detail"]["error"] == "ocr_image_dimensions_exceeded"

    broken = await _post(real_app, key, b"\xff\xd8\xff\xe0" + b"\0" * 64)
    assert broken.status_code == 422 and broken.json()["detail"]["error"] == "ocr_image_undecodable"


async def test_real_admin_self_test(real_app, admin_token):
    transport = httpx.ASGITransport(app=real_app, client=("127.0.0.1", 40002))
    async with httpx.AsyncClient(transport=transport, base_url="https://ocr.test", timeout=60) as c:
        r = await c.post("/admin/ocr/self-test", headers={"X-Admin-Token": admin_token})
        deep = await c.get("/health/deep")
    assert r.status_code == 200 and r.json()["ok"] is True, r.text
    assert deep.json()["ocr"] == {"helper_present": True, "helper_version": "1.0.0", "helper_sha256_ok": True}

