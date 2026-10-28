"""Phase D: 시장 컨텍스트 요약 + 뉴스 RSS fetch/upsert 라우트.

POST /v1/market-context  — API key 인증, KB 검색 → LLM 요약 → Redis 캐시(30분)
POST /v1/news/fetch      — Admin token 인증, RSS fetch(시장별 여러 피드) → KB upsert
"""
import asyncio
import hashlib
import html
import json
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_tz
from typing import Any, Literal, Optional
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import kb, ollama_client, store
from ..auth import require_admin, require_api_key
from ..config import get_settings
from .deps import llm_read_timeout

router = APIRouter()
logger = logging.getLogger(__name__)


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
    # peek: 피드 수신·병합까지만 하고 KB(컬렉션·임베딩·upsert)는 건드리지 않는다(task-009).
    mode: Literal["ingest", "peek"] = "ingest"


_PUB_DATE_RAW_MAX = 64
# task-009: 기사 메타 상한. 넘거나 제어문자가 섞이면 저장·반환하지 않는다(None).
_LINK_MAX = 512
_GUID_MAX = 300
_ITEM_TITLE_MAX = 400
_LINK_SCHEMES = {"http", "https"}
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_WHITESPACE_RE = re.compile(r"\s")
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


def _clean_text_field(raw: Optional[str], max_len: int) -> Optional[str]:
    """앞뒤 공백 제거. 빈 값·상한 초과·제어문자 포함은 None(자르지 않고 버린다)."""
    if raw is None:
        return None
    s = raw.strip()
    if not s or len(s) > max_len or _CONTROL_CHAR_RE.search(s):
        return None
    return s


def _clean_link(raw: Optional[str]) -> Optional[str]:
    """기사 링크 정제 — http/https 절대 URL 만. 링크로 요청을 보내지 않는다(저장·반환 전용)."""
    s = _clean_text_field(raw, _LINK_MAX)
    if s is None or _WHITESPACE_RE.search(s):  # 앞뒤 strip 뒤에도 공백이 남으면 무효
        return None
    try:
        parts = urlsplit(s)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme.lower() not in _LINK_SCHEMES or not host:
        return None
    return s


def _parse_rss(xml_text: str, market: str, limit: int,
               feed_host: Optional[str] = None) -> list[dict]:
    """RSS XML → KB upsert용 item 목록."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise HTTPException(status_code=502, detail=f"RSS parse error: {exc}") from exc

    items = root.findall(".//item")
    result = []
    for item in items[:limit]:
        title_el = item.find("title")
        desc_el = item.find("description")
        date_el = item.find("pubDate")
        link_el = item.find("link")
        guid_el = item.find("guid")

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

        # task-009 출처 메타(가산). 값이 있을 때만 키를 둔다 — 포인트 ID(본문 해시)는 그대로.
        link = _clean_link(link_el.text) if link_el is not None else None
        # RSS 2.0: isPermaLink 속성이 없으면 permalink 로 본다. 대체값도 _clean_link 를 거치므로
        # 'tag:…' 같은 비 URL guid 는 탈락한다.
        if link is None and guid_el is not None \
                and (guid_el.get("isPermaLink") or "").strip().lower() != "false":
            link = _clean_link(guid_el.text)
        guid = _clean_text_field(guid_el.text, _GUID_MAX) if guid_el is not None else None
        if link is not None:
            metadata["source_url"] = link
        if guid is not None:
            metadata["guid"] = guid
        if feed_host:
            metadata["feed_host"] = feed_host

        result.append({"text": text, "metadata": metadata})
    return result


def _article_item(article: dict) -> dict[str, Any]:
    """응답 `items` 의 기사 한 건. 없는 값은 null."""
    meta = article["metadata"]
    title = meta.get("title") or None
    return {
        "guid": meta.get("guid"),
        "link": meta.get("source_url"),
        "title": title[:_ITEM_TITLE_MAX] if title else None,
        "published_at": meta.get("date"),
        "pub_date_raw": meta.get("pub_date_raw"),
        "feed_host": meta.get("feed_host"),
    }


# ---------- 여러 피드 수집 (task-008) ----------

# 응답 `fresh` 의 기준 — StockInvest T-106(뉴스 0건 감시)이 읽는다.
NEWS_FRESH_WINDOW_HOURS = 72
# 피드 하나당 벽시계 상한. httpx timeout 은 연산(연결·읽기)별이라 느리게 흘려보내는 서버나
# 리다이렉트 여러 번이면 합계가 더 길어진다 — 호출자(앱)의 요청 제한 60초 안에 끝나게 묶는다.
_FEED_TIMEOUT_SECONDS = 15.0
# 리다이렉트는 설정한 URL 에서 시작하는 것만 따라간다(요청 본문으로 URL 을 받지 않음).
_FEED_MAX_REDIRECTS = 3
# 피드 하나에서 읽을 최대 항목 수(라운드로빈 전에). 비정상적으로 큰 피드의 메모리·CPU 상한.
_FEED_ITEMS_MAX = 200

_TITLE_PUNCT_RE = re.compile(r"[^\w\s]+")
_SPACES_RE = re.compile(r"\s+")


def _utcnow() -> datetime:
    """`fresh` 계산용 현재 시각. 시험에서 고정하려고 함수로 둔다."""
    return datetime.now(timezone.utc)


class _FeedError(Exception):
    """피드 하나의 실패. code 는 응답 `sources[].error` 에 그대로 실리는 짧은 분류어다
    (URL·헤더·예외 원문을 싣지 않는다)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _classify_fetch_error(exc: Exception) -> str:
    if isinstance(exc, (httpx.TimeoutException, asyncio.TimeoutError)):
        return "timeout"
    if isinstance(exc, httpx.TooManyRedirects):
        return "too_many_redirects"
    if isinstance(exc, httpx.HTTPStatusError):
        return f"http_{exc.response.status_code}"
    if isinstance(exc, (httpx.InvalidURL, httpx.UnsupportedProtocol)):
        return "invalid_url"
    if isinstance(exc, httpx.HTTPError):
        return "network_error"
    return "error"


