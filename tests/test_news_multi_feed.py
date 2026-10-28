"""task-008: /v1/news/fetch 시장별 여러 RSS 피드 수집.

검증 범위:
- 설정: 쉼표 목록 파싱(공백·빈 값·중복), 기본 목록, 옛 단일 변수 하위 호환 우선순위(4조합 + 경계)
- 병렬 수집: 일부 실패 허용(오류 분류어), 전부 실패일 때만 502, 피드별 벽시계 상한, 예외 격리
- 합치기: 피드 간 라운드로빈·총 limit 상한·모자란 몫 재분배·피드별 최신순·날짜 없는 항목 순서
- 중복 제거: 같은 텍스트 / 정규화 제목 동일(퍼지 매칭 없음)
- 응답 계약: 기존 키 불변 + sources·fresh 항상 존재, fresh 72시간 경계
- 리다이렉트: 상한(3) 안에서 추종, 초과는 그 피드만 실패

외부 네트워크 없음 — RSS 는 respx, KB 는 mock.
"""
import asyncio
import logging
import re
import time
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx

from app import kb
from app.config import (
    NEWS_KR_RSS_URLS_DEFAULT,
    NEWS_US_RSS_URLS_DEFAULT,
    Settings,
    split_url_list,
)
from app.routes import market_context
from app.routes.market_context import NEWS_FRESH_WINDOW_HOURS, _merge_round_robin, _normalize_title

NEWS_ENV_VARS = (
    "NEWS_KR_RSS_URL", "NEWS_US_RSS_URL", "NEWS_KR_RSS_URLS", "NEWS_US_RSS_URLS",
    "NEWS_FETCH_USER_AGENT", "NEWS_FETCH_MAX_ITEMS",
)
NOW = datetime(2026, 10, 28, 12, 0, 0, tzinfo=timezone.utc)

A = "https://feed-a.test/rss"
B = "https://feed-b.test/rss"
C = "https://feed-c.test/rss"
D = "https://feed-d.test/rss?s=%5EGSPC&region=US"

EXPECTED_US_DEFAULTS = [
    "https://www.cnbc.com/id/100003114/device/rss/rss.html",
    "https://feeds.content.dowjones.io/public/rss/mw_topstories",
    "https://www.bloomberg.com/feeds/markets/news.rss",
    "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EGSPC&region=US&lang=en-US",
]
KR_DEFAULT = "https://www.yna.co.kr/rss/economy.xml"
ERROR_CODE_RE = re.compile(r"^[a-z0-9_]+$")


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    for name in NEWS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(market_context, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(market_context, "_utcnow", lambda: NOW)


@pytest.fixture
def kb_capture(monkeypatch):
    calls: dict = {"upsert": []}

    async def fake_meta(name):
        return {"name": name, "model": "bge-m3", "dim": 4}

    async def fake_upsert(collection, items):
        calls["upsert"].append((collection, items))
        return {"upserted": len(items), "ids": [str(i) for i in range(len(items))]}

    monkeypatch.setattr(kb, "get_collection_meta", fake_meta)
    monkeypatch.setattr(kb, "upsert_items", fake_upsert)
    return calls


def _rfc(dt: datetime) -> str:
    return dt.strftime("%a, %d %b %Y %H:%M:%S GMT")


def _rss(*items) -> str:
    """items: (title, description, pubDate|None)."""
    body = []
    for title, desc, pub in items:
        pub_xml = f"<pubDate>{pub}</pubDate>" if pub is not None else ""
        body.append(f"<item><title>{title}</title><description>{desc}</description>{pub_xml}</item>")
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>t</title>'
            + "".join(body) + "</channel></rss>")


def _feed(prefix: str, n: int) -> str:
    """prefix1(최신) … prefixN(가장 오래됨), 1시간 간격."""
    return _rss(*[(f"{prefix}{i}", f"{prefix} body {i}", _rfc(NOW - timedelta(hours=i)))
                  for i in range(1, n + 1)])


def _post(client, admin_token, market="overseas", limit=20):
    return client.post("/v1/news/fetch", headers={"X-Admin-Token": admin_token},
                       json={"market": market, "limit": limit})


def _titles(kb_capture) -> list[str]:
    assert len(kb_capture["upsert"]) == 1
    return [it["metadata"]["title"] for it in kb_capture["upsert"][0][1]]


# ── 1. 설정 ──

