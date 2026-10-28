"""task-007: 뉴스 RSS 발행일 UTC ISO 8601 정규화 + 해외 RSS 기본 원천 교체.

검증 범위:
- _normalize_pub_date 형식별 기대값(정확한 문자열)·경계값·해석 불가 → None
- _parse_rss 의 date 키 유무·pub_date_raw 보존(64자)·반환 구조 불변
- /v1/news/fetch: 정규화 date 가 upsert 항목에 들어감·컬렉션 선택·응답 키(date_unparsed 추가)
- 정규화 값이 KB date 범위 필터(DatetimeRange, in-memory Qdrant)에 실제로 걸리는지
- 기본 news_us_rss_url 이 멈춘 Dow Jones 주소가 아니고 https, 환경변수로 덮어쓰기 가능
- RSS 요청에 서비스 식별 User-Agent·Accept 를 붙인다(CNBC 는 python-httpx 기본 UA 를 403)

외부 네트워크 없음 — RSS·Ollama 는 respx, Qdrant 는 conftest 의 in-memory 클라이언트.
.env 의 NEWS_* 값에 의존하지 않도록 라우트 설정은 환경변수만 읽게 바꿔 둔다(아래 autouse).
"""
import time
from datetime import datetime, timezone

import httpx
import pytest
import respx

from app import kb
from app.config import NEWS_FETCH_USER_AGENT_DEFAULT, Settings
from app.routes import market_context
from app.routes.market_context import _normalize_pub_date, _parse_rss

