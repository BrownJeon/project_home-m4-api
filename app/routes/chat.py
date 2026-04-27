import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import kb, ollama_client
from ..auth import require_api_key
from ..config import get_settings
from ..prompts.analyst_chat import SYSTEM_PROMPT

router = APIRouter()
logger = logging.getLogger(__name__)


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


def _last_user_content(messages: list[dict]) -> str:
    """messages 에서 마지막 user role 메시지의 content 반환.
    user 메시지가 없으면 빈 문자열.
    """
    for m in reversed(messages):
        if m.get("role") == "user":
            return m.get("content", "")
    return ""


def inject_kb_context(messages: list[dict], kb_text: str) -> list[dict]:
    """KB 검색 결과를 system 메시지 뒤에 "## 참고 컨텍스트" 섹션으로 append 한다.

    - system 메시지가 있으면 해당 content 에 append
    - system 메시지가 없으면 context 전용 system 메시지를 첫 번째 위치에 삽입
    - kb_text 가 비어 있으면 no-op
    """
    if not kb_text:
        return messages

    context_block = f"\n\n## 참고 컨텍스트\n{kb_text}"
    result = list(messages)

    if result and result[0].get("role") == "system":
        result[0] = dict(result[0])
        result[0]["content"] = result[0]["content"] + context_block
    else:
        result.insert(0, {"role": "system", "content": context_block.lstrip()})

    return result


async def _gather_kb_context_for_chat(
    collections: list[str],
    query: str,
    top_k: int,
    max_chars: int,
) -> tuple[str, list[dict]]:
    """chat 라우트 전용 KB 검색 헬퍼. analyze._gather_kb_context 와 동일 패턴.

    토큰 한도 체크: 각 hit 을 누적하다가 max_chars 초과 직전에 중단 (score 상위 우선).
    검색 실패는 무시·로깅 — 분석(chat) 자체를 막지 않음.
    """
    if not collections:
        return "", []

    parts: list[str] = []
    used: list[dict] = []
    total_chars = 0

    for coll in collections:
        try:
            hits = await kb.search(coll, query, top_k=top_k)
        except LookupError:
            used.append({"collection": coll, "hit_count": 0, "error": "not_found"})
            continue
        except Exception as exc:
            logger.warning("KB search failed for collection %s: %s", coll, exc)
            used.append({"collection": coll, "hit_count": 0, "error": "search_error"})
            continue

        if not hits:
            used.append({"collection": coll, "hit_count": 0})
            continue

        coll_header = f"[{coll}]"
        accepted = 0
        for h in hits:
            line = f"- {h['text']}"
            candidate_chars = len(coll_header) + 1 + len(line) + 1 if accepted == 0 else len(line) + 1
            if total_chars + candidate_chars > max_chars and total_chars > 0:
                # 한도 초과 — 이미 다른 hit 이 들어갔으면 중단
                break
            if accepted == 0:
                parts.append(coll_header)
                total_chars += len(coll_header) + 1
            parts.append(line)
            total_chars += len(line) + 1
            accepted += 1

        used.append({"collection": coll, "hit_count": accepted})

    return "\n".join(parts), used


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage] = Field(min_length=1)
    options: dict[str, Any] | None = None
    # Phase 3: RAG 주입 옵션 — 후방 호환, 기존 클라이언트가 안 보내도 무영향
    kb_collections: list[str] | None = Field(default=None, max_length=5)
    kb_top_k: int = Field(default=3, ge=1, le=20)


@router.post("/v1/chat")
async def chat(req: ChatRequest, _key=Depends(require_api_key)):
    messages = [m.model_dump() for m in req.messages]
    s = get_settings()

    # Phase 1: 시스템 프롬프트 자동 주입
    if s.chat_system_prompt_injection:
        messages = inject_system_prompt(messages)

    # Phase 3: KB RAG 주입
    # 우선순위: (1) 클라이언트 명시 kb_collections, (2) auto_augment + default 컬렉션
    kb_used: list[dict] = []
    collections: list[str] | None = None

    if req.kb_collections:
        collections = req.kb_collections
    elif s.chat_kb_auto_augment and s.chat_kb_default_collections_list:
        collections = s.chat_kb_default_collections_list

    if collections:
        query = _last_user_content(messages)
        if query:
            kb_text, kb_used = await _gather_kb_context_for_chat(
                collections=collections,
                query=query,
                top_k=req.kb_top_k,
                max_chars=s.chat_kb_max_context_chars,
            )
            messages = inject_kb_context(messages, kb_text)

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
        "kb_used": kb_used,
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