@pytest.mark.parametrize("raw, expected", [
    (f"{A},{B}", [A, B]),
    (f"  {A} ,\t{B}  ", [A, B]),
    (f"{A},,{B},", [A, B]),
    (f"{A},{B},{A}", [A, B]),
    (f"{B},{A},{B},{A}", [B, A]),
    ("", []),
    (" , ,", []),
])
def test_split_url_list(raw, expected):
    assert split_url_list(raw) == expected


def test_defaults():
    s = Settings(_env_file=None)
    assert split_url_list(NEWS_US_RSS_URLS_DEFAULT) == EXPECTED_US_DEFAULTS
    assert s.news_rss_urls("overseas") == EXPECTED_US_DEFAULTS
    assert s.news_rss_urls("domestic") == [KR_DEFAULT] == split_url_list(NEWS_KR_RSS_URLS_DEFAULT)
    assert all(u.startswith("https://") for u in EXPECTED_US_DEFAULTS)


@pytest.mark.parametrize("market, new_var, old_var, default", [
    ("overseas", "NEWS_US_RSS_URLS", "NEWS_US_RSS_URL", EXPECTED_US_DEFAULTS),
    ("domestic", "NEWS_KR_RSS_URLS", "NEWS_KR_RSS_URL", [KR_DEFAULT]),
])
@pytest.mark.parametrize("set_new, set_old, expected_kind", [
    (False, False, "default"),
    (False, True, "old"),
    (True, False, "new"),
    (True, True, "new"),
])
def test_priority_matrix(monkeypatch, market, new_var, old_var, default,
                         set_new, set_old, expected_kind):
    if set_new:
        monkeypatch.setenv(new_var, f"{A}, {B}")
    if set_old:
        monkeypatch.setenv(old_var, C)
    expected = {"default": default, "old": [C], "new": [A, B]}[expected_kind]
    assert Settings(_env_file=None).news_rss_urls(market) == expected


def test_old_default_value_does_not_hide_new_defaults():
    """옛 필드의 코드 기본값(CNBC)은 '명시'가 아니다 → 새 기본 4개가 쓰인다."""
    s = Settings(_env_file=None)
    assert "news_us_rss_url" not in s.model_fields_set
    assert s.news_us_rss_url == EXPECTED_US_DEFAULTS[0]
    assert s.news_rss_urls("overseas") == EXPECTED_US_DEFAULTS


def test_old_explicit_equal_to_default_still_single(monkeypatch):
    """옛 변수를 명시했다면 값이 기본값과 같아도 운영 설정으로 존중한다(그 하나만)."""
    monkeypatch.setenv("NEWS_US_RSS_URL", EXPECTED_US_DEFAULTS[0])
    assert Settings(_env_file=None).news_rss_urls("overseas") == [EXPECTED_US_DEFAULTS[0]]


@pytest.mark.parametrize("blank", ["", "   ", " , ,"])
def test_blank_new_falls_back_to_old_then_default(monkeypatch, blank):
    monkeypatch.setenv("NEWS_US_RSS_URLS", blank)
    assert Settings(_env_file=None).news_rss_urls("overseas") == EXPECTED_US_DEFAULTS
    monkeypatch.setenv("NEWS_US_RSS_URL", C)
    assert Settings(_env_file=None).news_rss_urls("overseas") == [C]


@pytest.mark.parametrize("blank", ["", "   "])
def test_blank_old_is_ignored(monkeypatch, blank):
    monkeypatch.setenv("NEWS_US_RSS_URL", blank)
    assert Settings(_env_file=None).news_rss_urls("overseas") == EXPECTED_US_DEFAULTS


