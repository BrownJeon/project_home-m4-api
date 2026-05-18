"""Ollama HTTP API 비동기 wrapper.

Ollama 공식 endpoints:
  POST /api/generate    : 단발 generate
  POST /api/chat        : multi-turn chat (messages[])
  POST /api/embeddings  : 임베딩
  GET  /api/tags        : 설치된 모델 목록

연결 풀링: 요청마다 새 클라이언트를 열지 않고 프로세스 수명 동안 단일
AsyncClient를 재사용한다. 이를 통해 TIME_WAIT 소켓 누적을 방지한다.
main.py lifespan에서 init_client() / close_client() 를 호출해야 한다.
"""
from __future__ import annotations

import socket
from typing import Any

import httpx

from .config import get_settings


_TIMEOUT = httpx.Timeout(connect=10.0, read=300.0, write=10.0, pool=10.0)
# SO_REUSEADDR: macOS에서 TIME_WAIT 소켓 포트 재사용 허용
_SOCKET_OPTIONS = [(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)]
_client: httpx.AsyncClient | None = None


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        s = get_settings()
        transport = httpx.AsyncHTTPTransport(socket_options=_SOCKET_OPTIONS)
        _client = httpx.AsyncClient(
            base_url=s.ollama_base,
            timeout=_TIMEOUT,
            transport=transport,
        )
    return _client


async def init_client() -> None:
    _get_client()


async def close_client() -> None:
    global _client
    if _client is not None and not _client.is_closed:
        await _client.aclose()
    _client = None


async def list_models() -> list[dict[str, Any]]:
    r = await _get_client().get("/api/tags")
    r.raise_for_status()
    return r.json().get("models", [])


async def chat(
    messages: list[dict[str, str]],
    model: str | None = None,
    options: dict[str, Any] | None = None,
) -> dict[str, Any]:
    s = get_settings()
    r = await _get_client().post(
        "/api/chat",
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
    r = await _get_client().post(
        "/api/generate",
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
    r = await _get_client().post(
        "/api/embeddings",
        json={"model": model or s.ollama_default_embed_model, "prompt": text},
    )
    r.raise_for_status()
    return r.json().get("embedding", [])