KR_RSS_URL = "https://www.yna.co.kr/rss/economy.xml"
US_RSS_URL = "https://www.cnbc.com/id/100003114/device/rss/rss.html"
OLD_DJ_URL = "https://feeds.a.dj.com/rss/RSSMarketsMain.xml"
RSS_ACCEPT = "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.5"
NEWS_ENV_VARS = (
    "NEWS_KR_RSS_URL", "NEWS_US_RSS_URL", "NEWS_KR_RSS_URLS", "NEWS_US_RSS_URLS",
    "NEWS_FETCH_USER_AGENT", "NEWS_FETCH_MAX_ITEMS",
)
# task-008: 응답 fresh 계산 시각 고정(MIXED_RSS 의 10-28 기사 2건이 72시간 안).
FIXED_NOW = datetime(2026, 10, 29, 0, 0, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _isolate_news_settings(monkeypatch):
    """NEWS_* 환경변수를 지우고, 라우트의 설정을 .env 없이 만든다 → 코드 기본값만 쓴다."""
    for name in NEWS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(market_context, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(market_context, "_utcnow", lambda: FIXED_NOW)


@pytest.fixture
def single_us_feed(monkeypatch):
    """task-007 시험은 시장당 피드 1개를 전제한다 — 해외 기본값(4개) 대신 CNBC 하나로 고정."""
    monkeypatch.setenv("NEWS_US_RSS_URLS", US_RSS_URL)


def _rss(*items: tuple[str, str, str | None]) -> str:
    """(title, description, pubDate|None) 목록 → RSS 2.0 XML. pubDate None 이면 태그 생략."""
    body = []
    for title, desc, pub in items:
        pub_xml = f"<pubDate>{pub}</pubDate>" if pub is not None else ""
        body.append(
            f"<item><title>{title}</title><description>{desc}</description>{pub_xml}</item>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        "<title>t</title>" + "".join(body) + "</channel></rss>"
    )


# ── 1. _normalize_pub_date — 형식별 기대값 ──

@pytest.mark.parametrize(
    "raw, expected",
    [
        # RFC 822/2822 — 숫자 오프셋
        ("Wed, 28 Oct 2026 10:40:17 +0900", "2026-10-28T01:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17 -0500", "2026-10-28T15:40:17+00:00"),
        # RFC 822 — GMT 와 +0000 은 같은 값
        ("Wed, 28 Oct 2026 10:40:17 GMT", "2026-10-28T10:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17 +0000", "2026-10-28T10:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17 UT", "2026-10-28T10:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17 -0000", "2026-10-28T10:40:17+00:00"),
        # RFC 822 — 초 없음 (CNBC 일부 항목)
        ("Wed, 28 Oct 2026 02:17 GMT", "2026-10-28T02:17:00+00:00"),
        # RFC 822 — 미국 시간대 이름(표준 정의된 것만)
        ("Wed, 28 Oct 2026 10:40:17 EDT", "2026-10-28T14:40:17+00:00"),
        # RFC 822 — 괄호 주석
        ("Wed, 28 Oct 2026 10:40:17 +0900 (KST)", "2026-10-28T01:40:17+00:00"),
        # RFC 822 — 시(時)만 있는 2자리 오프셋. parsedate_tz 는 +0009(9분)로 잘못 읽는다
        ("Wed, 28 Oct 2026 10:40:17 +09", "2026-10-28T01:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17 -05", "2026-10-28T15:40:17+00:00"),
        # RFC 822 — 분 단위 오프셋
        ("Wed, 28 Oct 2026 10:40:17 +0530", "2026-10-28T05:10:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17 -0330", "2026-10-28T14:10:17+00:00"),
        # RFC 822 — 비표준 배치: 시각에 붙은 시간대
        ("Wed, 28 Oct 2026 10:40:17+0900", "2026-10-28T01:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17-0500", "2026-10-28T15:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17+09", "2026-10-28T01:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17GMT", "2026-10-28T10:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17EST", "2026-10-28T15:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17EDT", "2026-10-28T14:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40+0900", "2026-10-28T01:40:00+00:00"),
        # RFC 822 — 초 없음 + 숫자 시간대
        ("Wed, 28 Oct 2026 10:40 +0900", "2026-10-28T01:40:00+00:00"),
        # RFC 822 — 주석이 시간대 앞/뒤/양쪽
        ("Wed, 28 Oct 2026 10:40:17 (UTC) +0900", "2026-10-28T01:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17 (x) +0900 (KST)", "2026-10-28T01:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17 (note) EST", "2026-10-28T15:40:17+00:00"),
        # RFC 822 — 쉼표·마침표가 시간대 앞/뒤
        ("Wed, 28 Oct 2026 10:40:17 +0900,", "2026-10-28T01:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17, +0900", "2026-10-28T01:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17 EDT.", "2026-10-28T14:40:17+00:00"),
        ("Wed, 28 Oct 2026 10:40:17+0900.", "2026-10-28T01:40:17+00:00"),
        # 시간대 이름 대소문자
        ("Wed, 28 Oct 2026 10:40:17 gmt", "2026-10-28T10:40:17+00:00"),
        # asctime 계열 — 시간대 뒤에 연도
        ("Wed Oct 28 10:40:17 GMT 2026", "2026-10-28T10:40:17+00:00"),
        # RFC 822 — 시간대 없음 → UTC 간주
        ("Wed, 28 Oct 2026 10:40:17", "2026-10-28T10:40:17+00:00"),
        # ISO 8601
        ("2026-10-28T10:40:17Z", "2026-10-28T10:40:17+00:00"),
        ("2026-10-28T10:40:17z", "2026-10-28T10:40:17+00:00"),
        ("2026-10-28T10:40:17+09:00", "2026-10-28T01:40:17+00:00"),
        ("2026-10-28T10:40:17-0500", "2026-10-28T15:40:17+00:00"),
        # ISO — 분 단위 오프셋(인도 +05:30, 뉴펀들랜드 -03:30)
        ("2026-10-28T10:40:17+05:30", "2026-10-28T05:10:17+00:00"),
        ("2026-10-28T10:40:17-03:30", "2026-10-28T14:10:17+00:00"),
        ("2026-10-28T10:40:17+0530", "2026-10-28T05:10:17+00:00"),
        ("2026-10-28T10:40:17+09", "2026-10-28T01:40:17+00:00"),
        ("2026-10-28T10:40:17.123456+00:00", "2026-10-28T10:40:17+00:00"),
        ("2026-10-28T10:40", "2026-10-28T10:40:00+00:00"),
        # Investing.com 형식 — 시간대 없음 → UTC 간주
        ("2026-10-28 10:40:17", "2026-10-28T10:40:17+00:00"),
        # 날짜만
        ("2026-10-28", "2026-10-28T00:00:00+00:00"),
    ],
)
def test_normalize_formats(raw, expected):
    assert _normalize_pub_date(raw) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        # 시간대 오프셋이 날짜를 넘김 — KST 03:00 은 UTC 전날 18:00
        ("Wed, 28 Oct 2026 03:00:00 +0900", "2026-10-27T18:00:00+00:00"),
        # 음수 오프셋이 다음 날로 넘김
        ("Wed, 28 Oct 2026 22:00:00 -0500", "2026-10-29T03:00:00+00:00"),
        # 윤년 2월 29일 → 3월 1일로 넘김
        ("Thu, 29 Feb 2024 23:30:00 -0100", "2024-03-01T00:30:00+00:00"),
        # 연말 → 새해
        ("Thu, 31 Dec 2026 23:59:59 -0100", "2027-01-01T00:59:59+00:00"),
        # 월초 → 전월 말
        ("Sun, 01 Nov 2026 08:00:00 +0900", "2026-10-31T23:00:00+00:00"),
        ("2026-03-01T05:00:00+09:00", "2026-02-28T20:00:00+00:00"),
        # 앞뒤 공백·줄바꿈
        ("   Wed, 28 Oct 2026 10:40:17 GMT \n", "2026-10-28T10:40:17+00:00"),
        ("\t2026-10-28 10:40:17  ", "2026-10-28T10:40:17+00:00"),
    ],
)
def test_normalize_boundaries(raw, expected):
    assert _normalize_pub_date(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "garbage",
        "yesterday",
        "28 Oct 2026",                          # 시각 없는 RFC 조각
        "Wed, 30 Feb 2026 10:40:17 GMT",        # 존재하지 않는 날짜
        "Wed, 28 Oct 2026 25:40:17 GMT",        # 범위 밖 시각
        "2026-13-01",                           # 존재하지 않는 월
        "2025-02-29",                           # 평년 2월 29일
        "2026-10-28T10:40:17+24:00",            # 범위 밖 오프셋
        "Wed, 28 Oct 2026 10:40:17 KST",        # 표준에 없는 시간대 이름 — 지어내지 않는다
        "0001-01-01T00:00:00+09:00",            # UTC 변환 시 연도 범위 초과
        "Wed, 28 Oct 2026 10:40:17 (KST)",      # 숫자 시간대 없이 주석만 — UTC 로 보지 않는다
        "Wed, 28 Oct 2026 10:40:17 +09:00",     # RFC 822 에 콜론 오프셋
        "Wed, 28 Oct 2026 10:40:17 GMT+0900",   # 비표준 결합 표기
        "Wed, 28 Oct 2026 10:40:17 +900",       # 3자리 오프셋
        "Wed, 28 Oct 2026 10:40:17 +0960",      # 분 60 이상
        "Wed, 28 Oct 2026 10:40:17+09:00",      # 시각에 붙은 콜론 오프셋
        "Wed, 28 Oct 2026 10:40:17+900",        # 시각에 붙은 3자리 오프셋
        "Wed, 28 Oct 2026 10:40:17KST",         # 시각에 붙은 모르는 이름
        "Wed, 28 Oct 2026 10:40:17 (KST),",     # 주석만 + 쉼표 — 숫자 시간대 없음
        "Wed, 28 Oct 2026 10:40:17 jst",        # 모르는 이름(소문자)
        "Wed Oct 28 10:40:17 2026",             # 시각 뒤가 연도 — 시간대로 볼 수 없음
        "Wed, 28 Oct 2026 1040:17 +0900",       # 시각 형식 아님
    ],
)
def test_normalize_unparseable_returns_none(raw):
    assert _normalize_pub_date(raw) is None