def test_old_with_commas_uses_first_only(monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URL", f"{C},{A}")
    assert Settings(_env_file=None).news_rss_urls("overseas") == [C]


def test_dotenv_file_counts_as_explicit(tmp_path):
    env = tmp_path / ".env"
    env.write_text(f"NEWS_US_RSS_URL={C}\n")
    assert Settings(_env_file=str(env)).news_rss_urls("overseas") == [C]
    env.write_text(f"NEWS_US_RSS_URL={C}\nNEWS_US_RSS_URLS={A},{B}\n")
    assert Settings(_env_file=str(env)).news_rss_urls("overseas") == [A, B]


# ── 2. 라운드로빈·상한·재분배·순서 ──

def test_round_robin_across_feeds(client, admin_token, kb_capture, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B},{C},{D}")
    with respx.mock(assert_all_called=True) as m:
        for url, p in ((A, "a"), (B, "b"), (C, "c"), (D, "d")):
            m.get(url).mock(return_value=httpx.Response(200, text=_feed(p, 5)))
        r = _post(client, admin_token, limit=8)
    assert r.status_code == 200, r.text
    assert _titles(kb_capture) == ["a1", "b1", "c1", "d1", "a2", "b2", "c2", "d2"]
    body = r.json()
    assert body["upserted"] == 8
    assert body["source_url"] == A
    assert body["sources"] == [{"url": u, "items": 5, "fresh": 5} for u in (A, B, C, D)]


def test_total_limit_is_a_cap(client, admin_token, kb_capture, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B}")
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=_feed("a", 30)))
        m.get(B).mock(return_value=httpx.Response(200, text=_feed("b", 30)))
        r = _post(client, admin_token, limit=20)
    assert r.status_code == 200
    titles = _titles(kb_capture)
    assert len(titles) == 20
    assert sum(t.startswith("a") for t in titles) == 10


def test_short_feed_share_is_redistributed(client, admin_token, kb_capture, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B},{C}")
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=_feed("a", 1)))
        m.get(B).mock(return_value=httpx.Response(200, text=_feed("b", 10)))
        m.get(C).mock(return_value=httpx.Response(200, text=_rss()))
        r = _post(client, admin_token, limit=6)
    assert r.status_code == 200
    assert _titles(kb_capture) == ["a1", "b1", "b2", "b3", "b4", "b5"]
    assert r.json()["sources"][2] == {"url": C, "items": 0, "fresh": 0}


def test_per_feed_newest_first_and_undated_last():
    t = lambda h: (NOW - timedelta(hours=h)).isoformat()  # noqa: E731

    def item(title, date=None):
        meta = {"title": title}
        if date:
            meta["date"] = date
        return {"text": f"{title} text", "metadata": meta}

    feed = [item("u1"), item("old", t(10)), item("new", t(1)), item("u2"), item("mid", t(5))]
    assert [i["metadata"]["title"] for i in _merge_round_robin([feed], 10)] == \
        ["new", "mid", "old", "u1", "u2"]


# ── 3. 중복 제거 ──

@pytest.mark.parametrize("raw, expected", [
    ("Stocks &amp; Bonds Rally!", "stocks bonds rally"),
    ("  stocks & bonds   rally ", "stocks bonds rally"),
    ("S&amp;P 500 — hits record…", "s p 500 hits record"),
    ("코스피, 2,600 회복", "코스피 2 600 회복"),
    ("", ""),
])
def test_normalize_title(raw, expected):
    assert _normalize_title(raw) == expected


def test_dedup_exact_text_and_normalized_title(client, admin_token, kb_capture, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B}")
    t0 = _rfc(NOW - timedelta(hours=1))
    t1 = _rfc(NOW - timedelta(hours=2))
    t2 = _rfc(NOW - timedelta(hours=3))
    feed_a = _rss(("Fed holds rates", "same body", t0),
                  ("Stocks &amp;amp; Bonds Rally!", "a version", t1),
                  ("a-only", "x", t2))
    feed_b = _rss(("Fed holds rates", "same body", t0),            # 텍스트 완전 동일
                  ("stocks &amp; bonds   rally", "b version", t1),  # 정규화 제목 동일
                  ("Stocks and bonds rally", "near-dup", t2))       # 비슷하지만 다른 제목 → 유지
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=feed_a))
        m.get(B).mock(return_value=httpx.Response(200, text=feed_b))
        r = _post(client, admin_token, limit=20)
    assert r.status_code == 200
    items = kb_capture["upsert"][0][1]
    titles = [i["metadata"]["title"] for i in items]
    # 1회전: A "Fed…" / B "Fed…"(텍스트 중복) 버림 → B 다음 "stocks & bonds rally" 선택
    # 2회전: A "Stocks &amp; Bonds Rally!"(정규화 제목 중복) 버림 → A "a-only" / B "Stocks and bonds rally"
    assert titles == ["Fed holds rates", "stocks & bonds   rally", "a-only", "Stocks and bonds rally"]
    assert sum(_normalize_title(t) == "stocks bonds rally" for t in titles) == 1
    assert sum(t == "Fed holds rates" for t in titles) == 1
    assert r.json()["sources"] == [{"url": A, "items": 3, "fresh": 3}, {"url": B, "items": 3, "fresh": 3}]


