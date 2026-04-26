"""Ollama HTTP API 비동기 wrapper.

Ollama 공식 endpoints:
  POST /api/generate    : 단발 generate
  POST /api/chat        : multi-turn chat (messages[])
  POST /api/embeddings  : 임베딩
  GET  /api/tags        : 설치된 모델 목록
"""
from __future__ import annotations

from typing import Any

import httpx

from .config import get_settings


_TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=10.0, pool=10.0)


async def list_models() -> list[dict[str, Any]]:
    s = get_settings()
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        r = await client.get(f"{s.ollama_base}/api/tags")
        r.raise_for_status()
        return r.json().get("models", [])


async def chat(
    messages: list[dict[str, str]],
    model: str | None = None,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    s = get_settings()
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        r = await client.post(
            f"{s.ollama_base}/api/chat",
            json={
                "model": model or s.ollama_default_chat_model,
                "messages": messages,
                "stream": False,
                "options": options or {},
            },
        )
        r.raise_for_status()
        return r.json()


async def generate(
    prompt: str,
    model: str | None = None,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    s = get_settings()
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        r = await client.post(
            f"{s.ollama_base}/api/generate",
            json={
                "model": model or s.ollama_default_chat_model,
                "prompt": prompt,
                "stream": False,
                "options": options or {},
            },
        )
        r.raise_for_status()
        return r.json()


async def embeddings(text: str, model: str | None = None) -> list[float]:
    s = get_settings()
    async with httpx.AsyncClient(timeout=_TIMEOUT) as client:
        r = await client.post(
            f"{s.ollama_base}/api/embeddings",
            json={"model": model or s.ollama_default_embed_model, "prompt": text},
        )
        r.raise_for_status()
        return r.json().get("embedding", [])