def test_normalize_length_cap_boundary():
    """공백 제거 후 128자까지는 해석, 129자부터는 정규식 처리 전에 None."""
    base = "Wed, 28 Oct 2026 10:40:17 +0900 ("
    s128 = base + "x" * (128 - len(base) - 1) + ")"
    s129 = base + "x" * (129 - len(base) - 1) + ")"
    assert len(s128) == 128 and len(s129) == 129
    assert _normalize_pub_date(s128) == "2026-10-28T01:40:17+00:00"
    assert _normalize_pub_date(s129) is None
    # 앞뒤 공백은 길이에 세지 않는다
    assert _normalize_pub_date("   " + s128 + "   ") == "2026-10-28T01:40:17+00:00"


def test_normalize_long_unclosed_parens_is_fast():
    """닫히지 않은 '(' 10만 개 — 상한이 없으면 수 초(O(n²)), 상한이 있으면 즉시 None."""
    evil = "Wed, 28 Oct 2026 10:40:17 GMT " + "(" * 100_000
    t0 = time.perf_counter()
    assert _normalize_pub_date(evil) is None
    assert time.perf_counter() - t0 < 0.5


def test_normalize_output_is_fixed_shape():
    """출력은 항상 초 단위·+00:00 고정 — 문자열 비교·정렬이 시간 순서와 일치한다."""
    out = _normalize_pub_date("Wed, 28 Oct 2026 10:40:17 +0900")
    assert out is not None
    assert len(out) == len("2026-10-28T01:40:17+00:00")
    assert out.endswith("+00:00")


