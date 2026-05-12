"""Phase D: market-context + news/fetch 라우트 테스트.

fakeredis + in-memory Qdrant (conftest autouse) + respx로 Ollama/RSS mock.
"""
import json

import httpx
import pytest
import respx

SAMPLE_RSS = """\
<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0">
  <channel>
    <title>연합뉴스 경제</title>
    <item>
      <title>삼성전자 2분기 실적 호조</title>
      <description>삼성전자가 반도체 수요 회복으로 2분기 실적이 크게 개선됐다.</description>
      <pubDate>Mon, 11 May 2026 09:00:00 +0900</pubDate>
    </item>
  </channel>
</rss>
"""

FAKE_MC_RESPONSE = {
    "sentiment": "bullish",
    "key_themes": ["반도체", "실적"],
    "risks": ["금리 인상"],
    "summary": "한국 주식 시장은 반도체 업종 호조로 긍정적 흐름을 보이고 있습니다. 다만 금리 인상 리스크가 남아 있습니다.",
}

OLLAMA_CHAT_OK = {
    "model": "llama3",
    "message": {"role": "assistant", "content": json.dumps(FAKE_MC_RESPONSE, ensure_ascii=False)},
    "total_duration": 100_000_000,
}

OLLAMA_BASE = "http://localhost:11434"


# ── 1. POST /v1/market-context 정상 (캐시 miss → Ollama 호출 → 응답 검증) ──

def test_market_context_cache_miss(client, issued_key):
    with respx.mock(base_url=OLLAMA_BASE, assert_all_called=False) as m:
        m.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.1, 0.2, 0.3, 0.4]})
        )
        m.post("/api/chat").mock(return_value=httpx.Response(200, json=OLLAMA_CHAT_OK))

        r = client.post(
            "/v1/market-context",
            headers={"X-API-Key": issued_key["key"]},
            json={"market": "domestic", "force_refresh": False},
        )

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sentiment"] == "bullish"
    assert "반도체" in body["key_themes"]
    assert body["cached"] is False
    assert "generated_at" in body


# ── 2. POST /v1/market-context 캐시 hit (Ollama 호출 없음) ──

def test_market_context_cache_hit(client, issued_key, fake_redis):
    # 캐시를 미리 채워둔다
    cached_data = {
        "sentiment": "neutral",
        "key_themes": ["cached"],
        "risks": [],
        "summary": "캐시된 시장 요약입니다.",
        "cached": False,
        "generated_at": "2026-05-11T00:00:00+00:00",
    }
    import asyncio
    asyncio.get_event_loop().run_until_complete(
        fake_redis.setex("market_context:domestic", 1800, json.dumps(cached_data))
    )

    # Ollama가 호출되면 안 됨 — respx.mock 없이도 OK (실제 호출 시 ConnectionError)
    with respx.mock(base_url=OLLAMA_BASE, assert_all_called=False) as m:
        # chat 미등록 → 호출 시 오류가 발생해야 하지만, 캐시 히트면 호출 안 됨
        r = client.post(
            "/v1/market-context",
            headers={"X-API-Key": issued_key["key"]},
            json={"market": "domestic", "force_refresh": False},
        )

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["cached"] is True
    assert body["sentiment"] == "neutral"
    assert body["key_themes"] == ["cached"]


# ── 3. POST /v1/market-context 인증 없음 → 401 ──

def test_market_context_no_auth(client):
    r = client.post(
        "/v1/market-context",
        json={"market": "domestic"},
    )
    assert r.status_code == 401


# ── 4. POST /v1/market-context force_refresh=True → 캐시 우회 ──

def test_market_context_force_refresh(client, issued_key, fake_redis):
    # 캐시에 오래된 값 저장
    old_data = {
        "sentiment": "bearish",
        "key_themes": ["old"],
        "risks": ["old risk"],
        "summary": "오래된 요약입니다.",
        "cached": False,
        "generated_at": "2026-01-01T00:00:00+00:00",
    }
    import asyncio
    asyncio.get_event_loop().run_until_complete(
        fake_redis.setex("market_context:domestic", 1800, json.dumps(old_data))
    )

    # force_refresh=True 이므로 LLM이 다시 호출돼야 함
    with respx.mock(base_url=OLLAMA_BASE, assert_all_called=False) as m:
        m.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.1, 0.2, 0.3, 0.4]})
        )
        m.post("/api/chat").mock(return_value=httpx.Response(200, json=OLLAMA_CHAT_OK))

        r = client.post(
            "/v1/market-context",
            headers={"X-API-Key": issued_key["key"]},
            json={"market": "domestic", "force_refresh": True},
        )

    assert r.status_code == 200, r.text
    body = r.json()
    # 새 LLM 응답 반영
    assert body["sentiment"] == "bullish"
    assert body["cached"] is False


# ── 5. POST /v1/news/fetch 정상 (admin token, mock RSS) ──

def test_news_fetch_ok(client, admin_token, respx_mock_embeddings):
    kr_rss_url = "https://www.yna.co.kr/rss/economy.xml"

    with respx.mock(assert_all_called=False) as m:
        # Ollama embeddings — respx_mock_embeddings fixture가 이미 처리하지만 별도 mock 사용
        m.get(kr_rss_url).mock(return_value=httpx.Response(200, text=SAMPLE_RSS))

        r = client.post(
            "/v1/news/fetch",
            headers={"X-Admin-Token": admin_token},
            json={"market": "domestic", "limit": 20},
        )

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["collection"] == "news.kr_market"
    assert body["source_url"] == kr_rss_url
    assert body["upserted"] >= 0  # 임베딩 mock 없으면 0일 수 있음


# ── 5b. POST /v1/news/fetch 정상 with embeddings mock ──

def test_news_fetch_upserts_items(client, admin_token, respx_mock_embeddings):
    kr_rss_url = "https://www.yna.co.kr/rss/economy.xml"

    respx_mock_embeddings.get(kr_rss_url).mock(
        return_value=httpx.Response(200, text=SAMPLE_RSS)
    )

    r = client.post(
        "/v1/news/fetch",
        headers={"X-Admin-Token": admin_token},
        json={"market": "domestic", "limit": 20},
    )

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["upserted"] == 1  # SAMPLE_RSS에 item 1개
    assert body["skipped"] == 0
    assert body["collection"] == "news.kr_market"


# ── 6. POST /v1/news/fetch admin token 없음 → 403 ──

def test_news_fetch_no_admin_token(client):
    r = client.post(
        "/v1/news/fetch",
        json={"market": "domestic", "limit": 10},
    )
    assert r.status_code == 403


# ── 7. POST /v1/news/fetch invalid market → 422 ──

def test_news_fetch_invalid_market(client, admin_token):
    r = client.post(
        "/v1/news/fetch",
        headers={"X-Admin-Token": admin_token},
        json={"market": "crypto", "limit": 10},  # crypto는 Literal["domestic","overseas"] 에 없음
    )
    assert r.status_code == 422


# ── 8. Ollama 에러 시 → 502 ──

def test_market_context_ollama_error(client, issued_key):
    with respx.mock(base_url=OLLAMA_BASE, assert_all_called=False) as m:
        m.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.1, 0.2, 0.3, 0.4]})
        )
        # Ollama chat → 500 에러 시뮬레이션
        m.post("/api/chat").mock(return_value=httpx.Response(500, json={"error": "model error"}))

        r = client.post(
            "/v1/market-context",
            headers={"X-API-Key": issued_key["key"]},
            json={"market": "overseas", "force_refresh": True},
        )

    assert r.status_code == 502
