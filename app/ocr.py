"""OCR 도우미 실행 모듈 (task-013) — Swift 도우미(tools/ocr-helper)를 요청마다 실행한다.

계약 정본: TheSecondBrain/docs/phase0/p0-3-ocr-endpoint-contract.md §2·§5·§6·§7·§8.

실행 규칙
  - 셸 없이 argv 로 실행(asyncio.create_subprocess_exec), 이미지 바이트는 표준 입력으로만 넘긴다
    (디스크 임시 파일 없음). 최소 환경 변수, cwd="/".
  - start_new_session=True → 도우미가 새 프로세스 그룹의 리더가 된다. 처리 상한 초과·취소 때는
    그 그룹 전체를 SIGKILL 하고 wait 로 회수한다(이름·패턴 종료 없음, 좀비·파이프 누수 없음).
  - 실행 전 실행 파일의 sha256 을 설정값과 대조한다. 기동 뒤에도 stat(장치·inode·크기·mtime·ctime)이
    바뀌면 다시 해시한다. 불일치·없음·실행 실패 → 503 ocr_unavailable.
  - 도우미 표준 오류는 파이프를 열지 않고 버린다(DEVNULL — 읽는 양 0, 교착 없음). 로그에는 종료 코드만 남긴다.
  - 표준 입력 쓰기와 표준 출력 읽기를 동시에 하고, 표준 출력은 **읽는 중에** 상한(MAX_HELPER_OUTPUT_BYTES)을
    넘으면 곧바로 그룹을 SIGKILL 하고 500 ocr_engine_error 로 끝낸다(다 읽은 뒤 검사하지 않는다 — Reviewer L5).
  - 출력 JSON 은 필드·범위·줄 수를 검증하고, 검증한 필드만 골라 다시 만든다(도우미가 덧붙인 필드는 버린다).

남은 위험(Reviewer 확인용): 해시 확인과 exec 사이에 실행 파일이 바뀌는 경쟁은 막지 못한다.
실행 파일은 0700 디렉터리(~/.local/share/home-m4-api/ocr-helper)에 있고 같은 계정만 바꿀 수 있다.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import logging
import math
import os
import re
import signal
import stat
from dataclasses import dataclass

from .config import Settings

logger = logging.getLogger(__name__)

# 클라이언트가 문자열 매칭할 안정적 식별자 — 계약 §5-3. upload_timeout·forbidden_origin 은 task-013 에서 추가.
ERROR_BAD_REQUEST = "ocr_bad_request"
ERROR_TOO_LARGE = "ocr_image_too_large"
ERROR_UNSUPPORTED = "ocr_unsupported_format"
ERROR_UNDECODABLE = "ocr_image_undecodable"
ERROR_DIMENSIONS = "ocr_image_dimensions_exceeded"
ERROR_BUSY = "ocr_busy"
ERROR_UNAVAILABLE = "ocr_unavailable"
ERROR_TIMEOUT = "ocr_timeout"
ERROR_ENGINE = "ocr_engine_error"
ERROR_UPLOAD_TIMEOUT = "ocr_upload_timeout"
ERROR_FORBIDDEN_ORIGIN = "ocr_forbidden_origin"

# 도우미 종료 코드 → (HTTP, 식별자, 메시지). 표에 없는 코드(음수 = 신호 포함)는 500 ocr_engine_error.
_EXIT_MAP: dict[int, tuple[int, str, str]] = {
    10: (422, ERROR_UNDECODABLE, "image could not be decoded"),
    11: (415, ERROR_UNSUPPORTED, "image format is not supported"),
    12: (422, ERROR_DIMENSIONS, "image pixel dimensions exceed the limit"),
    20: (500, ERROR_ENGINE, "text recognition failed"),
}
SELF_TEST_MISMATCH_EXIT = 21

ALLOWED_FORMATS = frozenset({"jpeg", "png", "heic", "webp", "tiff"})
_HEIF_BRANDS = frozenset({b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"hevm", b"hevs"})
_VERSION_RE = re.compile(r"^[0-9A-Za-z.+-]{1,32}$")
# 도우미 표준 출력 상한 — 읽는 중에 검사한다. 줄 수 상한(5,000) × 평범한 줄 길이를 넉넉히 덮는다.
MAX_HELPER_OUTPUT_BYTES = 8 * 1024 * 1024
_READ_CHUNK = 64 * 1024
VERSION_TIMEOUT_SECONDS = 5.0
# 도우미 자기 시한(--max-seconds)은 서버 처리 상한보다 이만큼 길다 — 서버가 먼저 끝내는 것이 정상 경로.
HELPER_SELF_DEADLINE_MARGIN_SECONDS = 5
_REAP_TIMEOUT_SECONDS = 5.0


class OcrError(Exception):
    """라우트가 HTTP 오류로 바꾸는 예외. message 는 고정 문자열만 담는다(인식 글자·경로 없음)."""

    def __init__(
        self,
        status: int,
        error: str,
        message: str,
        *,
        retry_after: int | None = None,
        exit_code: int | None = None,
    ) -> None:
        super().__init__(error)
        self.status = status
        self.error = error
        self.message = message
        self.retry_after = retry_after
        self.exit_code = exit_code


def sniff_format(data: bytes | bytearray) -> str | None:
    """매직 바이트로 형식 판별. 도우미(ocr-helper.swift sniffFormat)와 같은 규칙."""
    head = bytes(data[:4096])
    if head[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        major = head[8:12]
        if major in _HEIF_BRANDS:
            return "heic"
        if major in (b"mif1", b"msf1"):
            # mif1 은 AVIF 도 쓴다 — 호환 브랜드에 HEIF 계열이 있을 때만 받는다.
            box_size = int.from_bytes(head[0:4], "big")
            end = min(max(box_size, 16), len(head))
            for i in range(16, end - 3, 4):
                if head[i:i + 4] in _HEIF_BRANDS:
                    return "heic"
    return None


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _minimal_env() -> dict[str, str]:
    # 운영 .env 의 토큰·키가 도우미로 넘어가지 않게 필요한 것만 고른다.
    env = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "en_US.UTF-8"}
    for name in ("HOME", "TMPDIR"):
        value = os.environ.get(name)
        if value:
            env[name] = value
    return env


def _kill_group(pid: int) -> None:
    # start_new_session=True 라 pgid == pid. 그룹에 구성원이 남아 있는 동안 이 번호는 재사용되지 않는다.
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


async def _reap(proc: asyncio.subprocess.Process) -> None:
    try:
        await asyncio.wait_for(proc.wait(), _REAP_TIMEOUT_SECONDS)
    except Exception:  # noqa: BLE001 — 회수 실패는 로그만(원 오류를 가리지 않는다)
        logger.warning("ocr.helper_reap_failed pid=%s", proc.pid)


class _OutputTooLarge(Exception):
    pass


async def _feed_stdin(proc: asyncio.subprocess.Process, data: bytes | bytearray | None) -> None:
    # asyncio.subprocess.Process.communicate 의 표준 입력 처리와 같은 규칙 — 도우미가 먼저 끝나 파이프가
    # 닫혀도(도우미가 매직 바이트만 보고 거부한 경우 등) 오류로 보지 않는다. 판정은 종료 코드로 한다.
    if proc.stdin is None:
        return
    try:
        if data:
            proc.stdin.write(data)
            await proc.stdin.drain()
    except (BrokenPipeError, ConnectionResetError):
        pass
    finally:
        try:
            proc.stdin.close()
        except (BrokenPipeError, ConnectionResetError):  # pragma: no cover — 플랫폼별
            pass


async def _read_capped(stream: asyncio.StreamReader, limit: int) -> bytes:
    buf = bytearray()
    while True:
        chunk = await stream.read(_READ_CHUNK)
        if not chunk:
            return bytes(buf)
        if len(buf) + len(chunk) > limit:
            raise _OutputTooLarge
        buf.extend(chunk)


async def _interact(proc: asyncio.subprocess.Process, stdin_data: bytes | bytearray | None, limit: int) -> bytes:
    """표준 입력 쓰기와 표준 출력 읽기를 동시에 한다(파이프 교착 없음). 표준 오류는 DEVNULL 이라 읽지 않는다."""
    feeder = asyncio.ensure_future(_feed_stdin(proc, stdin_data))
    try:
        assert proc.stdout is not None
        out = await _read_capped(proc.stdout, limit)
        await feeder
        await proc.wait()
        return out
    finally:
        if not feeder.done():
            feeder.cancel()
            await asyncio.gather(feeder, return_exceptions=True)


async def run_process(
    argv: list[str],
    stdin_data: bytes | bytearray | None,
    timeout: float,
    *,
    max_output: int = MAX_HELPER_OUTPUT_BYTES,
) -> tuple[int, bytes]:
    """argv 실행 → (종료 코드, 표준 출력).

    처리 상한 초과 → OcrError(504) · 표준 출력 상한 초과 → OcrError(500 ocr_engine_error) · 실행 실패 → OcrError(503).
    상한 초과·취소 때는 도우미 프로세스 그룹 전체를 SIGKILL 하고 회수한다.
    """
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv,
            stdin=asyncio.subprocess.PIPE if stdin_data is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            start_new_session=True,
            close_fds=True,
            cwd="/",
            env=_minimal_env(),
        )
    except OSError:
        raise OcrError(503, ERROR_UNAVAILABLE, "ocr helper could not be started") from None

    try:
        out = await asyncio.wait_for(_interact(proc, stdin_data, max_output), timeout)
    except TimeoutError:
        _kill_group(proc.pid)
        await _reap(proc)
        raise OcrError(504, ERROR_TIMEOUT, "ocr processing exceeded the time limit") from None
    except _OutputTooLarge:
        _kill_group(proc.pid)
        await _reap(proc)
        raise OcrError(500, ERROR_ENGINE, "ocr helper returned an invalid result") from None
    except BaseException:
        # 요청 취소(클라이언트 끊김·서버 종료) 포함 — 도우미 그룹을 남기지 않는다.
        _kill_group(proc.pid)
        await _reap(proc)
        raise
    return proc.returncode if proc.returncode is not None else -1, out


def _is_number(v: object) -> bool:
    """유한한 int/float 만 참. bool·NaN·inf·float 로 바꿀 수 없을 만큼 큰 정수는 거짓(Reviewer L2)."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return False
    try:
        return math.isfinite(v)
    except OverflowError:  # 10**400 같은 정수 — float 범위 밖
        return False