# ── 2. _parse_rss — date 키 유무·pub_date_raw 보존·구조 불변 ──

def test_parse_rss_normalizes_and_keeps_raw():
    xml = _rss(("제목A", "본문A", "Wed, 28 Oct 2026 10:40:17 +0900"))
    items = _parse_rss(xml, "domestic", 20)
    assert len(items) == 1
    it = items[0]
    assert set(it.keys()) == {"text", "metadata"}
    assert it["text"] == "제목A. 본문A"
    assert it["metadata"] == {
        "source": "domestic",
        "title": "제목A",
        "market": "domestic",
        "date": "2026-10-28T01:40:17+00:00",
        "pub_date_raw": "Wed, 28 Oct 2026 10:40:17 +0900",
    }


def test_parse_rss_unparseable_omits_date_but_keeps_raw():
    xml = _rss(("제목B", "본문B", "not a date"))
    meta = _parse_rss(xml, "overseas", 20)[0]["metadata"]
    assert "date" not in meta
    assert meta["pub_date_raw"] == "not a date"
    assert meta["source"] == "overseas" and meta["market"] == "overseas"


def test_parse_rss_missing_pubdate_has_neither_key():
    xml = _rss(("제목C", "본문C", None), ("제목D", "본문D", "   "))
    items = _parse_rss(xml, "domestic", 20)
    assert len(items) == 2
    for it in items:
        assert "date" not in it["metadata"]
        assert "pub_date_raw" not in it["metadata"]


def test_parse_rss_raw_truncated_to_64():
    long_raw = "x" * 200
    meta = _parse_rss(_rss(("t", "d", long_raw)), "domestic", 20)[0]["metadata"]
    assert meta["pub_date_raw"] == "x" * 64
    assert "date" not in meta


def test_parse_rss_limit_and_empty_text_unchanged():
    xml = _rss(("", "", "Wed, 28 Oct 2026 10:40:17 GMT"),
               ("a", "b", "Wed, 28 Oct 2026 10:40:17 GMT"),
               ("c", "d", "Wed, 28 Oct 2026 10:40:17 GMT"))
    # limit 은 빈 항목 포함 원문 순서로 자른다(기존 동작)
    items = _parse_rss(xml, "domestic", 2)
    assert [i["text"] for i in items] == ["a. b"]


