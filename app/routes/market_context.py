"""Phase D: 시장 컨텍스트 요약 + 뉴스 RSS fetch/upsert 라우트.

POST /v1/market-context  — API key 인증, KB 검색 → LLM 요약 → Redis 캐시(30분)
POST /v1/news/fetch      — Admin token 인증, RSS fetch → KB upsert
"""
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_tz
from typing import Any, Literal, Optional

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


_PUB_DATE_RAW_MAX = 64
# 실제 발행일 문자열은 40자 안팎이다. 상한을 두지 않으면 괄호 주석 제거 정규식이
# 닫히지 않은 '(' 가 많은 입력에서 O(n²) 로 이벤트 루프를 막는다(task-007 Reviewer LOW-2).
_PUB_DATE_PARSE_MAX = 128

_RSS_ACCEPT = "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"

# YYYY-MM-DD[(T| )HH:MM[:SS[.frac]][Z|±HH[:MM]]]
_ISO_LIKE_RE = re.compile(
    r"^(\d{4})-(\d{2})-(\d{2})"
    r"(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:[.,]\d+)?)?"
    r"\s*(Z|[+-]\d{2}(?::?\d{2})?)?)?$",
    re.IGNORECASE,
)
# RFC 822 시간대는 parsedate_tz 의 오프셋을 쓰지 않고 시간대 토큰에서 직접 계산한다.
# parsedate_tz 는 원문 전체를 보고 "+09" 를 +0009(9분)로, 모르는 이름(KST)·시간대 없음을
# 0 으로, 시각에 붙은 "+0900"·쉼표 뒤 시간대를 0 으로 읽어 조용히 틀린 값을 낸다(task-007).
_RFC822_UTC_ZONES = {"GMT", "UT", "UTC", "Z"}
# 시각 토큰(앞뒤 구두점 제거 후): HH:MM[:SS] 에 시간대가 붙을 수 있다(10:40:17+0900, 10:40:17GMT).
_RFC822_TIME_RE = re.compile(r"^(\d{1,2}:\d{2}(?::\d{2})?)([+-]\d+|[A-Za-z]+)?$")
_RFC822_ZONE_HHMM_RE = re.compile(r"^([+-])(\d{2})(\d{2})$")
_RFC822_ZONE_HH_RE = re.compile(r"^([+-])(\d{2})$")
_RFC822_ZONE_NAME_RE = re.compile(r"^[A-Za-z]+$")
_TOKEN_PUNCT = ".,;"


def _parse_iso_like(s: str) -> Optional[datetime]:
    m = _ISO_LIKE_RE.match(s)
    if not m:
        return None
    year, month, day, hh, mi, ss, zone = m.groups()
    tz: timezone = timezone.utc
    if zone and zone.upper() != "Z":
        sign = -1 if zone[0] == "-" else 1
        digits = zone[1:].replace(":", "")
        tz = timezone(sign * timedelta(hours=int(digits[:2]), minutes=int(digits[2:4] or 0)))
    return datetime(
        int(year), int(month), int(day),
        int(hh or 0), int(mi or 0), int(ss or 0),
        tzinfo=tz,
    )


def _rfc822_zone_offset(zone: str) -> Optional[int]:
    """시간대 토큰 → UTC 오프셋(초). RFC 822 밖의 표기·모르는 이름은 None."""
    if m := _RFC822_ZONE_HHMM_RE.match(zone):
        sign, hh, mm = m.groups()
        if int(mm) >= 60:
            return None
        return (-1 if sign == "-" else 1) * (int(hh) * 3600 + int(mm) * 60)
    if m := _RFC822_ZONE_HH_RE.match(zone):
        return (-1 if m.group(1) == "-" else 1) * int(m.group(2)) * 3600
    if _RFC822_ZONE_NAME_RE.match(zone):
        if zone.upper() in _RFC822_UTC_ZONES:
            return 0
        # 이름 표는 parsedate_tz 의 것을 그대로 쓴다(EST·EDT 등). 0 이면 모르는 이름.
        probe = parsedate_tz(f"01 Jan 2000 00:00:00 {zone}")
        known = probe[9] if probe else None
        return known or None
    # "+09:00"·"GMT+0900"·"+900" 등
    return None


