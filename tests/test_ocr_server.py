"""task-013 OCR 진입점 TLS 기동 설정 — app/ocr_server.py · scripts/ocr-tls-cert.sh.

인증서는 scripts/ocr-tls-cert.sh 를 tmp 경로(OCR_TLS_DIR)로 실행해 만든다(운영 경로·운영 인증서는 건드리지 않음).
OpenSSL 3 이 없으면 인증서가 필요한 시험은 건너뛴다.
"""
from __future__ import annotations

import os
import shutil
import socket
import ssl
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import pytest
import uvicorn
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app.config import get_settings
from app.ocr_server import OcrServerConfigError, build_config

REPO = Path(__file__).resolve().parent.parent


def _openssl3() -> str | None:
    for cand in (os.environ.get("OPENSSL"), "/opt/homebrew/bin/openssl", shutil.which("openssl")):
        if not cand or not os.path.exists(cand):
            continue
        try:
            out = subprocess.run([cand, "version"], capture_output=True, text=True, timeout=10).stdout
        except OSError:
            continue
        if out.startswith("OpenSSL 3."):
            return cand
    return None


OPENSSL = _openssl3()
needs_openssl = pytest.mark.skipif(OPENSSL is None, reason="OpenSSL 3 not available")


@pytest.fixture(scope="module")
def tls_files(tmp_path_factory):
    if OPENSSL is None:
        pytest.skip("OpenSSL 3 not available")
    d = tmp_path_factory.mktemp("ocr-tls") / "tls"
    env = {**os.environ, "OPENSSL": OPENSSL, "OCR_TLS_DIR": str(d), "OCR_TLS_DAYS": "2"}
    run = subprocess.run(["bash", str(REPO / "scripts/ocr-tls-cert.sh")], env=env,
                         capture_output=True, text=True, timeout=60)
    assert run.returncode == 0, run.stderr
    cert, key = d / "ocr-server.crt", d / "ocr-server.key"
    assert (d.stat().st_mode & 0o777) == 0o700
    assert (key.stat().st_mode & 0o777) == 0o600
    # 다시 실행하면 덮어쓰지 않는다(종료 3), --rotate 는 보관 후 교체.
    again = subprocess.run(["bash", str(REPO / "scripts/ocr-tls-cert.sh")], env=env,
                           capture_output=True, text=True, timeout=60)
    assert again.returncode == 3
    assert "PRIVATE KEY" not in again.stdout + again.stderr
    return cert, key


def _settings(**over):
    get_settings.cache_clear()
    return get_settings().model_copy(update=over)


def test_refuses_to_start_without_tls(tmp_path):
    with pytest.raises(OcrServerConfigError):
        build_config(_settings(ocr_tls_certfile="", ocr_tls_keyfile=""))
    with pytest.raises(OcrServerConfigError):
        build_config(_settings(ocr_tls_certfile=str(tmp_path / "a.crt"), ocr_tls_keyfile=str(tmp_path / "a.key")))


@needs_openssl
def test_server_config_is_explicit(tls_files, monkeypatch):
    cert, key = tls_files
    # 상속된 FORWARDED_ALLOW_IPS='*' 가 있어도 무시돼야 한다(C1-2).
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "*")
    cfg = build_config(_settings(ocr_tls_certfile=str(cert), ocr_tls_keyfile=str(key)))
    assert cfg.proxy_headers is False
    assert cfg.forwarded_allow_ips == []
    assert not isinstance(cfg.loaded_app, ProxyHeadersMiddleware)
    assert cfg.access_log is False
    assert cfg.server_header is False
    assert all(name != b"server" for name, _ in cfg.encoded_headers)
    assert cfg.limit_concurrency == 8
    assert cfg.timeout_keep_alive == 2
    assert cfg.port == 8300 and cfg.host == "0.0.0.0"
    assert isinstance(cfg.ssl, ssl.SSLContext)
    assert cfg.ssl.minimum_version == ssl.TLSVersion.TLSv1_2
    assert cfg.workers == 1


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@needs_openssl
def test_tls_handshake_pinned_cert_only(tls_files):
    cert, key = tls_files
    port = _free_port()
    cfg = build_config(_settings(ocr_tls_certfile=str(cert), ocr_tls_keyfile=str(key),
                                 ocr_host="127.0.0.1", ocr_port=port))
    server = uvicorn.Server(cfg)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    try:
        deadline = time.monotonic() + 10
        while not server.started and time.monotonic() < deadline:
            time.sleep(0.05)
        assert server.started

        url = f"https://127.0.0.1:{port}/health"
        # 고정 인증서로 검증 성공(TLS 1.2 고정 클라이언트·기본 클라이언트 모두)
        for max_v in (ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.MAXIMUM_SUPPORTED):
            ctx = ssl.create_default_context(cafile=str(cert))
            ctx.maximum_version = max_v
            with urllib.request.urlopen(url, context=ctx, timeout=5) as r:
                assert r.status == 200
                assert r.headers["cache-control"] == "no-store"
                assert r.headers.get("server") is None

        # 고정하지 않은(시스템 신뢰 저장소) 클라이언트는 실패
        with pytest.raises(Exception):
            urllib.request.urlopen(url, context=ssl.create_default_context(), timeout=5)

        # TLS 1.1 이하만 쓰는 클라이언트는 실패
        old = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        old.check_hostname = False
        old.verify_mode = ssl.CERT_NONE
        try:
            old.minimum_version = ssl.TLSVersion.TLSv1
            old.maximum_version = ssl.TLSVersion.TLSv1_1
            old.set_ciphers("DEFAULT:@SECLEVEL=0")
        except (ValueError, ssl.SSLError):
            pytest.skip("this OpenSSL build cannot even offer TLS <= 1.1")
        with pytest.raises((ssl.SSLError, ConnectionError, OSError)):
            with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
                with old.wrap_socket(raw) as tls:
                    tls.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\n\r\n")

        # 평문 HTTP 는 응답을 받지 못한다
        with pytest.raises(Exception):
            urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5)
    finally:
        server.should_exit = True
        t.join(timeout=10)


