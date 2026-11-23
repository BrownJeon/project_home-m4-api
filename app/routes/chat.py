import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StrictBool

from .. import kb, ollama_client
from ..auth import require_api_key
from ..config import get_settings
from ..prompts.analyst_chat import SYSTEM_PROMPT
from ..store import collection_in_scope, key_id_of
from .deps import llm_read_timeout

router = APIRouter()
logger = logging.getLogger(__name__)

# 범위 밖 시도 로그에 남길 컬렉션 이름 최대 길이 — 요청 값이라 길이 제한이 없다.
_FORBIDDEN_LOG_NAME_MAX = 120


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
    *,
    allowed_scopes: list[str] | None,
    key_id: str = "-",
) -> tuple[str, list[dict]]:
    """chat 라우트 전용 KB 검색 헬퍼. analyze._gather_kb_context 와 동일 패턴.

    토큰 한도 체크: 각 hit 을 누적하다가 max_chars 초과 직전에 중단 (score 상위 우선).
    검색 실패는 무시·로깅 — 분석(chat) 자체를 막지 않음.

    범위 검사(task-015): 호출 키의 `allowed_collections` 밖 컬렉션은 검색하지 않고
    kb_used 에 error="forbidden" 으로 표시한다 — analyze 와 같은 규칙, chat 은 계속.
    `allowed_scopes` 는 필수다. None·빈 목록은 전부 거부(analyze 의 `or ["*"]` 처럼
    빠뜨렸을 때 전체 허용이 되지 않게). 키 정보는 get_api_key 가 항상 정규화된 목록을 준다.
    """
    if not collections:
        return "", []

    scopes = allowed_scopes or []
    parts: list[str] = []
    used: list[dict] = []
    total_chars = 0

    for coll in collections:
        if not collection_in_scope(coll, scopes):
            used.append({"collection": coll, "hit_count": 0, "error": "forbidden"})
            # 키 원문·질의·본문은 남기지 않는다. 이름은 요청 값이라 repr·길이 제한으로 줄 위조를 막는다.
            logger.warning(
                "chat.kb_forbidden key_id=%s collection=%r",
                key_id,
                coll[:_FORBIDDEN_LOG_NAME_MAX],
            )
            continue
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
            # task-014: 본문 미저장 컬렉션의 hit 은 text 가 없다 — 주입하지 않는다.
            if not h.get("text"):
                continue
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


def _sanitize_json_tail(content: str) -> tuple[str, bool]:
    """JSON 객체로 시작하는 응답에서 매칭 닫는 중괄호 이후 꼬리를 절단.

    7B~8B 로컬 LLM 이 JSON-only 응답에 "Note: ..." 같은 설명문을 덧붙이는 회귀 방어.
    문자열 리터럴·이스케이프를 인식해 brace depth 를 정확히 추적하고,
    실패 시 원문 보존 (changed=False) — 절대 데이터를 손상시키지 않는다.

    반환: (sanitized, changed)
    """
    if not content:
        return content, False

    stripped = content.lstrip()
    if not stripped or stripped[0] != "{":
        return content, False

    # lstrip 으로 잘린 leading whitespace 보존을 위해 원본 인덱스 기준으로 동작
    start = content.index("{")
    depth = 0
    in_string = False
    escape = False
    end_idx = -1

    for i in range(start, len(content)):
        ch = content[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end_idx = i
                break

    if end_idx < 0:
        # 매칭 실패 — 비정상 JSON 으로 간주, 원문 유지
        return content, False

    tail = content[end_idx + 1 :]
    if tail.strip() == "":
        return content, False

    return content[: end_idx + 1], True


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage] = Field(min_length=1)
    options: dict[str, Any] | None = None
    think: StrictBool | None = None
    # Phase 3: RAG 주입 옵션 — 후방 호환, 기존 클라이언트가 안 보내도 무영향
    kb_collections: list[str] | None = Field(default=None, max_length=5)
    kb_top_k: int = Field(default=3, ge=1, le=20)


@router.post("/v1/chat")
async def chat(
    req: ChatRequest,
    key_info=Depends(require_api_key),
    read_timeout: float | None = Depends(llm_read_timeout),
):
    messages = [m.model_dump() for m in req.messages]
    s = get_settings()

    # Phase 1: 시스템 프롬프트 자동 주입
    if s.chat_system_prompt_injection:
        messages = inject_system_prompt(messages)

    # Phase 3: KB RAG 주입
    # 우선순위: (1) 클라이언트 명시 kb_collections, (2) auto_augment + default 컬렉션
    # 둘 다 호출 키의 allowed_collections 로 검사한다(task-015) — 범위 밖은 forbidden 표시.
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
                allowed_scopes=key_info.get("allowed_collections"),
                key_id=key_id_of(key_info["key"]) if key_info.get("key") else "-",
            )
            messages = inject_kb_context(messages, kb_text)

    thinking_options = {"think": req.think} if req.think is not None else {}
    res = await ollama_client.chat(
        messages=messages,
        model=req.model,
        options=req.options,
        read_timeout=read_timeout,
        **thinking_options,
    )

    message = res.get("message", {})
    mode_receipt = {}
    if req.think is not None:
        message = dict(message)
        raw_thinking = message.pop("thinking", "")
        mode_receipt["thinking_mode"] = {
            "requested": req.think,
            "observed": isinstance(raw_thinking, str) and bool(raw_thinking.strip()),
            "done_reason": res.get("done_reason") if res.get("done") is True else None,
        }
    if s.chat_sanitize_json_tail:
        original = message.get("content", "")
        sanitized, changed = _sanitize_json_tail(original)
        if changed:
            # 응답 스키마 보존: _sanitized 플래그 노출 금지, 로깅으로만 가시화
            logger.info(
                "chat.sanitize_json_tail trimmed=%d original_len=%d",
                len(original) - len(sanitized),
                len(original),
            )
            message = dict(message)
            message["content"] = sanitized

    return {
        "model": res.get("model"),
        "message": message,
        "eval_count": res.get("eval_count"),
        "total_duration_ms": (res.get("total_duration") or 0) // 1_000_000,
        "kb_used": kb_used,
        **mode_receipt,
    }


class GenerateRequest(BaseModel):
    model: str | None = None
    prompt: str
    options: dict[str, Any] | None = None


@router.post("/v1/generate")
async def generate(
    req: GenerateRequest,
    _key=Depends(require_api_key),
    read_timeout: float | None = Depends(llm_read_timeout),
):
    res = await ollama_client.generate(
        req.prompt, model=req.model, options=req.options, read_timeout=read_timeout,
    )
    return {
        "model": res.get("model"),
        "response": res.get("response", ""),
        "eval_count": res.get("eval_count"),
        "total_duration_ms": (res.get("total_duration") or 0) // 1_000_000,
    }
