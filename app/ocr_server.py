"""OCR 전용 진입점 TLS 기동 (task-013) — `python -m app.ocr_server`.

uvicorn 명령줄 대신 코드로 Config 를 만들어 다음을 **명시**한다(기본값·상속 환경 변수에 기대지 않는다):
  - TLS 필수: 인증서·키가 없으면 기동하지 않는다(평문으로 내려가지 않는다). 최소 TLS 1.2.
  - proxy_headers=False · forwarded_allow_ips=[] — 직접 TLS 를 받는 서버다. 상속된 FORWARDED_ALLOW_IPS='*'
    가 있어도 위조 X-Forwarded-For 로 request.client 가 바뀌지 않는다(C1-2).
  - access_log=False — uvicorn 접근 로그는 쿼리 포함 경로를 남긴다. 요청 로그는 라우트의 1줄만(C1-3).
  - server_header=False, limit_concurrency·짧은 timeout_keep_alive(C1-1), workers 1.
운영 값(포트·인증서·도우미 경로/sha256·허용 출발 주소)은 scripts/ocr-service.sh 가 환경 변수로 넘긴다.
"""
from __future__ import annotations

import copy
import os
import ssl
import sys

import uvicorn
from uvicorn.config import LOGGING_CONFIG

from .config import Settings, get_settings

# 도우미 처리 상한(20초)보다 길게 — 재기동 때 처리 중인 요청을 끝까지 보내고 닫는다.
GRACEFUL_SHUTDOWN_SECONDS = 30


class OcrServerConfigError(RuntimeError):
    pass


def _log_config() -> dict:
    cfg = copy.deepcopy(LOGGING_CONFIG)
    # app.* 로거(요청당 1줄·도우미 상태)를 uvicorn 기본 핸들러(stderr)로 INFO 부터 낸다.
    cfg.setdefault("loggers", {})["app"] = {"handlers": ["default"], "level": "INFO", "propagate": False}
    return cfg


def build_config(settings: Settings | None = None, app=None) -> uvicorn.Config:
    s = settings or get_settings()
    cert, key = s.ocr_tls_certfile.strip(), s.ocr_tls_keyfile.strip()
    if not cert or not key:
        raise OcrServerConfigError("ocr_tls_not_configured")
    if not (os.path.isfile(cert) and os.path.isfile(key)):
        raise OcrServerConfigError("ocr_tls_files_missing")

    if app is None:
        from .ocr_main import create_asgi_app

        app = create_asgi_app(s)

    config = uvicorn.Config(
        app,
        host=s.ocr_host,
        port=s.ocr_port,
        workers=1,
        lifespan="on",
        ssl_certfile=cert,
        ssl_keyfile=key,
        proxy_headers=False,
        forwarded_allow_ips=[],
        access_log=False,
        server_header=False,
        limit_concurrency=s.ocr_limit_concurrency,
        timeout_keep_alive=s.ocr_timeout_keep_alive,
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_SECONDS,
        log_config=_log_config(),
    )
    config.load()
    if config.ssl is None:  # 방어 — 위에서 인증서를 넘겼으므로 오지 않는 경로
        raise OcrServerConfigError("ocr_tls_context_missing")
    config.ssl.minimum_version = ssl.TLSVersion.TLSv1_2
    return config


def main() -> int:
    try:
        config = build_config()
    except OcrServerConfigError as exc:
        # 경로·값은 내지 않는다 — 고정 코드만.
        print(f"ocr_server: refusing to start ({exc})", file=sys.stderr)
        return 78  # EX_CONFIG
    uvicorn.Server(config).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
