"""home-m4-api OCR 전용 진입점 (task-013) — 별도 TLS 포트에서 app/ocr_server.py 가 띄운다.

:8000 게이트웨이(app/main.py)와 같은 저장소·같은 인증(X-API-Key)·계량(MeteringMiddleware)·오류 처리를 쓰지만
라우터는 OCR 하나뿐이다. 그래서 평문 :8000 과 외부 nginx(api.미라클펭귄.com → :8000)에는 OCR 라우트가
구조적으로 없다(계약 §2·§3-2).

- docs·openapi·redoc 끔, CORS 없음(브라우저가 부를 경로가 아니다).
- 모든 응답에 Cache-Control: no-store — FastAPI 바깥 ASGI 래퍼라서 401·403·404·422·미처리 예외 500 까지 붙는다.
  (uvicorn 이 앱 밖에서 직접 내는 응답 — limit_concurrency 초과 503·잘못된 HTTP 400 — 은 래퍼를 거치지 않는다.
   본문에 요청 내용이 없는 고정 응답이다.)
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import Settings, get_settings
from .errors import install_error_handlers
from .metering import MeteringMiddleware
from .ocr import OcrRuntime
from .routes import ocr as ocr_routes

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    st = await app.state.ocr.helper.status()
    # 기동은 막지 않는다 — 도우미가 없거나 sha 가 다르면 /v1/ocr/image 가 503 을 내고 /health/deep 이 보여 준다.
    logger.info(
        "ocr.startup helper_present=%d helper_sha256_ok=%d helper_version=%s",
        int(st.present), int(st.sha256_ok), st.version or "-",
    )
    yield


class NoStoreMiddleware:
    """모든 HTTP 응답의 Cache-Control 을 no-store 로 고정하는 순수 ASGI 래퍼."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"cache-control"]
                headers.append((b"cache-control", b"no-store"))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_wrapper)


def create_app(settings: Settings | None = None) -> FastAPI:
    app = FastAPI(
        title="home-m4-api-ocr",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.ocr = OcrRuntime(settings or get_settings())
    app.add_middleware(MeteringMiddleware)
    install_error_handlers(app)
    app.include_router(ocr_routes.router)
    return app


def create_asgi_app(settings: Settings | None = None) -> NoStoreMiddleware:
    return NoStoreMiddleware(create_app(settings))


app = create_asgi_app()
