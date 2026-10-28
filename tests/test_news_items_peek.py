"""task-009: 뉴스 기사 메타(items·link·guid·feed_host) + KB 출처 메타 + peek 모드 시험.

검증 범위(task-009 시험 사양 ①~⑨ + 추가):
- ① peek 은 kb 조회·생성·임베딩·upsert 를 한 번도 호출하지 않는다(호출 카운터) + ingest 대조군
- ② items 형식(키 6개 고정)·길이 ≤ limit·mode 값, peek 와 ingest 의 items 동일
- ③ 링크 스킴 필터·512자 경계·링크 안 공백 거부·앞뒤 공백 strip
- ④ guid 300자 경계·제어문자 거부
- ⑤ link/guid 없는 피드 → null, 오류 아님
- ⑥ ingest: 기존 응답 키 7개 불변 + payload 가산 키(값이 있을 때만)
- ⑦ 같은 본문의 포인트 ID 불변(make_point_id) · 링크만 바뀐 재수집도 한 포인트
- ⑧ Leader 결정 2·3·4: isPermaLink 규칙·tag: guid·무효 link 대체·유효 link 우선
- ⑨ 모든 피드 실패 시 두 모드 모두 502(같은 본문)
- 추가: mode 값 검증(422), admin 토큰 없음(403, 두 모드), 로그에 링크·제목·guid 미노출,
  링크 주소로 나가는 HTTP 요청 없음.

외부 네트워크 없음 — RSS 는 respx, Ollama 임베딩은 respx(conftest), Qdrant 는 in-memory.
Reviewer 가 '관찰'로만 둔 입력(user:pw@·:99999 포트·U+200B/U+202E)은 단언하지 않는다.
"""
import logging
from datetime import datetime, timezone

import httpx
import pytest
import respx
from fastapi import HTTPException

from app import kb, ollama_client
from app.config import Settings
from app.routes import market_context
from app.routes.market_context import NewsFetchRequest, _parse_rss

FEED = "https://feed.test/rss?token=SECRETQ"
FEED_HOST = "feed.test"
FEED2 = "https://feed2.test/rss"
COLLECTION = "news.us_market"
ITEM_KEYS = {"guid", "link", "title", "published_at", "pub_date_raw", "feed_host"}
ORIGINAL_KEYS = {"upserted", "skipped", "collection", "source_url", "date_unparsed", "sources", "fresh"}
FIXED_NOW = datetime(2026, 10, 29, 0, 0, 0, tzinfo=timezone.utc)
NEWS_ENV_VARS = (
    "NEWS_KR_RSS_URL", "NEWS_US_RSS_URL", "NEWS_KR_RSS_URLS", "NEWS_US_RSS_URLS",
    "NEWS_FETCH_USER_AGENT", "NEWS_FETCH_MAX_ITEMS",
)


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    for name in NEWS_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NEWS_US_RSS_URLS", FEED)
    monkeypatch.setattr(market_context, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(market_context, "_utcnow", lambda: FIXED_NOW)


# ---------- 픽스처·헬퍼 ----------

@pytest.fixture
def kb_counters(monkeypatch):
    """kb 조회·생성·upsert 와 임베딩 호출 횟수. 실제 구현은 그대로 호출한다(in-memory Qdrant)."""
    counters = {"meta": 0, "create": 0, "upsert": 0, "embed": 0}
    originals = {
        "meta": kb.get_collection_meta,
        "create": kb.create_collection,
        "upsert": kb.upsert_items,
        "embed": ollama_client.embeddings,
    }

    def wrap(name, fn):
        async def counted(*args, **kwargs):
            counters[name] += 1
            return await fn(*args, **kwargs)
        return counted

    monkeypatch.setattr(kb, "get_collection_meta", wrap("meta", originals["meta"]))
    monkeypatch.setattr(kb, "create_collection", wrap("create", originals["create"]))
    monkeypatch.setattr(kb, "upsert_items", wrap("upsert", originals["upsert"]))
    monkeypatch.setattr(ollama_client, "embeddings", wrap("embed", originals["embed"]))
    return counters


def _doc(*items_xml: str) -> str:
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>t</title>'
            + "".join(items_xml) + "</channel></rss>")


def _it(title="제목", desc="본문", pub="Wed, 28 Oct 2026 10:40:17 +0900",
        link=None, guid=None, guid_attr=None) -> str:
    parts = [f"<title>{title}</title>", f"<description>{desc}</description>"]
    if pub is not None:
        parts.append(f"<pubDate>{pub}</pubDate>")
    if link is not None:
        parts.append(f"<link>{link}</link>")
    if guid is not None:
        attr = f' isPermaLink="{guid_attr}"' if guid_attr is not None else ""
        parts.append(f"<guid{attr}>{guid}</guid>")
    return "<item>" + "".join(parts) + "</item>"


