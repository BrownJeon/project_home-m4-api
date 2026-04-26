from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import ollama_client
from ..auth import require_api_key
from ..config import get_settings
from ..prompts.analyst_chat import SYSTEM_PROMPT

router = APIRouter()


def inject_system_prompt(messages: list[dict]) -> list[dict]:
    """messages 앞에 analyst_chat SYSTEM_PROMPT 를 prepend 한다.

    규칙:
    - messages 가 비었거나 첫 메시지 role != "system" → prepend
    - 첫 메시지 role == "system" 이면 클라이언트가 직접 지정한 것이므로 그대로 통과
      (후방 호환 — StockInvest 가 자체 system 메시지를 보낼 경우 덮어쓰기 금지)
    """
    if not messages or messages[0].get("role") != "system":
        return [{"role": "system", "content": SYSTEM_PROMPT}] + messages
    return messages


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage] = Field(min_length=1)
    options: dict[str, Any] | None = None


@router.post("/v1/chat")
async def chat(req: ChatRequest, _key=Depends(require_api_key)):
    messages = [m.model_dump() for m in req.messages]
    if get_settings().chat_system_prompt_injection:
        messages = inject_system_prompt(messages)
    res = await ollama_client.chat(
        messages=messages,
        model=req.model,
        options=req.options,
    )
    return {
        "model": res.get("model"),
        "message": res.get("message", {}),
        "eval_count": res.get("eval_count"),
        "total_duration_ms": (res.get("total_duration") or 0) // 1_000_000,
    }


class GenerateRequest(BaseModel):
    model: str | None = None
    prompt: str
    options: dict[str, Any] | None = None


@router.post("/v1/generate")
async def generate(req: GenerateRequest, _key=Depends(require_api_key)):
    res = await ollama_client.generate(req.prompt, model=req.model, options=req.options)
    return {
        "model": res.get("model"),
        "response": res.get("response", ""),
        "eval_count": res.get("eval_count"),
        "total_duration_ms": (res.get("total_duration") or 0) // 1_000_000,
    }
