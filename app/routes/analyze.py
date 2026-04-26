"""도메인 특화 분석 endpoints.

각 endpoint는 (1) 프롬프트 템플릿 적용 → (2) Ollama chat 호출 → (3) JSON 파싱
의 표준 흐름. 클라이언트는 도메인 데이터만 보내면 됨.
"""
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import ollama_client
from ..auth import require_api_key
from ..prompts import news_sentiment, trading_signal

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


class TradingSignalRequest(BaseModel):
    symbol: str
    side: str
    strategy: str
    price: str
    indicators: str
    context: str = ""
    model: str | None = None


@router.post("/v1/analyze/trading-signal")
async def analyze_trading_signal(req: TradingSignalRequest, _key=Depends(require_api_key)):
    msgs = trading_signal.build_messages(
        symbol=req.symbol, side=req.side, strategy=req.strategy,
        price=req.price, indicators=req.indicators, context=req.context,
    )
    res = await ollama_client.chat(messages=msgs, model=req.model, options={"temperature": 0.2})
    content = res.get("message", {}).get("content", "")
    decision = _extract_json(content)
    return {
        "decision": decision,
        "model": res.get("model"),
        "duration_ms": (res.get("total_duration") or 0) // 1_000_000,
    }


class NewsSentimentRequest(BaseModel):
    title: str
    body: str
    source: str = ""
    model: str | None = None


@router.post("/v1/analyze/news-sentiment")
async def analyze_news_sentiment(req: NewsSentimentRequest, _key=Depends(require_api_key)):
    msgs = news_sentiment.build_messages(title=req.title, body=req.body, source=req.source)
    res = await ollama_client.chat(messages=msgs, model=req.model, options={"temperature": 0.3})
    content = res.get("message", {}).get("content", "")
    parsed = _extract_json(content)
    return {
        "result": parsed,
        "model": res.get("model"),
        "duration_ms": (res.get("total_duration") or 0) // 1_000_000,
    }
