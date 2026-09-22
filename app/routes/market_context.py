"""Phase D: 시장 컨텍스트 요약 + 뉴스 RSS fetch/upsert 라우트.

POST /v1/market-context  — API key 인증, KB 검색 → LLM 요약 → Redis 캐시(30분)
POST /v1/news/fetch      — Admin token 인증, RSS fetch → KB upsert
"""
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import kb, ollama_client, store
from ..auth import require_admin, require_api_key
from ..config import get_settings
from .deps import llm_read_timeout

router = APIRouter()


def _get_prompt_module(market: str):
    """market 파라미터에 따라 적절한 프롬프트 모듈 반환."""
    if market == "domestic":
        from ..prompts import kr_market_context
        return kr_market_context
    else:  # overseas, crypto
        from ..prompts import us_market_context
        return us_market_context

# ---------- 공통 헬퍼 ----------

def _extract_json(text: str) -> dict[str, Any]:
    """LLM 응답에서 첫 JSON 객체 추출 (analyze.py 패턴 인라인)."""
    if not text:
        raise HTTPException(status_code=502, detail="empty LLM response")

    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1)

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

    raw = re.sub(r",\s*\.\.\.", "", raw)
    raw = re.sub(r"\.\.\.\s*,", "", raw)
    raw = re.sub(r"\.\.\.", "", raw)
    raw = re.sub(r",(\s*[}\]])", r"\1", raw)
    raw = re.sub(r"//[^\n]*", "", raw)

    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        try:
            obj, _ = json.JSONDecoder().raw_decode(raw)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        raise HTTPException(
            status_code=502, detail="LLM returned non-JSON (parse failed after sanitization)"
        ) from None


def _market_collections(market: str) -> list[str]:
    """market 값에 따라 검색할 KB 컬렉션 목록 반환."""
    if market == "domestic":
        return ["news.kr_market", "news.macro"]
    else:
        # overseas, crypto
        return ["news.us_market", "news.macro"]


# ---------- POST /v1/market-context ----------

class MarketContextRequest(BaseModel):
    market: Literal["domestic", "overseas", "crypto"]
    force_refresh: bool = False


@router.post("/v1/market-context")
async def get_market_context(
    req: MarketContextRequest,
    _key_info: dict = Depends(require_api_key),
    read_timeout: float | None = Depends(llm_read_timeout),
) -> dict:
    s = get_settings()
    cache_key = f"market_context:{req.market}"
    r = store.get_redis()

    # 캐시 확인 (force_refresh=False 일 때만)
    if not req.force_refresh:
        cached = await r.get(cache_key)
        if cached:
            data = json.loads(cached)
            data["cached"] = True
            return data

    # KB에서 뉴스 검색
    collections = _market_collections(req.market)
    news_items: list[dict] = []
    for coll in collections:
        try:
            hits = await kb.search(coll, req.market, top_k=10)
            for h in hits:
                meta = h.get("metadata", {})
                news_items.append({
                    "title": meta.get("title", h.get("text", "")[:80]),
                    "body": h.get("text", ""),
                })
        except (LookupError, Exception):
            # 컬렉션이 없거나 검색 실패 → 빈 뉴스로 진행 (에러 차단하지 않음)
            pass

    # Ollama LLM 호출
    mc_prompt = _get_prompt_module(req.market)
    messages = [
        {"role": "system", "content": mc_prompt.SYSTEM},
        {"role": "user", "content": mc_prompt.build_user_prompt(news_items, req.market)},
    ]
    # task-002 R2: httpx 예외를 여기서 502 로 뭉개지 않는다. 전역 핸들러(app/errors.py)가
    # ReadTimeout→504 / ConnectError→503 / HTTPStatusError→502 로 구분해 내보내고,
    # 예외 문자열(내부 호스트 URL 포함)이 바디로 새어나가지 않게 한다.
    res = await ollama_client.chat(
        messages=messages, model=None, options={"temperature": 0.3},
        read_timeout=read_timeout,
    )

    content = res.get("message", {}).get("content", "")
    parsed = _extract_json(content)

    now_iso = datetime.now(timezone.utc).isoformat()
    result = {
        "sentiment": parsed.get("sentiment", "neutral"),
        "key_themes": parsed.get("key_themes", []),
        "risks": parsed.get("risks", []),
        "summary": parsed.get("summary", ""),
        "cached": False,
        "generated_at": now_iso,
    }

    # Redis 캐시 저장
    ttl = s.market_context_cache_ttl
    await r.setex(cache_key, ttl, json.dumps(result))

    return result


# ---------- POST /v1/news/fetch ----------

class NewsFetchRequest(BaseModel):
    market: Literal["domestic", "overseas"]
    limit: int = Field(default=20, ge=1, le=100)


def _parse_rss(xml_text: str, market: str, limit: int) -> list[dict]:
    """RSS XML → KB upsert용 item 목록."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise HTTPException(status_code=502, detail=f"RSS parse error: {exc}") from exc

    ns: dict[str, str] = {}
    items = root.findall(".//item")
    result = []
    for item in items[:limit]:
        title_el = item.find("title")
        desc_el = item.find("description")
        date_el = item.find("pubDate")

        title = (title_el.text or "").strip() if title_el is not None else ""
        description = (desc_el.text or "").strip() if desc_el is not None else ""
        pub_date = (date_el.text or "").strip() if date_el is not None else ""

        text = f"{title}. {description}".strip(". ")
        if not text:
            continue

        result.append({
            "text": text,
            "metadata": {
                "date": pub_date,
                "source": market,
                "title": title,
                "market": market,
            },
        })
    return result


@router.post("/v1/news/fetch")
async def fetch_news(
    req: NewsFetchRequest,
    _admin: None = Depends(require_admin),
) -> dict:
    s = get_settings()

    if req.market == "domestic":
        rss_url = s.news_kr_rss_url
        collection = "news.kr_market"
    else:
        rss_url = s.news_us_rss_url
        collection = "news.us_market"

    # RSS fetch
    try:
        async with httpx.AsyncClient(timeout=15.0) as http:
            response = await http.get(rss_url)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"RSS fetch error: {exc}") from exc

    articles = _parse_rss(response.text, req.market, req.limit)

    if not articles:
        return {"upserted": 0, "skipped": 0, "collection": collection, "source_url": rss_url}

    # 컬렉션이 없으면 자동 생성
    meta = await kb.get_collection_meta(collection)
    if meta is None:
        try:
            await kb.create_collection(collection, model="bge-m3")
        except kb.OrphanCollectionError as exc:
            # 메타 없이 Qdrant 에만 남은 고아 — 삼키면 곧바로 upsert 가 404/502 로 뭉개진다.
            # 복구 방법(force 삭제)을 그대로 올린다(task-005).
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError:
            pass  # 이미 생성된 경우 무시

    # KB upsert
    try:
        upsert_result = await kb.upsert_items(collection, articles)
        upserted = upsert_result.get("upserted", 0)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"KB upsert error: {exc}") from exc

    total = len(articles)
    skipped = total - upserted

    return {
        "upserted": upserted,
        "skipped": max(skipped, 0),
        "collection": collection,
        "source_url": rss_url,
    }