def _parse_rfc822(s: str) -> Optional[datetime]:
    # 괄호 주석은 위치와 상관없이 건너뛴다.
    stripped = re.sub(r"\([^)]*\)", " ", s)
    had_comment = stripped != s
    tokens = [t.strip(_TOKEN_PUNCT) for t in stripped.replace(",", " ").split()]
    tokens = [t for t in tokens if t]

    time_idx = None
    time_m = None
    for i, t in enumerate(tokens):
        time_m = _RFC822_TIME_RE.match(t)
        if time_m:
            time_idx = i
            break
    if time_idx is None or time_m is None:
        return None
    time_part, attached_zone = time_m.groups()

    rest = tokens[time_idx + 1:]
    if attached_zone:
        zone: Optional[str] = attached_zone
    elif rest:
        zone = rest.pop(0)
    else:
        zone = None

    if zone is None:
        # 시간대 없음 → UTC 간주. 단 "(KST)" 처럼 주석으로만 시간대를 적은 경우는
        # 실제 시간대가 따로 있다는 뜻이라 UTC 로 보지 않는다.
        if had_comment:
            return None
        offset = 0
    else:
        found = _rfc822_zone_offset(zone)
        if found is None:
            return None
        offset = found

    # 날짜·시각 필드만 parsedate_tz 에서 가져온다(시간대를 뺀 문자열로).
    parsed = parsedate_tz(" ".join(tokens[:time_idx] + [time_part] + rest))
    if parsed is None:
        return None
    return datetime(*parsed[:6], tzinfo=timezone(timedelta(seconds=offset)))


def _normalize_pub_date(raw: Optional[str]) -> Optional[str]:
    """RSS 발행일 → UTC ISO 8601(`2026-10-28T01:40:17+00:00`). 해석 불가·빈 값은 None.

    KB 의 `date` 범위 필터(Qdrant DatetimeRange)는 ISO 형식만 비교한다 — RFC 822 원문을
    그대로 넣으면 어떤 범위 검색에도 걸리지 않는다(task-007).
    """
    if not raw:
        return None
    s = raw.strip()
    if not s or len(s) > _PUB_DATE_PARSE_MAX:
        return None
    try:
        dt = _parse_iso_like(s) or _parse_rfc822(s)
        if dt is None:
            return None
        return dt.astimezone(timezone.utc).isoformat(timespec="seconds")
    except (ValueError, OverflowError, IndexError, TypeError):
        # 존재하지 않는 날짜(2월 30일)·범위 밖 시각·오프셋, UTC 변환 시 연도 범위 초과 등
        return None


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

        metadata: dict[str, Any] = {
            "source": market,
            "title": title,
            "market": market,
        }
        normalized = _normalize_pub_date(pub_date)
        if normalized is not None:
            metadata["date"] = normalized
        if pub_date:
            metadata["pub_date_raw"] = pub_date[:_PUB_DATE_RAW_MAX]

        result.append({"text": text, "metadata": metadata})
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

    # RSS fetch — 라이브러리 기본 UA(python-httpx/…)는 일부 피드(CNBC)가 403 으로 막는다.
    # follow_redirects 는 기존대로 끈 상태(3xx 처리는 task-008).
    headers = {"User-Agent": s.news_fetch_user_agent, "Accept": _RSS_ACCEPT}
    try:
        async with httpx.AsyncClient(timeout=15.0, headers=headers) as http:
            response = await http.get(rss_url)
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"RSS fetch error: {exc}") from exc

    articles = _parse_rss(response.text, req.market, req.limit)

    # date 키 없이 저장되는 항목 수(발행일 없음·해석 불가). 이 항목들은 date 범위 검색에 안 걸린다.
    date_unparsed = sum(1 for a in articles if "date" not in a["metadata"])

    if not articles:
        return {
            "upserted": 0,
            "skipped": 0,
            "collection": collection,
            "source_url": rss_url,
            "date_unparsed": 0,
        }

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
        "date_unparsed": date_unparsed,
    }
