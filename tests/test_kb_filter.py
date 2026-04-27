"""B-7 Phase 1.6 — KB 검색 metadata filter.

지원 형식 (key 는 자동으로 metadata.<key> prefix):
- exact:  {"region": "us"}
- any:    {"region": ["us", "kr"]}
- range:  {"date": {"gte": "2026-04-20"}}  /  {"score": {"gte": 0.5, "lte": 0.9}}
"""


def _setup_collection_with_items(client, admin_token, key, items: list[dict]):
    """signals.test 컬렉션 생성 + items upsert."""
    client.post(
        "/v1/kb/collections",
        headers={"X-Admin-Token": admin_token},
        json={"name": "signals.test"},
    )
    r = client.post(
        "/v1/kb/signals.test/upsert",
        headers={"X-API-Key": key},
        json={"items": items},
    )
    assert r.status_code == 200, r.text


def test_filter_exact_match(client, admin_token, issued_key, respx_mock_embeddings):
    _setup_collection_with_items(client, admin_token, issued_key["key"], [
        {"text": "BTC long", "metadata": {"region": "global", "side": "buy"}},
        {"text": "ETH short", "metadata": {"region": "global", "side": "sell"}},
        {"text": "AAPL earnings", "metadata": {"region": "us", "side": "info"}},
    ])
    headers = {"X-API-Key": issued_key["key"]}

    r = client.post(
        "/v1/kb/signals.test/search",
        headers=headers,
        json={"query": "anything", "top_k": 10, "filter": {"region": "us"}},
    )
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert len(hits) == 1
    assert hits[0]["metadata"]["region"] == "us"


def test_filter_any_of_list(client, admin_token, issued_key, respx_mock_embeddings):
    _setup_collection_with_items(client, admin_token, issued_key["key"], [
        {"text": "a", "metadata": {"region": "macro"}},
        {"text": "b", "metadata": {"region": "us"}},
        {"text": "c", "metadata": {"region": "kr"}},
    ])
    headers = {"X-API-Key": issued_key["key"]}

    r = client.post(
        "/v1/kb/signals.test/search",
        headers=headers,
        json={"query": "x", "top_k": 10, "filter": {"region": ["us", "kr"]}},
    )
    assert r.status_code == 200
    regions = sorted(h["metadata"]["region"] for h in r.json()["hits"])
    assert regions == ["kr", "us"]


def test_filter_range_gte(client, admin_token, issued_key, respx_mock_embeddings):
    _setup_collection_with_items(client, admin_token, issued_key["key"], [
        {"text": "old", "metadata": {"date": "2026-04-10"}},
        {"text": "mid", "metadata": {"date": "2026-04-20"}},
        {"text": "new", "metadata": {"date": "2026-04-26"}},
    ])
    headers = {"X-API-Key": issued_key["key"]}

    r = client.post(
        "/v1/kb/signals.test/search",
        headers=headers,
        json={"query": "x", "top_k": 10, "filter": {"date": {"gte": "2026-04-20"}}},
    )
    assert r.status_code == 200
    dates = sorted(h["metadata"]["date"] for h in r.json()["hits"])
    assert dates == ["2026-04-20", "2026-04-26"]


def test_filter_range_both_bounds(client, admin_token, issued_key, respx_mock_embeddings):
    _setup_collection_with_items(client, admin_token, issued_key["key"], [
        {"text": "low", "metadata": {"score": 0.3}},
        {"text": "mid", "metadata": {"score": 0.6}},
        {"text": "high", "metadata": {"score": 0.9}},
    ])
    headers = {"X-API-Key": issued_key["key"]}

    r = client.post(
        "/v1/kb/signals.test/search",
        headers=headers,
        json={"query": "x", "top_k": 10, "filter": {"score": {"gte": 0.5, "lte": 0.7}}},
    )
    assert r.status_code == 200
    scores = [h["metadata"]["score"] for h in r.json()["hits"]]
    assert scores == [0.6]


def test_filter_combined_keys(client, admin_token, issued_key, respx_mock_embeddings):
    _setup_collection_with_items(client, admin_token, issued_key["key"], [
        {"text": "a", "metadata": {"region": "us", "date": "2026-04-10"}},
        {"text": "b", "metadata": {"region": "us", "date": "2026-04-26"}},
        {"text": "c", "metadata": {"region": "kr", "date": "2026-04-26"}},
    ])
    headers = {"X-API-Key": issued_key["key"]}

    r = client.post(
        "/v1/kb/signals.test/search",
        headers=headers,
        json={
            "query": "x", "top_k": 10,
            "filter": {"region": "us", "date": {"gte": "2026-04-20"}},
        },
    )
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert len(hits) == 1
    assert hits[0]["text"] == "b"


def test_filter_no_match_returns_empty(client, admin_token, issued_key, respx_mock_embeddings):
    _setup_collection_with_items(client, admin_token, issued_key["key"], [
        {"text": "a", "metadata": {"region": "us"}},
    ])
    headers = {"X-API-Key": issued_key["key"]}

    r = client.post(
        "/v1/kb/signals.test/search",
        headers=headers,
        json={"query": "x", "top_k": 10, "filter": {"region": "jp"}},
    )
    assert r.status_code == 200
    assert r.json()["hits"] == []


def test_filter_none_returns_all(client, admin_token, issued_key, respx_mock_embeddings):
    """filter 미지정 → 기존 동작 그대로 (모든 항목 검색 대상)."""
    _setup_collection_with_items(client, admin_token, issued_key["key"], [
        {"text": "a", "metadata": {"region": "us"}},
        {"text": "b", "metadata": {"region": "kr"}},
    ])
    headers = {"X-API-Key": issued_key["key"]}

    r = client.post(
        "/v1/kb/signals.test/search",
        headers=headers,
        json={"query": "x", "top_k": 10},  # filter 없음
    )
    assert r.status_code == 200
    assert len(r.json()["hits"]) == 2


def test_analyze_passes_kb_filter(client, admin_token, issued_key, respx_mock_embeddings):
    """analyze 라우트에 kb_filter 전달 시 KB 검색에 적용된다."""
    import httpx

    _setup_collection_with_items(client, admin_token, issued_key["key"], [
        {"text": "old us", "metadata": {"region": "us", "date": "2026-04-01"}},
        {"text": "new us", "metadata": {"region": "us", "date": "2026-04-26"}},
    ])

    captured = {}

    def _chat_handler(request):
        import json as _json
        captured["body"] = _json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": '{"decision":"skip","confidence":50,"reasoning":"x","warnings":[]}'},
                "total_duration": 1_000_000,
            },
        )

    respx_mock_embeddings.post("/api/chat").mock(side_effect=_chat_handler)

    r = client.post(
        "/v1/analyze/trading-signal",
        headers={"X-API-Key": issued_key["key"]},
        json={
            "symbol": "BTC", "side": "buy", "strategy": "rsi",
            "price": "1", "indicators": "x",
            "kb_collections": ["signals.test"],
            "kb_filter": {"date": {"gte": "2026-04-20"}},
            "kb_top_k": 5,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["kb_used"] == [{"collection": "signals.test", "hit_count": 1}]
    user_msg = captured["body"]["messages"][1]["content"]
    assert "new us" in user_msg
    assert "old us" not in user_msg
