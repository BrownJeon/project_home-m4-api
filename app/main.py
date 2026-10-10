"""home-m4-api — FastAPI entrypoint.

uvicorn 기동 (M4 운영 실측값 — 2026-08-28 확인):
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1

**--workers 1 은 단순한 기본값이 아니라 이 코드베이스가 의존하는 전제다.**
단일 asyncio 이벤트 루프이므로 (a) 긴 LLM 대기는 await 로 양보돼 다른 요청을 막지 않고
(b) 반대로 async 라우트 안의 **동기 블로킹 호출 하나가 게이트웨이 전체를 멈춘다**.
task-002 R3 에서 finetune 라우트의 동기 httpx·notify 호출을 async/threadpool 로 밀어낸
이유가 이것이다. workers 를 늘리면 이 전제와 app/ollama_client.py 의 단일 AsyncClient
커넥션 풀 가정(프로세스당 max_connections=100)이 함께 달라진다 — 변경 시 재검토 필요.
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import ollama_client
from .config import get_settings
from .errors import install_error_handlers
from .metering import MeteringMiddleware
from .routes import admin, analyze, chat, dataset, embed, finetune, health, image, kb, market_context, observe, video


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ollama_client.init_client()
    yield
    await ollama_client.close_client()


def create_app() -> FastAPI:
    app = FastAPI(
        title="home-m4-api",
        version="0.1.0",
        description="Mac M4 AI Hub — Ollama wrapper + per-project API key auth + KB(RAG).",
        lifespan=lifespan,
    )

    # 내부망 + Authelia 통과 외부 호출만 받음 — 모든 origin 허용
    # (실제 보안은 X-API-Key 헤더 인증이 담당)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # task-006: 마지막에 추가 = 가장 바깥(ServerErrorMiddleware 바로 안쪽). CORS preflight·500 까지 계량한다.
    app.add_middleware(MeteringMiddleware)

    # task-002 R2: httpx 업스트림 예외 → 504/503/502 판별 가능한 바디.
    # 라우트별 try/except 대신 전역 등록 — 누락 자체를 구조적으로 막는다.
    install_error_handlers(app)

    app.include_router(health.router, tags=["health"])
    app.include_router(chat.router, tags=["chat"])
    app.include_router(embed.router, tags=["embed"])
    app.include_router(analyze.router, tags=["analyze"])
    app.include_router(kb.router, tags=["kb"])
    app.include_router(market_context.router, tags=["market"])
    # Phase R: finetune 라우터를 dataset 보다 먼저 등록.
    # `/v1/dataset/{filename}` 가 `/v1/dataset/train` 을 먼저 매치하지 않도록.
    app.include_router(finetune.router, tags=["finetune"])
    app.include_router(dataset.router, tags=["dataset"])
    app.include_router(admin.router, tags=["admin"])
    app.include_router(observe.router, tags=["observe"])
    app.include_router(image.router, tags=["image"])
    app.include_router(video.router, tags=["video"])

    @app.get("/")
    async def root():
        s = get_settings()
        return {
            "service": "home-m4-api",
            "version": "0.2.0",
            "ollama_base": s.ollama_base,
            "qdrant_url": s.qdrant_url,
            "endpoints": [
                "GET    /health",
                "GET    /health/deep",
                "GET    /v1/models",
                "POST   /v1/chat",
                "POST   /v1/generate",
                "POST   /v1/embed",
                "POST   /v1/analyze/trading-signal",
                "POST   /v1/analyze/news-sentiment",
                "POST   /v1/kb/collections (X-Admin-Token)",
                "GET    /v1/kb/collections",
                "DELETE /v1/kb/collections/{name} (X-Admin-Token)",
                "POST   /v1/kb/{collection}/upsert",
                "POST   /v1/kb/{collection}/search",
                "DELETE /v1/kb/{collection}/items/{point_id}",
                "GET    /v1/kb/{collection}/stats",
                "POST   /v1/market-context",
                "POST   /v1/news/fetch (X-Admin-Token)",
                "POST   /v1/dataset/upload (X-Admin-Token)",
                "GET    /v1/dataset (X-Admin-Token)",
                "GET    /v1/dataset/{filename} (X-Admin-Token)",
                "DELETE /v1/dataset/{filename} (X-Admin-Token)",
                "POST   /v1/dataset/train (X-Admin-Token)",
                "GET    /v1/dataset/train (X-Admin-Token)",
                "GET    /v1/dataset/train/{job_id} (X-Admin-Token)",
                "DELETE /v1/dataset/train/{job_id} (X-Admin-Token)",
                "GET    /v1/dataset/adapters (X-Admin-Token)",
                "GET    /v1/dataset/adapters/archive (X-Admin-Token)",
                "POST   /v1/dataset/adapters/restore (X-Admin-Token)",
                "POST   /v1/dataset/adapters/cleanup (X-Admin-Token)",
                "POST   /v1/dataset/adapters/archive/cleanup (X-Admin-Token)",
                "DELETE /v1/dataset/adapters/{name} (X-Admin-Token)",
                "GET    /v1/dataset/adapters/{name}/download (X-Admin-Token)",
                "POST   /v1/image/generate",
                "POST   /v1/video/generate",
                "POST   /admin/keys (X-Admin-Token)",
                "GET    /admin/keys",
                "DELETE /admin/keys/{key}",
                "GET    /admin/usage/{key}",
                "GET    /observe/keys (X-Observer-Token)",
                "GET    /observe/usage?days=1..90 (X-Observer-Token)",
                "GET    /observe/summary (X-Observer-Token)",
            ],
        }

    return app


app = create_app()
