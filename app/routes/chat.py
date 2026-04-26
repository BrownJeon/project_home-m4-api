from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import ollama_client
from ..auth import require_api_key

router = APIRouter()


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage] = Field(min_length=1)
    options: dict[str, Any] | None = None


@router.post("/v1/chat")
async def chat(req: ChatRequest, _key=Depends(require_api_key)):
    res = await ollama_client.chat(
        messages=[m.model_dump() for m in req.messages],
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
