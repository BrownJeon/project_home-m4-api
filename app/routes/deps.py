"""라우트 공통 의존성.

task-002 R1 — 클라이언트가 요청별 LLM read 타임아웃 예산을 헤더로 전달한다.
Pydantic 요청 모델을 건드리지 않으므로 LLM 경유 라우트 전부에 균일 적용되고,
헤더를 안 보내는 기존 클라이언트는 서버 기본값을 그대로 받는다(후방 호환).
"""
from __future__ import annotations

from fastapi import Header, HTTPException

from ..ollama_client import LLM_READ_TIMEOUT_HEADER, parse_read_timeout


async def llm_read_timeout(
    x_llm_read_timeout: str | None = Header(
        default=None,
        alias=LLM_READ_TIMEOUT_HEADER,
        description=(
            "이 요청의 LLM read 타임아웃 예산(초). 미전송 시 서버 기본값. "
            "서버 상한(LLM_READ_TIMEOUT_MAX)을 넘으면 상한으로 clamp 된다."
        ),
    ),
) -> float | None:
    """헤더 → clamp 된 read 타임아웃(초). 미전송이면 None(서버 기본값 사용).

    파싱 불가한 값은 400 으로 거부한다 — 조용히 기본값으로 폴백하면 클라이언트는
    자기 예산이 적용된 줄 알고 원인 모를 타임아웃을 다시 겪는다. 헤더를 아예 안 보내는
    기존 클라이언트는 이 경로에 들어오지 않으므로 후방 호환은 깨지지 않는다.
    """
    if x_llm_read_timeout is None:
        return None
    try:
        return parse_read_timeout(x_llm_read_timeout)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "error": "invalid_read_timeout",
                "message": str(exc),
                "header": LLM_READ_TIMEOUT_HEADER,
            },
        ) from exc