def _unit(v: object) -> float:
    if not _is_number(v) or not 0.0 <= float(v) <= 1.0:  # type: ignore[arg-type]
        raise ValueError("out of range")
    return float(v)  # type: ignore[arg-type]


def _reject_constant(name: str) -> object:
    # json 모듈은 기본으로 NaN·Infinity·-Infinity 토큰을 받아 준다 — 계약상 JSON 이 아니므로 거부한다.
    raise ValueError("non-finite constant")


def _loads(raw: bytes) -> object:
    return json.loads(raw, parse_constant=_reject_constant)


def _int(v: object, lo: int, hi: int) -> int:
    if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
        raise ValueError("bad int")
    return v


def _str(v: object, max_len: int) -> str:
    if not isinstance(v, str) or len(v) > max_len:
        raise ValueError("bad str")
    return v


def validate_output(raw: bytes, *, helper_version: str, max_lines: int) -> dict:
    """도우미 표준 출력 → 검증된 결과. 위반이면 ValueError(내용 없는 메시지)."""
    if len(raw) > MAX_HELPER_OUTPUT_BYTES:
        raise ValueError("output too large")
    obj = _loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("not an object")
    if obj.get("helper_version") != helper_version:
        raise ValueError("helper version changed")

    eng = obj.get("engine")
    if not isinstance(eng, dict):
        raise ValueError("engine")
    if eng.get("name") != "apple-vision" or eng.get("request") != "VNRecognizeTextRequest":
        raise ValueError("engine name")
    if eng.get("recognition_level") != "accurate":
        raise ValueError("engine level")
    if eng.get("language_correction") is not False or eng.get("automatic_language_detection") is not False:
        raise ValueError("engine flags")
    languages = eng.get("languages")
    if languages != ["ko-KR", "en-US"]:
        raise ValueError("engine languages")
    engine = {
        "name": "apple-vision",
        "request": "VNRecognizeTextRequest",
        "revision": _int(eng.get("revision"), 0, 1000),
        "os_version": _str(eng.get("os_version"), 200),
        "recognition_level": "accurate",
        "languages": ["ko-KR", "en-US"],
        "language_correction": False,
        "automatic_language_detection": False,
        "helper_version": helper_version,
    }

    img = obj.get("image")
    if not isinstance(img, dict) or img.get("format") not in ALLOWED_FORMATS:
        raise ValueError("image")
    image = {
        "format": img["format"],
        "bytes": _int(img.get("bytes"), 0, 1 << 40),
        "pixel_width": _int(img.get("pixel_width"), 1, 1 << 31),
        "pixel_height": _int(img.get("pixel_height"), 1, 1 << 31),
        "exif_orientation": _int(img.get("exif_orientation"), 1, 8),
    }

    lines_raw = obj.get("lines")
    if not isinstance(lines_raw, list) or len(lines_raw) > max_lines:
        raise ValueError("lines")
    lines = []
    for i, ln in enumerate(lines_raw):
        if not isinstance(ln, dict):
            raise ValueError("line")
        box = ln.get("box")
        if not isinstance(box, dict):
            raise ValueError("box")
        lines.append({
            "index": i,
            "text": _str(ln.get("text"), 100_000),
            "confidence": _unit(ln.get("confidence")),
            "box": {k: _unit(box.get(k)) for k in ("x", "y", "w", "h")},
        })

    recognize_ms = obj.get("recognize_ms")
    if not _is_number(recognize_ms) or recognize_ms < 0:  # type: ignore[operator]
        raise ValueError("recognize_ms")
    try:
        recognize = float(recognize_ms)  # type: ignore[arg-type]
    except OverflowError:  # _is_number 통과 뒤라 오지 않는 경로 — 방어
        raise ValueError("recognize_ms") from None
    return {"engine": engine, "image": image, "lines": lines, "recognize_ms": recognize}