# ── 3. /v1/news/fetch — kb mock 으로 upsert 항목·컬렉션·응답 키 확인 ──

@pytest.fixture
def kb_capture(monkeypatch):
    """kb 쪽 호출을 가로채 upsert 항목을 기록한다(Qdrant·임베딩 우회)."""
    calls: dict = {"upsert": [], "create": []}

    async def fake_meta(name):
        return {"name": name, "model": "bge-m3", "dim": 4}

    async def fake_upsert(collection, items):
        calls["upsert"].append((collection, items))
        return {"upserted": len(items), "ids": [str(i) for i in range(len(items))]}

    async def fake_create(name, model=None):
        calls["create"].append(name)

    monkeypatch.setattr(kb, "get_collection_meta", fake_meta)
    monkeypatch.setattr(kb, "upsert_items", fake_upsert)
    monkeypatch.setattr(kb, "create_collection", fake_create)
    return calls


MIXED_RSS = _rss(
    ("기사1", "본문1", "Wed, 28 Oct 2026 10:40:17 +0900"),
    ("기사2", "본문2", "Wed, 28 Oct 2026 02:17 GMT"),
    ("기사3", "본문3", "nonsense"),
    ("기사4", "본문4", None),
)


@pytest.mark.parametrize(
    "market, url, collection",
    [
        ("domestic", KR_RSS_URL, "news.kr_market"),
        ("overseas", US_RSS_URL, "news.us_market"),
    ],
)
def test_fetch_news_upserts_normalized_dates(client, admin_token, kb_capture, single_us_feed,
                                             market, url, collection):
    with respx.mock(assert_all_called=True) as m:
        route = m.get(url).mock(return_value=httpx.Response(200, text=MIXED_RSS))
        r = client.post(
            "/v1/news/fetch",
            headers={"X-Admin-Token": admin_token},
            json={"market": market, "limit": 20},
        )

    assert r.status_code == 200, r.text
    sent = route.calls.last.request
    assert not sent.headers["user-agent"].startswith("python-httpx")
    assert sent.headers["user-agent"] == NEWS_FETCH_USER_AGENT_DEFAULT
    assert sent.headers["accept"] == RSS_ACCEPT
    body = r.json()
    feed_host = "www.yna.co.kr" if market == "domestic" else "www.cnbc.com"
    assert body == {
        "upserted": 4,
        "skipped": 0,
        "collection": collection,
        "source_url": url,
        "date_unparsed": 2,
        "sources": [{"url": url, "items": 4, "fresh": 2}],
        "fresh": 2,
        # task-009: 기사 메타 items(링크·guid 없는 MIXED_RSS 라 link·guid 는 null) + mode
        "mode": "ingest",
        "items": [
            {"guid": None, "link": None, "title": "기사2",
             "published_at": "2026-10-28T02:17:00+00:00",
             "pub_date_raw": "Wed, 28 Oct 2026 02:17 GMT", "feed_host": feed_host},
            {"guid": None, "link": None, "title": "기사1",
             "published_at": "2026-10-28T01:40:17+00:00",
             "pub_date_raw": "Wed, 28 Oct 2026 10:40:17 +0900", "feed_host": feed_host},
            {"guid": None, "link": None, "title": "기사3",
             "published_at": None, "pub_date_raw": "nonsense", "feed_host": feed_host},
            {"guid": None, "link": None, "title": "기사4",
             "published_at": None, "pub_date_raw": None, "feed_host": feed_host},
        ],
    }
    assert len(kb_capture["upsert"]) == 1
    coll, items = kb_capture["upsert"][0]
    assert coll == collection
    dates = [it["metadata"].get("date") for it in items]
    # task-008: 피드 안에서 최신순(날짜 없는 항목은 뒤에 원래 순서대로)으로 뽑는다.
    assert dates == ["2026-10-28T02:17:00+00:00", "2026-10-28T01:40:17+00:00", None, None]
    assert items[2]["metadata"]["pub_date_raw"] == "nonsense"
    assert all(it["metadata"]["market"] == market for it in items)