def test_dedup_does_not_consume_slot(client, admin_token, kb_capture, monkeypatch):
    """중복으로 버린 항목 대신 같은 피드의 다음 항목이 그 차례를 채운다."""
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B}")
    t = lambda h: _rfc(NOW - timedelta(hours=h))  # noqa: E731
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=_rss(("dup", "d", t(1)), ("a2", "x", t(2)))))
        m.get(B).mock(return_value=httpx.Response(200, text=_rss(("DUP!", "e", t(1)), ("b2", "y", t(2)))))
        r = _post(client, admin_token, limit=3)
    assert r.status_code == 200
    assert _titles(kb_capture) == ["dup", "b2", "a2"]


def test_empty_titles_are_not_title_deduped():
    items = [{"text": "body one", "metadata": {"title": ""}},
             {"text": "body two", "metadata": {"title": ""}}]
    assert len(_merge_round_robin([items], 10)) == 2


# ── 4. 실패 처리 ──

def test_partial_failure_keeps_other_feeds(client, admin_token, kb_capture, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B},{C},{D}")
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(403, text="Forbidden"))
        m.get(B).mock(side_effect=httpx.ReadTimeout("secret-host read timeout"))
        m.get(C).mock(return_value=httpx.Response(200, text="<rss><channel><item>"))
        m.get(D).mock(return_value=httpx.Response(200, text=_feed("d", 3)))
        r = _post(client, admin_token)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sources"] == [
        {"url": A, "items": 0, "fresh": 0, "error": "http_403"},
        {"url": B, "items": 0, "fresh": 0, "error": "timeout"},
        {"url": C, "items": 0, "fresh": 0, "error": "parse_error"},
        {"url": D, "items": 3, "fresh": 3},
    ]
    assert body["upserted"] == 3
    assert body["source_url"] == A
    assert _titles(kb_capture) == ["d1", "d2", "d3"]
    for s in body["sources"]:
        if "error" in s:
            assert ERROR_CODE_RE.match(s["error"])


@pytest.mark.parametrize("exc, code", [
    (httpx.ConnectError("conn refused to 10.0.0.1"), "network_error"),
    (httpx.ConnectTimeout("t"), "timeout"),
    (httpx.UnsupportedProtocol("ftp"), "invalid_url"),
    (RuntimeError("boom /internal/path"), "error"),
])
def test_error_classification_is_short(client, admin_token, kb_capture, monkeypatch, exc, code):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B}")
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(side_effect=exc)
        m.get(B).mock(return_value=httpx.Response(200, text=_feed("b", 2)))
        r = _post(client, admin_token)
    assert r.status_code == 200, r.text
    assert r.json()["sources"][0] == {"url": A, "items": 0, "fresh": 0, "error": code}
    assert _titles(kb_capture) == ["b1", "b2"]


def test_all_feeds_failed_is_502(client, admin_token, kb_capture, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B},{D}")
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(500))
        m.get(B).mock(side_effect=httpx.ConnectError("x"))
        m.get(D).mock(return_value=httpx.Response(200, text="not xml"))
        r = _post(client, admin_token)
    assert r.status_code == 502
    detail = r.json()["detail"]
    assert "all 3 feeds failed" in detail
    assert "http_500" in detail and "network_error" in detail and "parse_error" in detail
    assert "feed-" not in detail and "%5E" not in detail
    assert kb_capture["upsert"] == []


def test_empty_plus_failed_feed_is_200_with_keys(client, admin_token, kb_capture, monkeypatch):
    """한 피드라도 성공(0건이어도)하면 502 가 아니다 — 빈 응답에도 sources·fresh 가 있다."""
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B}")
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=_rss()))
        m.get(B).mock(return_value=httpx.Response(404))
        r = _post(client, admin_token)
    assert r.status_code == 200
    assert r.json() == {
        "upserted": 0, "skipped": 0, "collection": "news.us_market", "source_url": A,
        "date_unparsed": 0, "fresh": 0,
        "sources": [{"url": A, "items": 0, "fresh": 0}, {"url": B, "items": 0, "fresh": 0, "error": "http_404"}],
        "mode": "ingest", "items": [],
    }
    assert kb_capture["upsert"] == []