async def _fetch_feed(http: httpx.AsyncClient, url: str, market: str) -> list[dict]:
    try:
        response = await asyncio.wait_for(http.get(url), timeout=_FEED_TIMEOUT_SECONDS)
        response.raise_for_status()
    except (httpx.HTTPError, httpx.InvalidURL, asyncio.TimeoutError) as exc:
        raise _FeedError(_classify_fetch_error(exc)) from exc
    try:
        return _parse_rss(response.text, market, _FEED_ITEMS_MAX, feed_host=_feed_host(url))
    except HTTPException as exc:  # _parse_rss 는 XML 오류를 502 HTTPException 으로 올린다
        raise _FeedError("parse_error") from exc


async def _fetch_feed_safe(
    http: httpx.AsyncClient, url: str, market: str
) -> tuple[list[dict], Optional[str], Optional[str]]:
    """피드 하나를 받아 (항목, 오류 분류어|None, 예상 밖 예외의 타입 이름|None).
    예외를 밖으로 내지 않아 gather 의 다른 피드가 취소되지 않는다.
    CancelledError(BaseException)는 그대로 전파된다."""
    try:
        return await _fetch_feed(http, url, market), None, None
    except _FeedError as exc:
        return [], exc.code, None
    except Exception as exc:  # 예상 밖 오류도 그 피드만 실패로 처리
        return [], _classify_fetch_error(exc), type(exc).__name__


def _feed_host(url: str) -> str:
    """로그용 피드 식별자 — 호스트명만(쿼리·경로·사용자 정보·포트 제외)."""
    try:
        return urlsplit(url).hostname or "invalid"
    except ValueError:
        return "invalid"


def _log_feed_health(market: str, url: str, items: int, fresh: int,
                     error: Optional[str], exc_type: Optional[str]) -> None:
    """피드 하나에 대해 요청당 최대 1줄. 호출자(앱)는 sources 를 읽지 않으므로 일부 피드의
    실패·정지(200 인데 최근 기사 0건 — task-007 Dow Jones 유형)가 다른 피드에 가려지지 않게
    게이트웨이 로그에 남긴다(task-008 Reviewer MEDIUM-1)."""
    host = _feed_host(url)
    if error is not None:
        if exc_type:
            logger.warning("news feed failed: market=%s host=%s code=%s exc=%s",
                           market, host, error, exc_type)
        else:
            logger.warning("news feed failed: market=%s host=%s code=%s", market, host, error)
    elif fresh == 0:
        logger.warning("news feed stale: market=%s host=%s items=%d fresh_%dh=0",
                       market, host, items, NEWS_FRESH_WINDOW_HOURS)


def _normalize_title(title: str) -> str:
    """중복 판정용 제목: HTML 엔티티 해제·소문자·구두점 제거·공백 정리. 퍼지 매칭은 하지 않는다."""
    t = html.unescape(title or "").lower()
    t = _TITLE_PUNCT_RE.sub(" ", t)
    return _SPACES_RE.sub(" ", t).strip()


def _newest_first(items: list[dict]) -> list[dict]:
    """date(UTC ISO 고정 형식 → 문자열 비교 = 시간 비교) 최신순. date 없는 항목은
    날짜 있는 항목 뒤에 원래 순서대로 둔다(안정 정렬)."""
    dated = [it for it in items if it["metadata"].get("date")]
    undated = [it for it in items if not it["metadata"].get("date")]
    dated.sort(key=lambda it: it["metadata"]["date"], reverse=True)
    return dated + undated