def test_fetch_news_empty_feed_has_date_unparsed_zero(client, admin_token, kb_capture):
    with respx.mock(assert_all_called=True) as m:
        m.get(KR_RSS_URL).mock(return_value=httpx.Response(200, text=_rss()))
        r = client.post(
            "/v1/news/fetch",
            headers={"X-Admin-Token": admin_token},
            json={"market": "domestic"},
        )
    assert r.status_code == 200, r.text
    assert r.json() == {
        "upserted": 0,
        "skipped": 0,
        "collection": "news.kr_market",
        "source_url": KR_RSS_URL,
        "date_unparsed": 0,
        "sources": [{"url": KR_RSS_URL, "items": 0, "fresh": 0}],
        "fresh": 0,
        "mode": "ingest",
        "items": [],
    }
    assert kb_capture["upsert"] == []


@pytest.mark.parametrize("market, url", [("domestic", KR_RSS_URL), ("overseas", US_RSS_URL)])
@pytest.mark.parametrize(
    "env_value, expected",
    [
        ("custom-agent/2.0 (+ops)", "custom-agent/2.0 (+ops)"),
        ("  padded-agent/1.0  ", "padded-agent/1.0"),
        ("", NEWS_FETCH_USER_AGENT_DEFAULT),
        ("   ", NEWS_FETCH_USER_AGENT_DEFAULT),
    ],
)
def test_fetch_news_user_agent_from_env(client, admin_token, kb_capture, monkeypatch, single_us_feed,
                                        market, url, env_value, expected):
    monkeypatch.setenv("NEWS_FETCH_USER_AGENT", env_value)
    with respx.mock(assert_all_called=True) as m:
        route = m.get(url).mock(return_value=httpx.Response(200, text=MIXED_RSS))
        r = client.post(
            "/v1/news/fetch",
            headers={"X-Admin-Token": admin_token},
            json={"market": market},
        )
    assert r.status_code == 200, r.text
    ua = route.calls.last.request.headers["user-agent"]
    assert ua == expected
    assert not ua.startswith("python-httpx")


def test_fetch_news_upstream_403_still_502(client, admin_token, kb_capture, single_us_feed):
    """원천이 403 을 주면 기존대로 502(동작 불변) — UA 로 막힌 경우 운영에서 보이는 모습."""
    with respx.mock(assert_all_called=True) as m:
        m.get(US_RSS_URL).mock(return_value=httpx.Response(403, text="Forbidden"))
        r = client.post(
            "/v1/news/fetch",
            headers={"X-Admin-Token": admin_token},
            json={"market": "overseas"},
        )
    assert r.status_code == 502
    assert kb_capture["upsert"] == []


def test_fetch_news_still_requires_admin(client):
    r = client.post("/v1/news/fetch", json={"market": "overseas"})
    assert r.status_code == 403


# ── 4. 필터 정합 — 정규화 값이 실제 KB date 범위 필터에 걸린다 (in-memory Qdrant) ──