def test_feeds_are_fetched_in_parallel_with_wall_clock_cap(client, admin_token, kb_capture,
                                                           monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B},{C},{D}")
    monkeypatch.setattr(market_context, "_FEED_TIMEOUT_SECONDS", 1.0)

    def slow(delay, text):
        async def _handler(request):
            await asyncio.sleep(delay)
            return httpx.Response(200, text=text)
        return _handler

    # 상한으로 취소된 호출은 respx 가 '호출됨'으로 기록하지 않는다 → assert_all_called 끔
    with respx.mock(assert_all_called=False) as m:
        m.get(A).mock(side_effect=slow(0.6, _feed("a", 1)))
        m.get(B).mock(side_effect=slow(0.6, _feed("b", 1)))
        m.get(C).mock(side_effect=slow(0.6, _feed("c", 1)))
        m.get(D).mock(side_effect=slow(5.0, _feed("d", 1)))  # 상한(1초) 초과
        t0 = time.monotonic()
        r = _post(client, admin_token)
        elapsed = time.monotonic() - t0
    assert r.status_code == 200, r.text
    # 병렬이면 약 1.0초(가장 느린 피드의 상한). 순차면 0.6×3+1.0=2.8초, 상한 없으면 5초 이상.
    assert elapsed < 2.0, elapsed
    assert r.json()["sources"][3] == {"url": D, "items": 0, "fresh": 0, "error": "timeout"}
    assert _titles(kb_capture) == ["a1", "b1", "c1"]


# ── 5. 리다이렉트 ──

def test_redirect_is_followed(client, admin_token, kb_capture, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", A)
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(301, headers={"Location": B}))
        m.get(B).mock(return_value=httpx.Response(301, headers={"Location": C}))
        m.get(C).mock(return_value=httpx.Response(200, text=_feed("c", 2)))
        r = _post(client, admin_token)
    assert r.status_code == 200, r.text
    assert r.json()["sources"] == [{"url": A, "items": 2, "fresh": 2}]


@pytest.mark.parametrize("n_redirects, ok", [(3, True), (4, False)])
def test_redirect_cap(client, admin_token, kb_capture, monkeypatch, n_redirects, ok):
    """상한 3: 리다이렉트 3번까지는 따라가고 4번째에서 그 피드만 실패."""
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{D}")
    chain = [A] + [f"https://hop{i}.test/rss" for i in range(n_redirects)]
    with respx.mock(assert_all_called=False) as m:
        for src, dst in zip(chain, chain[1:]):
            m.get(src).mock(return_value=httpx.Response(301, headers={"Location": dst}))
        final = m.get(chain[-1]).mock(return_value=httpx.Response(200, text=_feed("x", 1)))
        m.get(D).mock(return_value=httpx.Response(200, text=_feed("d", 1)))
        r = _post(client, admin_token)
    assert r.status_code == 200, r.text
    if ok:
        assert r.json()["sources"][0] == {"url": A, "items": 1, "fresh": 1}
        assert sorted(_titles(kb_capture)) == ["d1", "x1"]
    else:
        assert final.call_count == 0
        assert r.json()["sources"][0] == {"url": A, "items": 0, "fresh": 0, "error": "too_many_redirects"}
        assert _titles(kb_capture) == ["d1"]


# ── 6. fresh ──

def test_fresh_window_boundary(client, admin_token, kb_capture, monkeypatch):
    assert NEWS_FRESH_WINDOW_HOURS == 72
    monkeypatch.setenv("NEWS_US_RSS_URLS", A)
    edge = NOW - timedelta(hours=72)
    feed = _rss(
        ("future", "f", _rfc(NOW + timedelta(minutes=5))),
        ("recent", "r", _rfc(NOW - timedelta(hours=1))),
        ("edge", "e", _rfc(edge)),                              # 정확히 72시간 → 포함
        ("just-out", "j", _rfc(edge - timedelta(seconds=1))),   # 72시간 + 1초 → 제외
        ("undated", "u", None),
    )
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=feed))
        r = _post(client, admin_token)
    assert r.status_code == 200
    assert r.json()["fresh"] == 3
    assert r.json()["date_unparsed"] == 1


