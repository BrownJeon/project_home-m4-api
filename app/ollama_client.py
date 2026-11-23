"""Ollama HTTP API 비동기 wrapper.

Ollama 공식 endpoints:
  POST /api/generate    : 단발 generate
  POST /api/chat        : multi-turn chat (messages[])
  POST /api/embeddings  : 임베딩
  GET  /api/tags        : 설치된 모델 목록
  DELETE /api/delete    : 모델 태그 삭제 (유지보수)

연결 풀링: 요청마다 새 클라이언트를 열지 않고 프로세스 수명 동안 단일
AsyncClient를 재사용한다. 이를 통해 TIME_WAIT 소켓 누적을 방지한다.
main.py lifespan에서 init_client() / close_client() 를 호출해야 한다.

타임아웃 (task-002 R1):
  connect/write/pool 은 전 연산 공통 10초. read 만 연산별로 다르다 —
  단일 300초 공유값은 (a) 20k자 chat 을 끊고 (b) 짧아야 할 /api/tags 를
  Ollama 먹통 시 300초 매달리게 해 /health/deep·워치독을 무력화했다.
  값은 전부 config.py 의 env 로 조정 가능하고, chat/generate 는 요청별로
  X-LLM-Read-Timeout 헤더로 상한(LLM_READ_TIMEOUT_MAX) 안에서 override 된다.
"""
from __future__ import annotations

import logging
import math
import socket
from typing import Any

import httpx

from .config import get_settings

logger = logging.getLogger(__name__)

# 클라이언트가 요청별 read 타임아웃 예산을 전달하는 헤더 (초 단위).
# 헤더를 쓰는 이유: LLM 경유 라우트 전부에 Pydantic 모델 변경 없이 균일 적용되고,
# 미전송 구클라이언트는 서버 기본값을 그대로 받아 후방 호환이 깨지지 않는다.
LLM_READ_TIMEOUT_HEADER = "X-LLM-Read-Timeout"

# read 를 제외한 나머지 단계는 연산 성격과 무관하다 — LAN 내 Ollama 로의 TCP 연결·
# 요청 바디 전송·풀 획득은 어느 연산이든 수 ms 다. 길게 둘 이유가 없어 현행 유지.
_CONNECT_TIMEOUT = 10.0
_WRITE_TIMEOUT = 10.0
_POOL_TIMEOUT = 10.0

# 클라이언트가 요청할 수 있는 read 타임아웃 하한. 0·음수는 의미 있는 예산이 아니다.
_MIN_READ_TIMEOUT = 1.0

# SO_REUSEADDR: macOS에서 TIME_WAIT 소켓 포트 재사용 허용
_SOCKET_OPTIONS = [(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)]
_client: httpx.AsyncClient | None = None


def _timeout(read: float) -> httpx.Timeout:
    return httpx.Timeout(
        connect=_CONNECT_TIMEOUT, read=read, write=_WRITE_TIMEOUT, pool=_POOL_TIMEOUT
    )


def clamp_read_timeout(seconds: float) -> float:
    """클라이언트가 요청한 read 타임아웃을 [1, LLM_READ_TIMEOUT_MAX] 로 강제.

    상한이 없으면 클라이언트 하나가 무한 예산을 잡아 공유서버 슬롯을 점유한다.
    clamp 가 실제로 걸리면 로깅 — 조용히 다른 값이 적용되는 상황을 관측 가능하게.
    """
    upper = max(float(get_settings().llm_read_timeout_max), _MIN_READ_TIMEOUT)
    clamped = min(max(float(seconds), _MIN_READ_TIMEOUT), upper)
    if clamped != seconds:
        logger.warning(
            "llm_read_timeout.clamped requested=%s effective=%s min=%s max=%s",
            seconds, clamped, _MIN_READ_TIMEOUT, upper,
        )
    return clamped


def parse_read_timeout(raw: str) -> float:
    """X-LLM-Read-Timeout 헤더 문자열 → clamp 된 read 타임아웃(초).

    파싱 불가(숫자 아님/빈 값/NaN/inf)면 ValueError — 호출부가 4xx 로 거부한다.
    조용히 기본값으로 폴백하면 클라이언트는 자기가 잡은 예산이 적용된 줄 알고
    이번 사고와 똑같은 "원인 모를 타임아웃"을 다시 겪는다.
    """
    try:
        value = float(raw.strip())
    except (AttributeError, TypeError, ValueError):
        raise ValueError(f"{LLM_READ_TIMEOUT_HEADER} must be a number of seconds") from None
    if not math.isfinite(value):
        raise ValueError(f"{LLM_READ_TIMEOUT_HEADER} must be a finite number of seconds")
    return clamp_read_timeout(value)


def _llm_read_timeout(read_timeout: float | None) -> float:
    """chat/generate 의 실효 read 타임아웃. None 이면 서버 기본값.

    이미 clamp 된 값이 와도 다시 clamp 한다 (멱등) — 라우트가 clamp 를 빠뜨려도
    상한이 뚫리지 않도록 하는 마지막 방어선.
    """
    if read_timeout is None:
        return float(get_settings().ollama_read_timeout_chat)
    return clamp_read_timeout(read_timeout)


def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        s = get_settings()
        transport = httpx.AsyncHTTPTransport(socket_options=_SOCKET_OPTIONS)
        _client = httpx.AsyncClient(
            base_url=s.ollama_base,
            # 모든 호출이 요청별 timeout 을 명시하므로 이 값은 방어용 기본값이다.
            timeout=_timeout(float(s.ollama_read_timeout_chat)),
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
    s = get_settings()
    r = await _get_client().get(
        "/api/tags", timeout=_timeout(float(s.ollama_read_timeout_tags))
    )
    r.raise_for_status()
    return r.json().get("models", [])


async def chat(
    messages: list[dict[str, str]],
    model: str | None = None,
    options: dict[str, Any] | None = None,
    read_timeout: float | None = None,
    *,
    think: bool | None = None,
) -> dict[str, Any]:
    s = get_settings()
    payload: dict[str, Any] = {
        "model": model or s.ollama_default_chat_model,
        "messages": messages,
        "stream": False,
        "options": options or {},
    }
    if think is not None:
        payload["think"] = think
    r = await _get_client().post(
        "/api/chat", json=payload, timeout=_timeout(_llm_read_timeout(read_timeout)),
    )
    r.raise_for_status()
    return r.json()


async def generate(
    prompt: str,
    model: str | None = None,
    options: dict[str, Any] | None = None,
    read_timeout: float | None = None,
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
        timeout=_timeout(_llm_read_timeout(read_timeout)),
    )
    r.raise_for_status()
    return r.json()


async def embeddings(text: str, model: str | None = None) -> list[float]:
    s = get_settings()
    r = await _get_client().post(
        "/api/embeddings",
        json={"model": model or s.ollama_default_embed_model, "prompt": text},
        timeout=_timeout(float(s.ollama_read_timeout_embed)),
    )
    r.raise_for_status()
    return r.json().get("embedding", [])


async def delete_model(model_name: str) -> tuple[int, str]:
    """DELETE /api/delete — (status_code, body_text) 반환. raise_for_status 안 함.

    404(이미 없음)를 성공으로 볼지는 호출부 정책이라 상태코드를 그대로 넘긴다.
    """
    s = get_settings()
    r = await _get_client().request(
        "DELETE",
        "/api/delete",
        json={"model": model_name},
        timeout=_timeout(float(s.ollama_read_timeout_admin)),
    )
    return r.status_code, r.text
