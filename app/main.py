"""home-m4-api — FastAPI entrypoint.

uvicorn 기동:
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import ollama_client
from .config import get_settings
from .routes import admin, analyze, chat, dataset, embed, finetune, health, image, kb, market_context, video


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
            ],
        }

    return app


app = create_app()