def test_fresh_counts_only_stored_items(client, admin_token, kb_capture, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", A)
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=_feed("a", 10)))  # 전부 72시간 안
        r = _post(client, admin_token, limit=4)
    assert r.status_code == 200
    assert r.json()["fresh"] == 4
    assert r.json()["sources"] == [{"url": A, "items": 10, "fresh": 10}]


# ── 7. 라우트 수준 하위 호환·기본값 ──

def test_route_uses_old_single_var_when_new_absent(client, admin_token, kb_capture, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URL", C)
    with respx.mock(assert_all_called=True, assert_all_mocked=True) as m:
        m.get(C).mock(return_value=httpx.Response(200, text=_feed("c", 2)))
        r = _post(client, admin_token)
    assert r.status_code == 200, r.text
    assert r.json()["source_url"] == C
    assert r.json()["sources"] == [{"url": C, "items": 2, "fresh": 2}]


def test_route_default_overseas_fetches_four_feeds(client, admin_token, kb_capture):
    with respx.mock(assert_all_called=True) as m:
        routes = [m.get(u).mock(return_value=httpx.Response(200, text=_feed(f"f{i}-", 6)))
                  for i, u in enumerate(EXPECTED_US_DEFAULTS)]
        r = _post(client, admin_token, limit=20)
    assert r.status_code == 200, r.text
    assert all(rt.call_count == 1 for rt in routes)
    body = r.json()
    assert body["source_url"] == EXPECTED_US_DEFAULTS[0]
    assert [s["url"] for s in body["sources"]] == EXPECTED_US_DEFAULTS
    assert body["upserted"] == 20
    assert body["fresh"] == 20
    titles = _titles(kb_capture)
    for i in range(4):
        assert sum(t.startswith(f"f{i}-") for t in titles) == 5


def test_route_default_domestic_single_feed(client, admin_token, kb_capture):
    with respx.mock(assert_all_called=True) as m:
        m.get(KR_DEFAULT).mock(return_value=httpx.Response(200, text=_feed("k", 3)))
        r = _post(client, admin_token, market="domestic")
    assert r.status_code == 200, r.text
    assert r.json()["collection"] == "news.kr_market"
    assert r.json()["sources"] == [{"url": KR_DEFAULT, "items": 3, "fresh": 3}]


# ── 8. 피드별 건강 신호 (Reviewer MEDIUM-1): 경고 로그 1줄 + sources[].fresh ──

MC_LOGGER = "app.routes.market_context"


def _feed_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records
            if r.name == MC_LOGGER and r.levelno == logging.WARNING]


def test_feed_health_logs_failed_and_stale_only(client, admin_token, kb_capture, monkeypatch,
                                                caplog):
    secret_a = "https://feed-a.test/private/rss?token=SECRET123&s=%5EGSPC"
    urls = [secret_a, B, C, "https://feed-d.test/rss", "https://feed-e.test/rss",
            "https://feed-f.test/rss?key=SECRET456"]
    monkeypatch.setenv("NEWS_US_RSS_URLS", ",".join(urls))
    stale = _rss(("old1", "o", _rfc(NOW - timedelta(hours=100))),
                 ("old2", "o", _rfc(NOW - timedelta(hours=73))),
                 ("nodate", "n", None))
    caplog.set_level(logging.WARNING, logger=MC_LOGGER)
    with respx.mock(assert_all_called=True) as m:
        m.get(secret_a).mock(return_value=httpx.Response(403, text="Forbidden SECRET-BODY"))
        m.get(B).mock(return_value=httpx.Response(200, text=stale))
        m.get(C).mock(return_value=httpx.Response(200, text=_feed("c", 3)))
        m.get(urls[3]).mock(return_value=httpx.Response(200, text=_rss()))
        m.get(urls[4]).mock(side_effect=RuntimeError("boom /internal/path SECRET789"))
        m.get(urls[5]).mock(side_effect=httpx.ReadTimeout("read timeout on SECRET456 host"))
        r = _post(client, admin_token)
    assert r.status_code == 200, r.text

    assert _feed_lines(caplog) == [
        "news feed failed: market=overseas host=feed-a.test code=http_403",
        "news feed stale: market=overseas host=feed-b.test items=3 fresh_72h=0",
        "news feed stale: market=overseas host=feed-d.test items=0 fresh_72h=0",
        "news feed failed: market=overseas host=feed-e.test code=error exc=RuntimeError",
        "news feed failed: market=overseas host=feed-f.test code=timeout",
    ]
    text = "\n".join(_feed_lines(caplog))
    for leaked in ("SECRET", "token=", "key=", "%5E", "?", "/private", "/rss", "/internal",
                   "https://", "boom", "Forbidden"):
        assert leaked not in text, leaked

    body = r.json()
    assert body["sources"] == [
        {"url": secret_a, "items": 0, "fresh": 0, "error": "http_403"},
        {"url": B, "items": 3, "fresh": 0},
        {"url": C, "items": 3, "fresh": 3},
        {"url": urls[3], "items": 0, "fresh": 0},
        {"url": urls[4], "items": 0, "fresh": 0, "error": "error"},
        {"url": urls[5], "items": 0, "fresh": 0, "error": "timeout"},
    ]
    # 최상위 fresh 는 그대로 '저장되는 항목' 기준(B 의 낡은 기사도 저장되지만 72시간 밖)
    assert body["upserted"] == 6
    assert body["fresh"] == 3