def _merge_round_robin(per_feed: list[list[dict]], limit: int) -> list[dict]:
    """피드별 최신순 목록을 설정 순서대로 한 건씩 돌아가며 뽑아 총 limit 건을 채운다.

    한 피드가 바닥나면 남은 피드끼리 계속 돌아 그 몫을 채운다. 같은 텍스트(KB point ID 와
    같은 sha256(text))이거나 정규화 제목이 같은 항목은 먼저 뽑힌 것만 남긴다.
    """
    queues = [list(reversed(_newest_first(items))) for items in per_feed]  # pop() = 다음 최신
    seen_text: set[str] = set()
    seen_title: set[str] = set()
    selected: list[dict] = []
    while len(selected) < limit and any(queues):
        for q in queues:
            while q:
                item = q.pop()
                text_key = hashlib.sha256(item["text"].encode("utf-8")).hexdigest()
                title_key = _normalize_title(item["metadata"].get("title", ""))
                if text_key in seen_text or (title_key and title_key in seen_title):
                    continue
                seen_text.add(text_key)
                if title_key:
                    seen_title.add(title_key)
                selected.append(item)
                break
            if len(selected) >= limit:
                break
    return selected


def _count_fresh(articles: list[dict], now: datetime) -> int:
    cutoff = now - timedelta(hours=NEWS_FRESH_WINDOW_HOURS)
    fresh = 0
    for a in articles:
        raw = a["metadata"].get("date")
        if not raw:
            continue
        try:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                # 시간대 없는 ISO 는 UTC 로 본다 — _parse_iso_like 의 규칙과 같다.
                dt = dt.replace(tzinfo=timezone.utc)
            if dt >= cutoff:
                fresh += 1
        except (ValueError, TypeError):  # 형식 오류·문자열 아닌 값
            continue
    return fresh


@router.post("/v1/news/fetch")
async def fetch_news(
    req: NewsFetchRequest,
    _admin: None = Depends(require_admin),
) -> dict:
    s = get_settings()

    if req.market == "domestic":
        collection = "news.kr_market"
    else:
        collection = "news.us_market"
    urls = s.news_rss_urls(req.market)

    # 라이브러리 기본 UA(python-httpx/…)는 일부 피드(CNBC)가 403 으로 막는다(task-007).
    # MarketWatch·Bloomberg 공개 주소는 301 → 리다이렉트를 상한 있게 따라간다(task-008).
    headers = {"User-Agent": s.news_fetch_user_agent, "Accept": _RSS_ACCEPT}
    async with httpx.AsyncClient(
        timeout=_FEED_TIMEOUT_SECONDS,
        headers=headers,
        follow_redirects=True,
        max_redirects=_FEED_MAX_REDIRECTS,
    ) as http:
        results = await asyncio.gather(*(_fetch_feed_safe(http, u, req.market) for u in urls))

    now = _utcnow()
    sources: list[dict[str, Any]] = []
    for url, (items, error, exc_type) in zip(urls, results):
        feed_fresh = _count_fresh(items, now)
        entry: dict[str, Any] = {"url": url, "items": len(items), "fresh": feed_fresh}
        if error is not None:
            entry["error"] = error
        sources.append(entry)
        _log_feed_health(req.market, url, len(items), feed_fresh, error, exc_type)

    errors = [err for _, err, _ in results if err is not None]
    if not urls or len(errors) == len(urls):
        summary = ", ".join(errors) if errors else "no feeds configured"
        raise HTTPException(
            status_code=502,
            detail=f"RSS fetch error: all {len(urls)} feeds failed ({summary})",
        )

    articles = _merge_round_robin([items for items, _, _ in results], req.limit)

    # date 키 없이 저장되는 항목 수(발행일 없음·해석 불가). 이 항목들은 date 범위 검색에 안 걸린다.
    date_unparsed = sum(1 for a in articles if "date" not in a["metadata"])
    fresh = _count_fresh(articles, now)
    source_url = urls[0]
    items = [_article_item(a) for a in articles]

    # peek 은 KB 를 조회·생성·임베딩·upsert 하지 않는다. 호출자는 upserted:0 을 수집 실패로
    # 읽지 않아야 한다(StockInvest T-106 감시 채널에 넘기지 않음).
    if not articles or req.mode == "peek":
        return {
            "upserted": 0,
            "skipped": 0,
            "collection": collection,
            "source_url": source_url,
            "date_unparsed": date_unparsed,
            "sources": sources,
            "fresh": fresh,
            "mode": req.mode,
            "items": items,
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
        "source_url": source_url,
        "date_unparsed": date_unparsed,
        "sources": sources,
        "fresh": fresh,
        "mode": req.mode,
        "items": items,
    }