def test_normalized_date_matches_kb_date_filter(client, admin_token, issued_key,
                                                respx_mock_embeddings):
    """fetch → in-memory Qdrant 저장 → app 의 date 범위 필터(DatetimeRange)로 검색.

    StockInvest 가 보내는 형식({"date": {"gte": "YYYY-MM-DD"}})을 그대로 쓴다.
    """
    rss = _rss(
        ("최근기사", "최근 본문", "Wed, 28 Oct 2026 10:40:17 +0900"),
        ("경계기사", "경계 본문", "Sun, 25 Oct 2026 08:59:59 +0900"),  # UTC 10-24 23:59:59
        ("옛기사", "옛 본문", "Mon, 27 Jan 2025 12:00:00 GMT"),
        ("날짜없음", "날짜 없는 본문", "unknown"),
    )
    respx_mock_embeddings.get(KR_RSS_URL).mock(return_value=httpx.Response(200, text=rss))
    r = client.post(
        "/v1/news/fetch",
        headers={"X-Admin-Token": admin_token},
        json={"market": "domestic", "limit": 20},
    )
    assert r.status_code == 200, r.text
    assert r.json()["upserted"] == 4
    assert r.json()["date_unparsed"] == 1

    s = client.post(
        "/v1/kb/news.kr_market/search",
        headers={"X-API-Key": issued_key["key"]},
        json={"query": "뉴스", "top_k": 10, "filter": {"date": {"gte": "2026-10-25"}}},
    )
    assert s.status_code == 200, s.text
    titles = sorted(h["metadata"]["title"] for h in s.json()["hits"])
    # 경계기사(UTC 10-24 23:59:59)·옛기사·날짜없음은 제외
    assert titles == ["최근기사"]

    s2 = client.post(
        "/v1/kb/news.kr_market/search",
        headers={"X-API-Key": issued_key["key"]},
        json={"query": "뉴스", "top_k": 10, "filter": {"date": {"gte": "2026-10-24"}}},
    )
    assert sorted(h["metadata"]["title"] for h in s2.json()["hits"]) == ["경계기사", "최근기사"]


def test_rfc822_raw_date_never_matches_filter(client, admin_token, issued_key,
                                              respx_mock_embeddings):
    """회귀 근거: 정규화 전처럼 RFC 822 원문을 date 로 넣으면 범위 필터에 걸리지 않는다."""
    client.post("/v1/kb/collections", headers={"X-Admin-Token": admin_token},
                json={"name": "news.kr_market"})
    up = client.post(
        "/v1/kb/news.kr_market/upsert",
        headers={"X-API-Key": issued_key["key"]},
        json={"items": [{"text": "옛 방식", "metadata": {"date": "Wed, 28 Oct 2026 10:40:17 +0900"}}]},
    )
    assert up.status_code == 200, up.text
    s = client.post(
        "/v1/kb/news.kr_market/search",
        headers={"X-API-Key": issued_key["key"]},
        json={"query": "뉴스", "top_k": 10, "filter": {"date": {"gte": "2020-01-01"}}},
    )
    assert s.status_code == 200
    assert s.json()["hits"] == []


# ── 5. 해외 RSS 기본 원천 ──

def test_default_us_rss_url_replaced(monkeypatch):
    monkeypatch.delenv("NEWS_US_RSS_URL", raising=False)
    s = Settings(_env_file=None)
    assert s.news_us_rss_url == US_RSS_URL
    assert s.news_us_rss_url.startswith("https://")
    assert "feeds.a.dj.com" not in s.news_us_rss_url
    # 국내 원천은 그대로
    assert s.news_kr_rss_url == KR_RSS_URL


def test_default_user_agent(monkeypatch):
    s = Settings(_env_file=None)
    assert s.news_fetch_user_agent == NEWS_FETCH_USER_AGENT_DEFAULT == "home-m4-api/1.0 (+rss-fetch)"


@pytest.mark.parametrize("value", ["", "   ", "\t"])
def test_user_agent_blank_env_falls_back(monkeypatch, value):
    monkeypatch.setenv("NEWS_FETCH_USER_AGENT", value)
    assert Settings(_env_file=None).news_fetch_user_agent == NEWS_FETCH_USER_AGENT_DEFAULT


def test_user_agent_env_override(monkeypatch):
    monkeypatch.setenv("NEWS_FETCH_USER_AGENT", "ops-agent/9")
    assert Settings(_env_file=None).news_fetch_user_agent == "ops-agent/9"


def test_us_rss_url_env_override(monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URL", "https://example.test/feed.xml")
    s = Settings(_env_file=None)
    assert s.news_us_rss_url == "https://example.test/feed.xml"
    assert s.news_us_rss_url != OLD_DJ_URL