def test_feed_health_no_log_when_all_fresh(client, admin_token, kb_capture, monkeypatch, caplog):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B}")
    caplog.set_level(logging.WARNING, logger=MC_LOGGER)
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=_feed("a", 2)))
        m.get(B).mock(return_value=httpx.Response(200, text=_feed("b", 2)))
        r = _post(client, admin_token)
    assert r.status_code == 200
    assert _feed_lines(caplog) == []
    assert [s["fresh"] for s in r.json()["sources"]] == [2, 2]


def test_feed_health_one_fresh_item_is_not_stale(client, admin_token, kb_capture, monkeypatch,
                                                 caplog):
    """72시간 경계 안 기사가 1건이라도 있으면 정지 경고를 내지 않는다(경계 포함)."""
    monkeypatch.setenv("NEWS_US_RSS_URLS", A)
    caplog.set_level(logging.WARNING, logger=MC_LOGGER)
    feed = _rss(("edge", "e", _rfc(NOW - timedelta(hours=72))),
                ("old", "o", _rfc(NOW - timedelta(hours=200))))
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=feed))
        r = _post(client, admin_token)
    assert r.status_code == 200
    assert _feed_lines(caplog) == []
    assert r.json()["sources"] == [{"url": A, "items": 2, "fresh": 1}]


def test_all_failed_still_logs_each_feed_once(client, admin_token, kb_capture, monkeypatch, caplog):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B}")
    caplog.set_level(logging.WARNING, logger=MC_LOGGER)
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(500))
        m.get(B).mock(return_value=httpx.Response(200, text="not xml"))
        r = _post(client, admin_token)
    assert r.status_code == 502
    assert _feed_lines(caplog) == [
        "news feed failed: market=overseas host=feed-a.test code=http_500",
        "news feed failed: market=overseas host=feed-b.test code=parse_error",
    ]


@pytest.mark.parametrize("url, host", [
    ("https://user:pw@feed.test:8443/a/b?c=d#e", "feed.test"),
    ("not a url", "invalid"),
    ("http://[::1", "invalid"),
])
def test_feed_host_only(url, host):
    assert market_context._feed_host(url) == host


# ── 9. _count_fresh 방어 (Reviewer LOW-4) ──

@pytest.mark.parametrize("date, counted", [
    ("2026-10-28T11:00:00", True),            # 시간대 없음 → UTC 간주
    ("2026-10-25T12:00:00", True),            # 시간대 없음, 정확히 72시간 → 포함
    ("2026-10-25T11:59:59", False),           # 시간대 없음, 72시간 + 1초
    ("2026-10-28T11:00:00+00:00", True),
    ("garbage", False),
    (12345, False),                           # 문자열 아님 → TypeError 를 삼키고 세지 않음
])
def test_count_fresh_defensive(date, counted):
    items = [{"text": "t", "metadata": {"date": date}}]
    assert market_context._count_fresh(items, NOW) == (1 if counted else 0)


# ── 10. 시험 보강 (Reviewer LOW-3) ──