# ---------------------------------------------------------------- 인증서 교체(C2 Codex 지적 4)


def _cert_script(d: Path, *args: str, **env_over: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "OPENSSL": OPENSSL or "", "OCR_TLS_DIR": str(d), "OCR_TLS_DAYS": "2", **env_over}
    return subprocess.run(["bash", str(REPO / "scripts/ocr-tls-cert.sh"), *args], env=env,
                          capture_output=True, text=True, timeout=60)


def _fingerprint(cert: Path) -> str:
    return subprocess.run([OPENSSL, "x509", "-in", str(cert), "-noout", "-fingerprint", "-sha256"],
                          capture_output=True, text=True, check=True).stdout.strip()


@needs_openssl
def test_rotate_verifies_new_pair_then_keeps_backup(tmp_path):
    d = tmp_path / "tls"
    assert _cert_script(d).returncode == 0
    cert, key = d / "ocr-server.crt", d / "ocr-server.key"
    old_fp, old_key = _fingerprint(cert), key.read_bytes()
    r = _cert_script(d, "--rotate")
    assert r.returncode == 0, r.stderr
    assert _fingerprint(cert) != old_fp and key.read_bytes() != old_key
    assert (key.stat().st_mode & 0o777) == 0o600
    backups = sorted(p.name for p in d.iterdir() if ".2" in p.name)
    assert len(backups) == 2 and any(b.startswith("ocr-server.key.") for b in backups)
    bkey = next(p for p in d.iterdir() if p.name.startswith("ocr-server.key."))
    assert bkey.read_bytes() == old_key and (bkey.stat().st_mode & 0o777) == 0o600
    assert not [p for p in d.iterdir() if ".tmp." in p.name]
    assert "PRIVATE KEY" not in r.stdout + r.stderr


@needs_openssl
@pytest.mark.parametrize("env_over", [
    {"OCR_TLS_SAN": "IP:not-an-ip"},   # 생성 단계 실패
    {"OCR_TLS_DAYS": "0"},             # 검증 단계 실패(만료 여유 없음)
])
def test_rotate_failure_leaves_existing_files_untouched(tmp_path, env_over):
    d = tmp_path / "tls"
    assert _cert_script(d).returncode == 0
    cert, key = d / "ocr-server.crt", d / "ocr-server.key"
    before = {p.name: p.read_bytes() for p in d.iterdir()}
    r = _cert_script(d, "--rotate", **env_over)
    assert r.returncode != 0
    after = {p.name: p.read_bytes() for p in d.iterdir()}
    assert after == before, "existing cert/key changed or backup/tmp files left behind"
    assert "untouched" in r.stderr
    assert cert.exists() and key.exists()


# ---------------------------------------------------------------- 도우미 빌드: 자체 시험 뒤에만 current 교체(C2 Codex 지적 5)


FAKE_SWIFTC = r'''#!/bin/sh
# 가짜 swiftc: "-O -o <out> <src>" → <out> 에 셸 도우미를 쓴다. 자체 시험 종료 코드는 FAKE_SELF_TEST_RC.
out="$3"
cat > "$out" <<EOS
#!/bin/sh
case "\$1" in
  --version) echo 1.0.0-fake ;;
  --self-test) echo '{"self_test":"x"}'; exit ${FAKE_SELF_TEST_RC:-0} ;;
esac
EOS
'''


def _build(out_dir: Path, swiftc: Path, rc: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "OCR_HELPER_DIR": str(out_dir), "SWIFTC": str(swiftc), "FAKE_SELF_TEST_RC": rc}
    return subprocess.run(["bash", str(REPO / "scripts/build-ocr-helper.sh")], env=env,
                          capture_output=True, text=True, timeout=60)


@pytest.mark.parametrize("rc,expect_switch", [("21", False), ("0", True)])
def test_build_switches_current_only_after_self_test_passes(tmp_path, rc, expect_switch):
    swiftc = tmp_path / "fake-swiftc"
    swiftc.write_text(FAKE_SWIFTC)
    swiftc.chmod(0o700)
    out_dir = tmp_path / "helpers"
    out_dir.mkdir(mode=0o700)
    (out_dir / "ocr-helper-previous").write_text("#!/bin/sh\n")
    (out_dir / "current").symlink_to("ocr-helper-previous")
    r = _build(out_dir, swiftc, rc)
    target = os.readlink(out_dir / "current")
    if expect_switch:
        assert r.returncode == 0, r.stderr
        assert target.startswith("ocr-helper-") and target != "ocr-helper-previous"
        assert "OCR_HELPER_SHA256=" in r.stdout
    else:
        assert r.returncode != 0
        assert "current link unchanged" in r.stderr
        assert target == "ocr-helper-previous"
