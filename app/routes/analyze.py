"""도메인 특화 분석 endpoints.

각 endpoint는 (1) 프롬프트 템플릿 적용 → (2) Ollama chat 호출 → (3) JSON 파싱
의 표준 흐름. 클라이언트는 도메인 데이터만 보내면 됨.

KB 자동 주입(B-7 Phase 2): `kb_collections` 파라미터로 컬렉션을 명시하면 게이트웨이가
자동으로 의미 검색 후 결과 텍스트를 prompt context 에 주입한다.
"""
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import kb, ollama_client
from ..auth import require_api_key
from ..config import get_settings
from ..prompts import news_sentiment, trading_signal
from ..store import collection_in_scope
from .deps import llm_read_timeout

router = APIRouter()


def _extract_json(text: str) -> dict[str, Any]:
    """LLM 응답에서 첫 JSON 객체만 추출.

    실패 사례 카탈로그 (TradingInvest 24h 분석 — llama3 76건 실패):
      A) "..." (literal three-dot ellipsis) → 잘못된 JSON 토큰. 응답을 잘라서 출력한 케이스.
      B) ```json ... ``` 코드 펜스로 감싼 출력
      C) 끝에 trailing comma `,` (`{"a":1,}`)
      D) 본문 내 trailing comments
      E) 응답이 중간에 잘려 짝이 안 맞는 경우 (Unexpected end of input)

    전략: 1) 코드펜스 제거 → 2) 첫 `{` ~ 균형 잡힌 `}` 추출 → 3) `...` 토큰·trailing comma 제거 → 4) parse.
    실패 시 마지막 fallback으로 `json.JSONDecoder.raw_decode`로 prefix 만 시도.
    """
    if not text:
        raise HTTPException(status_code=502, detail="empty LLM response")

    # 1) 코드펜스 제거 — ```json ... ``` 또는 ``` ... ```
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1)

    # 2) 첫 `{` 찾고 균형 잡힌 `}` 까지 슬라이스 (문자열 escape 고려)
    start = text.find("{")
    if start < 0:
        raise HTTPException(status_code=502, detail="LLM returned non-JSON (no '{')")
    depth = 0
    end = -1
    in_str = False
    esc = False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
    raw = text[start : end + 1] if end > start else text[start:]

    # 3) 자주 등장하는 noise 제거
    #   - bare `...` 또는 `, ...` 또는 `[...]`/`{...}` 안의 `...` 토큰 (literal ellipsis)
    raw = re.sub(r",\s*\.\.\.", "", raw)
    raw = re.sub(r"\.\.\.\s*,", "", raw)
    raw = re.sub(r"\.\.\.", "", raw)
    #   - trailing comma before } or ]
    raw = re.sub(r",(\s*[}\]])", r"\1", raw)
    #   - // line comments (드물지만 발생)
    raw = re.sub(r"//[^\n]*", "", raw)

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # 마지막 fallback — 앞쪽 prefix만 valid한 경우 raw_decode
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        raise HTTPException(status_code=502, detail="LLM returned non-JSON (parse failed after sanitization)") from None