def _link_of_len(n: int) -> str:
    base = "https://x.test/"
    return base + "a" * (n - len(base))


async def _fetch(mode="ingest", limit=20, market="overseas"):
    return await market_context.fetch_news(
        NewsFetchRequest(market=market, limit=limit, mode=mode), None
    )


def _route_feed(router, xml: str):
    return router.get(FEED).mock(return_value=httpx.Response(200, text=xml))


def _post(client, token, body):
    return client.post("/v1/news/fetch", headers={"X-Admin-Token": token}, json=body)


def _meta(xml: str) -> dict:
    return _parse_rss(xml, "overseas", 20)[0]["metadata"]


# ---------- ① peek 은 KB 를 건드리지 않는다 ----------

async def test_peek_touches_nothing_and_ingest_control_does(
        kb_counters, respx_mock_embeddings, qdrant_inmemory):
    xml = _doc(_it("제목1", "본문1", link="https://x.test/a", guid="g1"),
               _it("제목2", "본문2", link="https://x.test/b", guid="g2"))
    _route_feed(respx_mock_embeddings, xml)
    cols_before = [c.name for c in (await qdrant_inmemory.get_collections()).collections]

    peek = await _fetch("peek")
    assert peek["mode"] == "peek"
    assert peek["upserted"] == 0 and peek["skipped"] == 0
    assert len(peek["items"]) == 2
    assert kb_counters == {"meta": 0, "create": 0, "upsert": 0, "embed": 0}, kb_counters
    assert [c for c in respx_mock_embeddings.calls if "/api/embeddings" in str(c.request.url)] == []
    assert [c.name for c in (await qdrant_inmemory.get_collections()).collections] == cols_before == []

    # 대조군: 같은 피드를 ingest 하면 호출이 실제로 일어난다(카운터가 살아 있다는 증거)
    ingest = await _fetch("ingest")
    assert ingest["upserted"] == 2
    assert kb_counters["create"] == 1 and kb_counters["upsert"] == 1
    assert kb_counters["meta"] >= 1 and kb_counters["embed"] >= 2
    assert peek["items"] == ingest["items"]


# ---------- ② items 형식·길이·mode ----------

async def test_items_shape_limit_and_title_cap():
    xml = _doc(*[_it(f"기사{i}", "본문", pub=f"Wed, {20 + i} Oct 2026 10:00:00 GMT",
                     link=f"https://x.test/{i}") for i in range(1, 6)])
    with respx.mock(assert_all_mocked=True, assert_all_called=True) as m:
        _route_feed(m, xml)
        body = await _fetch("peek", limit=2)
    assert body["mode"] == "peek"
    assert len(body["items"]) == 2
    for it in body["items"]:
        assert set(it) == ITEM_KEYS
        assert it["feed_host"] == FEED_HOST
    assert "SECRETQ" not in str(body["items"])

    long_title = "가" * 450
    with respx.mock(assert_all_mocked=True) as m:
        _route_feed(m, _doc(_it(long_title, "본문", link="https://x.test/long")))
        body2 = await _fetch("peek")
    assert len(body2["items"][0]["title"]) == 400


# ---------- ③ 링크 스킴·길이·공백 ----------

BAD_LINKS = [
    "javascript:alert(1)", "JaVaScRiPt:alert(1)", "data:text/html,hi", "file:///etc/passwd",
    "ftp://x.test/a", "mailto:a@x.test", "/relative/path", "x.test/no-scheme",
    "//x.test/proto-relative", "https://", "https:///nohost",
]


@pytest.mark.parametrize("link", BAD_LINKS)
def test_non_http_or_schemeless_link_is_dropped(link):
    assert "source_url" not in _meta(_doc(_it(link=link)))


def test_link_length_boundary_512_passes_513_dropped():
    ok, too_long = _link_of_len(512), _link_of_len(513)
    assert len(ok) == 512 and len(too_long) == 513
    assert _meta(_doc(_it(link=ok)))["source_url"] == ok
    assert "source_url" not in _meta(_doc(_it(link=too_long)))


@pytest.mark.parametrize("inner", [" ", "\t", " ", "　"])
def test_whitespace_inside_link_is_dropped(inner):
    assert "source_url" not in _meta(_doc(_it(link=f"https://x.test/a{inner}b")))


def test_surrounding_whitespace_is_stripped_before_check():
    assert _meta(_doc(_it(link="   https://x.test/a   ")))["source_url"] == "https://x.test/a"


# ---------- ④ guid 길이·제어문자 ----------

