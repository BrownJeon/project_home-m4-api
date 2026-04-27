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

router = APIRouter()


def _extract_json(text: str) -> dict[str, Any]:
    """LLM 응답에서 첫 JSON 객체만 추출."""
    if not text:
        raise HTTPException(status_code=502, detail="empty LLM response")
    m = re.search(r"\{[\s\S]*\}", text)
    raw = m.group(0) if m else text
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=502, detail=f"LLM returned non-JSON: {e}") from e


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
        if not hits:
            used.append({"collection": coll, "hit_count": 0})
            continue
        used.append({"collection": coll, "hit_count": len(hits)})
        parts.append(f"[{coll}]")
        for h in hits:
            parts.append(f"- {h['text']}")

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
async def analyze_trading_signal(req: TradingSignalRequest, key_info=Depends(require_api_key)):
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
    res = await ollama_client.chat(messages=msgs, model=req.model, options={"temperature": 0.2})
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
async def analyze_news_sentiment(req: NewsSentimentRequest, key_info=Depends(require_api_key)):
    kb_query = f"{req.title} {req.body[:200]}"
    kb_text, kb_used = await _gather_kb_context(
        req.kb_collections, kb_query, req.kb_top_k,
        allowed_scopes=key_info.get("allowed_collections"),
        filter_=req.kb_filter,
    )

    msgs = news_sentiment.build_messages(
        title=req.title, body=req.body, source=req.source, kb_text=kb_text,
    )
    res = await ollama_client.chat(messages=msgs, model=req.model, options={"temperature": 0.3})
    content = res.get("message", {}).get("content", "")
    parsed = _extract_json(content)
    return {
        "result": parsed,
        "model": res.get("model"),
        "duration_ms": (res.get("total_duration") or 0) // 1_000_000,
        "kb_used": kb_used,
    }