@pytest.mark.parametrize("limit, expected_counts", [(20, [7, 7, 6]), (7, [3, 2, 2]), (2, [1, 1, 0])])
def test_limit_not_multiple_of_live_feeds(client, admin_token, kb_capture, monkeypatch,
                                          limit, expected_counts):
    """피드 하나가 죽어 3개가 남고 limit 이 3의 배수가 아닐 때: 총 ≤ limit, 피드별 몫 편차 ≤ 1."""
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B},{C},{D}")
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=_feed("a", 10)))
        m.get(B).mock(return_value=httpx.Response(403))
        m.get(C).mock(return_value=httpx.Response(200, text=_feed("c", 10)))
        m.get(D).mock(return_value=httpx.Response(200, text=_feed("d", 10)))
        r = _post(client, admin_token, limit=limit)
    assert r.status_code == 200, r.text
    titles = _titles(kb_capture)
    assert len(titles) == limit == r.json()["upserted"]
    counts = [sum(t.startswith(p) for t in titles) for p in ("a", "c", "d")]
    assert counts == expected_counts
    assert max(counts) - min(counts) <= 1


@pytest.mark.parametrize("limit, date_unparsed", [(4, 1), (3, 0), (6, 3)])
def test_date_unparsed_counts_only_stored_items(client, admin_token, kb_capture, monkeypatch,
                                                limit, date_unparsed):
    """date_unparsed 는 저장되는(상한 적용 후) 항목 기준 — 상한으로 잘린 날짜 없는 항목은 세지 않는다."""
    monkeypatch.setenv("NEWS_US_RSS_URLS", A)
    feed = _rss(("u1", "x", None), ("d1", "x", _rfc(NOW - timedelta(hours=1))),
                ("u2", "x", "nonsense"), ("d2", "x", _rfc(NOW - timedelta(hours=2))),
                ("u3", "x", None), ("d3", "x", _rfc(NOW - timedelta(hours=3))))
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=feed))
        r = _post(client, admin_token, limit=limit)
    assert r.status_code == 200
    assert r.json()["date_unparsed"] == date_unparsed
    assert r.json()["sources"] == [{"url": A, "items": 6, "fresh": 3}]


def test_punctuation_only_title_same_body_dedup_by_hash(client, admin_token, kb_capture,
                                                        monkeypatch):
    """정규화 제목이 빈 문자열이면 제목 규칙은 쉬고 텍스트 해시만으로 중복을 거른다."""
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B}")
    t = _rfc(NOW - timedelta(hours=1))
    with respx.mock(assert_all_called=True) as m:
        m.get(A).mock(return_value=httpx.Response(200, text=_rss(("!!!", "same body", t),
                                                                 ("???", "body a", t))))
        m.get(B).mock(return_value=httpx.Response(200, text=_rss(("!!!", "same body", t),
                                                                 ("???", "body b", t))))
        r = _post(client, admin_token)
    assert r.status_code == 200
    texts = sorted(i["text"] for i in kb_capture["upsert"][0][1])
    assert texts == ["!!!. same body", "???. body a", "???. body b"]


def _live_tasks() -> set:
    return {t for t in asyncio.all_tasks() if not t.done()}


async def test_cancel_propagates_and_leaves_no_tasks(monkeypatch, kb_capture):
    """요청이 취소되면 CancelledError 가 그대로 올라오고, 피드 task 가 남지 않으며 저장도 없다."""
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{A},{B}")
    started = asyncio.Event()

    async def hang(request):
        started.set()
        await asyncio.sleep(30)
        return httpx.Response(200, text=_feed("x", 1))

    before = _live_tasks()
    with respx.mock(assert_all_called=False) as m:
        m.get(A).mock(side_effect=hang)
        m.get(B).mock(side_effect=hang)
        task = asyncio.create_task(market_context.fetch_news(
            market_context.NewsFetchRequest(market="overseas"), None))
        await asyncio.wait_for(started.wait(), timeout=5)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    await asyncio.sleep(0)
    assert _live_tasks() - before - {asyncio.current_task()} == set()
    assert kb_capture["upsert"] == []


async def test_fetch_feed_safe_does_not_swallow_cancel(monkeypatch):
    """피드 단위 예외 격리는 Exception 까지만 — 취소(BaseException)는 삼키지 않는다(LOW-5 관련)."""
    started = asyncio.Event()

    async def hang(request):
        started.set()
        await asyncio.sleep(30)
        return httpx.Response(200, text=_rss())

    with respx.mock(assert_all_called=False) as m:
        m.get(A).mock(side_effect=hang)
        async with httpx.AsyncClient() as http:
            task = asyncio.create_task(market_context._fetch_feed_safe(http, A, "overseas"))
            await asyncio.wait_for(started.wait(), timeout=5)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