def test_guid_length_boundary_300_passes_301_dropped():
    assert _meta(_doc(_it(guid="g" * 300)))["guid"] == "g" * 300
    assert "guid" not in _meta(_doc(_it(guid="g" * 301)))


@pytest.mark.parametrize("ctrl", ["\t", "\x7f", "\x85"])
def test_guid_with_control_char_is_dropped(ctrl):
    assert "guid" not in _meta(_doc(_it(guid=f"g{ctrl}x")))


# ---------- ⑤ link/guid 없음 → null, 오류 아님 ----------

async def test_feed_without_link_or_guid_is_200_with_nulls():
    xml = _doc(_it("제목only", "본문", pub="Wed, 28 Oct 2026 10:40:17 +0900"))
    with respx.mock(assert_all_mocked=True) as m:
        _route_feed(m, xml)
        body = await _fetch("peek")
    assert body["items"][0]["link"] is None and body["items"][0]["guid"] is None
    assert body["items"][0]["title"] == "제목only"
    assert body["items"][0]["feed_host"] == FEED_HOST


# ---------- ⑥ ingest: 기존 키 불변 + payload 가산 ----------

async def test_ingest_keeps_original_keys_and_adds_source_meta(respx_mock_embeddings, monkeypatch):
    recorded = []
    real_upsert = kb.upsert_items

    async def recording_upsert(collection, items):
        recorded.append((collection, items))
        return await real_upsert(collection, items)

    monkeypatch.setattr(kb, "upsert_items", recording_upsert)
    xml = _doc(
        _it("제목1", "본문1", pub="Wed, 28 Oct 2026 10:40:17 +0900",
            link="https://x.test/a", guid="g1"),
        _it("제목2", "본문2", pub="Wed, 21 Oct 2026 00:00:00 GMT"),  # 링크·guid 없음, 72시간 밖
    )
    _route_feed(respx_mock_embeddings, xml)
    body = await _fetch("ingest")

    assert set(body) == ORIGINAL_KEYS | {"mode", "items"}
    assert body["upserted"] == 2 and body["skipped"] == 0
    assert body["collection"] == COLLECTION and body["source_url"] == FEED
    assert body["date_unparsed"] == 0
    assert body["sources"] == [{"url": FEED, "items": 2, "fresh": 1}]
    assert body["fresh"] == 1 and body["mode"] == "ingest"

    _, stored = recorded[0]
    first, second = stored[0]["metadata"], stored[1]["metadata"]
    assert first["source_url"] == "https://x.test/a"
    assert first["guid"] == "g1" and first["feed_host"] == FEED_HOST
    assert first["source"] == "overseas" and first["market"] == "overseas"
    assert first["title"] == "제목1" and first["date"] == "2026-10-28T01:40:17+00:00"
    assert first["pub_date_raw"] == "Wed, 28 Oct 2026 10:40:17 +0900"
    # 값이 없으면 키 자체를 두지 않는다
    assert "source_url" not in second and "guid" not in second
    assert second["feed_host"] == FEED_HOST

    assert body["items"][0] == {
        "guid": "g1", "link": "https://x.test/a", "title": "제목1",
        "published_at": "2026-10-28T01:40:17+00:00",
        "pub_date_raw": "Wed, 28 Oct 2026 10:40:17 +0900", "feed_host": FEED_HOST,
    }


# ---------- ⑦ 포인트 ID 불변 ----------

async def test_point_id_is_body_hash_and_relink_keeps_one_point(
        respx_mock_embeddings, qdrant_inmemory, monkeypatch):
    ids_seen = []
    real_upsert = kb.upsert_items

    async def recording_upsert(collection, items):
        result = await real_upsert(collection, items)
        ids_seen.append(result["ids"])
        return result

    monkeypatch.setattr(kb, "upsert_items", recording_upsert)

    first = _doc(_it("제목A", "본문A", link="https://x.test/one", guid="gA"))
    # 같은 본문, 링크·guid 만 다른 재수집
    second = _doc(_it("제목A", "본문A", link="https://x.test/two", guid="gB"))
    respx_mock_embeddings.get(FEED).mock(side_effect=[
        httpx.Response(200, text=first), httpx.Response(200, text=second)])
    await _fetch("ingest")
    await _fetch("ingest")

    expected_id = kb.make_point_id("제목A. 본문A")
    assert ids_seen == [[expected_id], [expected_id]]
    count = (await qdrant_inmemory.count(COLLECTION, exact=True)).count
    assert count == 1


# ---------- ⑧ Leader 결정 2·3·4: guid 대체·tag: guid·link 우선 ----------