async def _gather_kb_context(
    collections: list[str] | None,
    query: str,
    top_k: int | None = None,
    allowed_scopes: list[str] | None = None,
    filter_: dict | None = None,
) -> tuple[str, list[dict]]:
    """주어진 컬렉션들에서 query 검색 → prompt 주입용 텍스트 + 디버깅용 hits 메타.

    컬렉션이 없거나 빈 결과면 빈 문자열 반환 → 프롬프트 KB_BLOCK 미출력.
    검색 실패(컬렉션 부재 등)는 무시하고 다른 컬렉션은 계속 진행 — 분석 자체를 막지 않음.
    scope 위반 컬렉션은 used 에 error="forbidden" 표시 후 skip — 분석 호출 자체는 막지 않음.
    """
    if not collections:
        return "", []

    s = get_settings()
    k = top_k or s.kb_default_top_k
    scopes = allowed_scopes or ["*"]
    parts: list[str] = []
    used: list[dict] = []

    for coll in collections:
        if not collection_in_scope(coll, scopes):
            used.append({"collection": coll, "hit_count": 0, "error": "forbidden"})
            continue
        try:
            hits = await kb.search(coll, query, top_k=k, filter_=filter_)
        except LookupError:
            used.append({"collection": coll, "hit_count": 0, "error": "not_found"})
            continue
        # task-014: 본문 미저장 컬렉션의 hit 에는 text 가 없다 — 주입할 본문이 있는 hit 만 센다.
        # 기존 컬렉션은 모든 hit 에 text 가 있어 결과가 그대로다.
        texts = [h["text"] for h in hits if h.get("text")]
        if not texts:
            used.append({"collection": coll, "hit_count": 0})
            continue
        used.append({"collection": coll, "hit_count": len(texts)})
        parts.append(f"[{coll}]")
        for t in texts:
            parts.append(f"- {t}")

    return "\n".join(parts), used


class TradingSignalRequest(BaseModel):
    symbol: str
    side: str
    strategy: str
    price: str
    indicators: str
    context: str = ""
    model: str | None = None
    kb_collections: list[str] | None = Field(default=None, max_length=5)
    kb_top_k: int | None = Field(default=None, ge=1, le=20)
    kb_filter: dict[str, Any] | None = None


@router.post("/v1/analyze/trading-signal")
async def analyze_trading_signal(
    req: TradingSignalRequest,
    key_info=Depends(require_api_key),
    read_timeout: float | None = Depends(llm_read_timeout),
):
    kb_query = f"{req.symbol} {req.side} {req.strategy} {req.indicators}"
    kb_text, kb_used = await _gather_kb_context(
        req.kb_collections, kb_query, req.kb_top_k,
        allowed_scopes=key_info.get("allowed_collections"),
        filter_=req.kb_filter,
    )

    msgs = trading_signal.build_messages(
        symbol=req.symbol, side=req.side, strategy=req.strategy,
        price=req.price, indicators=req.indicators, context=req.context,
        kb_text=kb_text,
    )
    res = await ollama_client.chat(
        messages=msgs, model=req.model, options={"temperature": 0.2},
        read_timeout=read_timeout,
    )
    content = res.get("message", {}).get("content", "")
    decision = _extract_json(content)
    return {
        "decision": decision,
        "model": res.get("model"),
        "duration_ms": (res.get("total_duration") or 0) // 1_000_000,
        "kb_used": kb_used,
    }


class NewsSentimentRequest(BaseModel):
    title: str
    body: str
    source: str = ""
    model: str | None = None
    kb_collections: list[str] | None = Field(default=None, max_length=5)
    kb_top_k: int | None = Field(default=None, ge=1, le=20)
    kb_filter: dict[str, Any] | None = None


@router.post("/v1/analyze/news-sentiment")
async def analyze_news_sentiment(
    req: NewsSentimentRequest,
    key_info=Depends(require_api_key),
    read_timeout: float | None = Depends(llm_read_timeout),
):
    kb_query = f"{req.title} {req.body[:200]}"
    kb_text, kb_used = await _gather_kb_context(
        req.kb_collections, kb_query, req.kb_top_k,
        allowed_scopes=key_info.get("allowed_collections"),
        filter_=req.kb_filter,
    )

    msgs = news_sentiment.build_messages(
        title=req.title, body=req.body, source=req.source, kb_text=kb_text,
    )
    res = await ollama_client.chat(
        messages=msgs, model=req.model, options={"temperature": 0.3},
        read_timeout=read_timeout,
    )
    content = res.get("message", {}).get("content", "")
    parsed = _extract_json(content)
    return {
        "result": parsed,
        "model": res.get("model"),
        "duration_ms": (res.get("total_duration") or 0) // 1_000_000,
        "kb_used": kb_used,
    }