# 도우미 출력 검증에서 나올 수 있는 예외 — 모두 500 ocr_engine_error(내용 없는 고정 메시지)로 바꾼다.
# RecursionError: 아주 깊게 중첩된 JSON. OverflowError: float 범위 밖 수(방어).
_VALIDATION_ERRORS = (ValueError, TypeError, KeyError, OverflowError, RecursionError)


@dataclass(frozen=True)
class HelperStatus:
    present: bool
    sha256_ok: bool
    version: str | None

    @property
    def ready(self) -> bool:
        return self.present and self.sha256_ok and self.version is not None


class HelperRunner:
    """도우미 1개(경로·기대 sha256)의 검증 상태를 들고 실행한다."""

    def __init__(self, settings: Settings) -> None:
        self.path = settings.ocr_helper_path.strip()
        self.expected_sha256 = settings.ocr_helper_sha256.strip().lower()
        self.max_body = settings.ocr_max_body_bytes
        self.max_long_side = settings.ocr_max_long_side
        self.max_pixels = settings.ocr_max_pixels
        self.max_lines = settings.ocr_max_lines
        self._sig: tuple | None = None
        self._sha_ok = False
        self._version: str | None = None
        self._lock = asyncio.Lock()

    def _stat_sig(self) -> tuple | None:
        if not self.path or not os.path.isabs(self.path):
            return None
        try:
            st = os.stat(self.path)
        except OSError:
            return None
        if not stat.S_ISREG(st.st_mode) or not os.access(self.path, os.X_OK):
            return None
        return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)

    async def status(self) -> HelperStatus:
        sig = self._stat_sig()
        if sig is None:
            self._sig, self._sha_ok, self._version = None, False, None
            return HelperStatus(False, False, None)
        if sig != self._sig:
            async with self._lock:
                if sig != self._sig:
                    await self._refresh(sig)
        return HelperStatus(True, self._sha_ok, self._version)

    async def _refresh(self, sig: tuple) -> None:
        try:
            digest = await asyncio.to_thread(_sha256_file, self.path)
        except OSError:
            self._sig, self._sha_ok, self._version = None, False, None
            return
        ok = bool(self.expected_sha256) and hmac.compare_digest(digest, self.expected_sha256)
        version = await self._read_version() if ok else None
        self._sha_ok, self._version = ok, version
        # 버전을 못 읽었으면 다음 호출에서 다시 시도하도록 서명을 기억하지 않는다.
        self._sig = sig if (not ok or version is not None) else None
        logger.info(
            "ocr.helper_checked present=1 sha256_ok=%d version=%s",
            int(ok), version or "-",
        )

    async def _read_version(self) -> str | None:
        try:
            rc, out = await run_process([self.path, "--version"], None, VERSION_TIMEOUT_SECONDS)
        except OcrError:
            return None
        if rc != 0:
            return None
        text = out.decode("utf-8", "replace").strip()
        return text if _VERSION_RE.match(text) else None

    def _argv(self, timeout: float, *extra: str) -> list[str]:
        self_deadline = int(math.ceil(timeout)) + HELPER_SELF_DEADLINE_MARGIN_SECONDS
        return [
            self.path,
            "--max-bytes", str(self.max_body),
            "--max-long-side", str(self.max_long_side),
            "--max-pixels", str(self.max_pixels),
            "--max-seconds", str(self_deadline),
            *extra,
        ]

    async def _ready_version(self) -> str:
        st = await self.status()
        if not st.ready:
            raise OcrError(503, ERROR_UNAVAILABLE, "ocr helper is not available")
        return st.version  # type: ignore[return-value]

    async def run(self, data: bytes | bytearray, *, timeout: float) -> tuple[dict, int]:
        """이미지 1장 인식 → (검증된 결과, 종료 코드 0). 실패는 OcrError(exit_code 포함)."""
        version = await self._ready_version()
        rc, out = await run_process(self._argv(timeout), data, timeout)
        if rc != 0:
            status, error, message = _EXIT_MAP.get(rc, (500, ERROR_ENGINE, "text recognition failed"))
            raise OcrError(status, error, message, exit_code=rc)
        try:
            return validate_output(out, helper_version=version, max_lines=self.max_lines), rc
        except _VALIDATION_ERRORS:
            raise OcrError(500, ERROR_ENGINE, "ocr helper returned an invalid result", exit_code=rc) from None

    async def self_test(self, *, timeout: float) -> dict:
        """합성 이미지 자체 시험 → {ok, expected, matched, line_count, recognize_ms, helper_version, exit_code}."""
        version = await self._ready_version()
        rc, out = await run_process(self._argv(timeout, "--self-test"), None, timeout)
        if rc not in (0, SELF_TEST_MISMATCH_EXIT):
            status, error, message = _EXIT_MAP.get(rc, (500, ERROR_ENGINE, "text recognition failed"))
            raise OcrError(status, error, message, exit_code=rc)
        try:
            obj = _loads(out)
            result = {
                "ok": rc == 0 and obj.get("self_test") == "pass",
                "expected": _int(obj.get("expected"), 0, 1000),
                "matched": _int(obj.get("matched"), 0, 1000),
                "line_count": _int(obj.get("line_count"), 0, 100_000),
                "recognize_ms": float(obj["recognize_ms"]) if _is_number(obj.get("recognize_ms")) else None,
            }
        except (*_VALIDATION_ERRORS, AttributeError):
            raise OcrError(500, ERROR_ENGINE, "ocr helper returned an invalid result", exit_code=rc) from None
        return {**result, "helper_version": version, "exit_code": rc}


def _normalize_host(host: str) -> object:
    candidate = host.strip().split("%", 1)[0]
    try:
        ip = ipaddress.ip_address(candidate)
    except ValueError:
        return host.strip().lower()
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


class OcrRuntime:
    """OCR 진입점 앱 1개의 실행 상태 — 처리 슬롯·도우미·허용 출발 주소."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.helper = HelperRunner(settings)
        self.slots = asyncio.Semaphore(max(1, settings.ocr_max_concurrency))
        self.active = 0
        self._allowed = {_normalize_host(h) for h in settings.ocr_allowed_client_ips_list}

    def origin_allowed(self, host: str | None) -> bool:
        return bool(host) and _normalize_host(host) in self._allowed  # type: ignore[arg-type]