def test_guid_without_is_permalink_attr_replaces_missing_link():
    m = _meta(_doc(_it(guid="https://x.test/g1")))
    assert m["source_url"] == "https://x.test/g1" and m["guid"] == "https://x.test/g1"


def test_guid_is_permalink_true_replaces_missing_link():
    assert _meta(_doc(_it(guid="https://x.test/g2", guid_attr="true")))["source_url"] == "https://x.test/g2"


def test_guid_is_permalink_false_does_not_replace_link():
    m = _meta(_doc(_it(guid="https://x.test/g3", guid_attr="false")))
    assert "source_url" not in m
    assert m["guid"] == "https://x.test/g3"


def test_tag_guid_gives_no_link_but_guid_is_kept():
    m = _meta(_doc(_it(guid="tag:x.test,2026:1")))
    assert "source_url" not in m
    assert m["guid"] == "tag:x.test,2026:1"


def test_invalid_link_falls_back_to_permalink_guid():
    m = _meta(_doc(_it(link="javascript:alert(1)", guid="https://x.test/g4")))
    assert m["source_url"] == "https://x.test/g4"


def test_valid_link_wins_over_guid():
    m = _meta(_doc(_it(link="https://x.test/link", guid="https://x.test/guid")))
    assert m["source_url"] == "https://x.test/link"
    assert m["guid"] == "https://x.test/guid"


# ---------- ⑨ 모든 피드 실패 → 두 모드 모두 502 (같은 본문) ----------

def test_all_feeds_failed_is_502_in_both_modes(client, admin_token, monkeypatch):
    monkeypatch.setenv("NEWS_US_RSS_URLS", f"{FEED},{FEED2}")
    details = {}
    for mode in ("ingest", "peek"):
        with respx.mock(assert_all_called=True) as m:
            m.get(FEED).mock(return_value=httpx.Response(500))
            m.get(FEED2).mock(return_value=httpx.Response(500))
            r = _post(client, admin_token, {"market": "overseas", "mode": mode})
        assert r.status_code == 502, r.text
        details[mode] = r.json()["detail"]
    assert details["ingest"] == details["peek"]
    assert "SECRETQ" not in details["ingest"]


# ---------- 추가: mode 값·인증 ----------

@pytest.mark.parametrize("mode", ["PEEK", None])
def test_invalid_mode_is_422(client, admin_token, mode):
    r = _post(client, admin_token, {"market": "overseas", "mode": mode})
    assert r.status_code == 422


@pytest.mark.parametrize("mode", ["ingest", "peek"])
def test_missing_admin_token_is_403_in_both_modes(client, mode):
    r = client.post("/v1/news/fetch", json={"market": "overseas", "mode": mode})
    assert r.status_code == 403


# ---------- 추가: 로그에 링크·제목·guid 미노출, 링크로 요청 없음 ----------

@pytest.mark.parametrize("mode", ["peek", "ingest"])
def test_logs_do_not_expose_link_title_or_guid(client, admin_token, respx_mock_embeddings,
                                               caplog, mode):
    caplog.set_level(logging.DEBUG)
    # 오래된 발행일 → 피드가 stale 로 판정돼 로그 줄이 실제로 찍힌다(무의미한 통과 방지)
    xml = _doc(_it("SECRETTITLEMARK", "본문", pub="Mon, 01 Jan 2024 00:00:00 GMT",
                   link="https://secret-link.test/SECRETLINKMARK", guid="SECRETGUIDMARK"))
    _route_feed(respx_mock_embeddings, xml)
    r = _post(client, admin_token, {"market": "overseas", "mode": mode})
    assert r.status_code == 200, r.text
    assert "news feed stale" in caplog.text
    for marker in ("SECRETTITLEMARK", "SECRETLINKMARK", "SECRETGUIDMARK", "secret-link.test"):
        assert marker not in caplog.text


@pytest.mark.parametrize("mode", ["peek", "ingest"])
def test_link_is_never_requested(client, admin_token, respx_mock_embeddings, mode):
    xml = _doc(_it("제목", "본문", link="https://169.254.169.254/latest", guid="http://10.0.0.5/x"))
    _route_feed(respx_mock_embeddings, xml)
    link_route = respx_mock_embeddings.get("https://169.254.169.254/latest").mock(
        return_value=httpx.Response(200))
    r = _post(client, admin_token, {"market": "overseas", "mode": mode})
    assert r.status_code == 200, r.text
    assert link_route.call_count == 0
    # 임베딩 주소(localhost)를 제외하면 외부 요청은 피드 주소 하나뿐이다
    external = [c.request.url.host for c in respx_mock_embeddings.calls
                if c.request.url.host != "localhost"]
    assert external == ["feed.test"]
    assert r.json()["items"][0]["link"] == "https://169.254.169.254/latest"
