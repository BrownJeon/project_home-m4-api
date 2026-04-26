"""home-m4-api — FastAPI entrypoint.

uvicorn 기동:
  uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .routes import admin, analyze, chat, embed, health


def create_app() -> FastAPI:
    app = FastAPI(
        title="home-m4-api",
        version="0.1.0",
        description="Mac M4 AI Hub — Ollama wrapper + per-project API key auth.",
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
    app.include_router(admin.router, tags=["admin"])

    @app.get("/")
    async def root():
        s = get_settings()
        return {
            "service": "home-m4-api",
            "version": "0.1.0",
            "ollama_base": s.ollama_base,
            "endpoints": [
                "GET  /health",
                "GET  /health/deep",
                "GET  /v1/models",
                "POST /v1/chat",
                "POST /v1/generate",
                "POST /v1/embed",
                "POST /v1/analyze/trading-signal",
                "POST /v1/analyze/news-sentiment",
                "POST /admin/keys (X-Admin-Token)",
                "GET  /admin/keys",
                "DELETE /admin/keys/{key}",
                "GET  /admin/usage/{key}",
            ],
        }

    return app


app = create_app()
