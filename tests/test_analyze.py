"""Analyze 라우트 — _extract_json 단위 + 통합 (respx로 ollama mock).

prompt-engineer가 추후 작성할 회귀 테스트(`tests/test_prompts/`)와 별개. 본 파일은
**라우트 단의 JSON 후처리·에러 처리** 검증.
"""
import httpx
import pytest
import respx
from fastapi import HTTPException

from app.routes.analyze import _extract_json


# ---------- _extract_json 단위 ----------

def test_extract_json_pure():
    out = _extract_json('{"decision": "execute", "confidence": 80}')
    assert out == {"decision": "execute", "confidence": 80}


def test_extract_json_with_prefix():
    """LLM이 'Here is the result: { ... }' 형태로 출력해도 첫 JSON 객체 추출."""
    out = _extract_json('다음은 결과입니다: {"a": 1, "b": [1, 2]}')
    assert out == {"a": 1, "b": [1, 2]}


def test_extract_json_with_code_fence():
    out = _extract_json('```json\n{"x": "y"}\n```')
    assert out == {"x": "y"}


def test_extract_json_empty_raises_502():
    with pytest.raises(HTTPException) as exc:
        _extract_json("")
    assert exc.value.status_code == 502


def test_extract_json_invalid_raises_502():
    with pytest.raises(HTTPException) as exc:
        _extract_json("not json at all")
    assert exc.value.status_code == 502


# ---------- 강화된 sanitization (실측 llama3 실패 패턴) ----------

def test_extract_json_strips_literal_ellipsis():
    """llama3가 '..., ...' 또는 '[ ..., ... ]' 같은 literal 생략부호를 출력하는 케이스."""
    out = _extract_json('{"items": [{"id": 1}, ...], "total": 5}')
    assert out == {"items": [{"id": 1}], "total": 5}


def test_extract_json_strips_trailing_comma():
    out = _extract_json('{"a": 1, "b": 2,}')
    assert out == {"a": 1, "b": 2}


def test_extract_json_strips_line_comments():
    out = _extract_json('{"a": 1, // 주석\n  "b": 2}')
    assert out == {"a": 1, "b": 2}


def test_extract_json_balanced_brace_extraction():
    """LLM이 JSON 뒤에 추가 텍스트(또 다른 JSON, 또는 free text)를 붙이는 케이스."""
    out = _extract_json('{"x": 1, "y": {"z": 2}} 그리고 추가 설명: {"이건": "무시되어야 함"}')
    assert out == {"x": 1, "y": {"z": 2}}


def test_extract_json_truncated_response_via_raw_decode():
    """응답이 중간에 잘렸을 때 prefix만이라도 valid JSON이면 decode."""
    # `{"a": 1, "b": 2}` 까지가 valid이고 그 뒤에 `"c"` 가 잘려서 도달
    out = _extract_json('{"a": 1, "b": 2}\n{"c": 3, "d":')
    assert out == {"a": 1, "b": 2}


def test_extract_json_code_fence_with_extra_text():
    out = _extract_json('알겠습니다.\n```json\n{"decision": "skip"}\n```\n이상입니다.')
    assert out == {"decision": "skip"}


# ---------- 통합 (라우트 + ollama mock) ----------

def test_trading_signal_route_returns_decision(client, issued_key):
    """/v1/analyze/trading-signal — Ollama 응답 mock → JSON 파싱 → decision 반환."""
    fake_decision = {
        "decision": "execute",
        "confidence": 75,
        "reasoning": "추세 확인",
        "warnings": [],
    }
    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        m.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "message": {"role": "assistant", "content": str(fake_decision).replace("'", '"')},
                    "total_duration": 200_000_000,
                },
            )
        )
        r = client.post(
            "/v1/analyze/trading-signal",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "symbol": "BTC", "side": "buy", "strategy": "rsi-divergence",
                "price": "50000", "indicators": "RSI=30", "context": "",
            },
        )
    assert r.status_code == 200
    body = r.json()
    assert body["decision"] == fake_decision
    assert body["model"] == "llama3"
    assert body["duration_ms"] == 200


def test_trading_signal_non_json_returns_502(client, issued_key):
    """LLM이 JSON을 못 뱉으면 라우트가 502로 변환."""
    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        m.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "message": {"role": "assistant", "content": "I cannot answer"},
                    "total_duration": 0,
                },
            )
        )
        r = client.post(
            "/v1/analyze/trading-signal",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "symbol": "BTC", "side": "buy", "strategy": "rsi",
                "price": "1", "indicators": "x",
            },
        )
    assert r.status_code == 502
    assert "non-JSON" in r.json()["detail"]


def test_news_sentiment_route_returns_result(client, issued_key):
    fake = {"sentiment": "bullish", "score": 0.7, "key_points": ["호재"]}
    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        m.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "message": {"role": "assistant", "content": str(fake).replace("'", '"')},
                    "total_duration": 50_000_000,
                },
            )
        )
        r = client.post(
            "/v1/analyze/news-sentiment",
            headers={"X-API-Key": issued_key["key"]},
            json={"title": "BTC ETF 승인", "body": "...", "source": "Reuters"},
        )
    assert r.status_code == 200
    body = r.json()
    assert body["result"] == fake
    assert body["duration_ms"] == 50


# ---------- B-7 Phase 2 — KB 자동 주입 ----------

def _create_signals_kb(client, admin_token):
    return client.post(
        "/v1/kb/collections",
        headers={"X-Admin-Token": admin_token},
        json={"name": "signals.test"},
    )


def test_trading_signal_without_kb_uses_no_block(client, issued_key, respx_mock_embeddings):
    """kb_collections 미지정 → 프롬프트에 KB 블록 없음 + kb_used=[]."""
    captured: dict = {}

    def _chat_handler(request: httpx.Request) -> httpx.Response:
        import json as _json
        captured["body"] = _json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": '{"decision":"skip","confidence":50,"reasoning":"no kb","warnings":[]}'},
                "total_duration": 10_000_000,
            },
        )

    respx_mock_embeddings.post("/api/chat").mock(side_effect=_chat_handler)

    r = client.post(
        "/v1/analyze/trading-signal",
        headers={"X-API-Key": issued_key["key"]},
        json={
            "symbol": "BTC", "side": "buy", "strategy": "rsi",
            "price": "50000", "indicators": "RSI=30",
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kb_used"] == []
    user_msg = captured["body"]["messages"][1]["content"]
    assert "참고 지식" not in user_msg


def test_trading_signal_with_kb_injects_context(client, admin_token, issued_key, respx_mock_embeddings):
    """kb_collections 지정 → upsert된 항목이 prompt 에 주입되고 kb_used 채워짐."""
    _create_signals_kb(client, admin_token)
    headers = {"X-API-Key": issued_key["key"]}
    client.post(
        "/v1/kb/signals.test/upsert",
        headers=headers,
        json={"items": [
            {"text": "BTC 매수 RSI=30, 결과 +2%", "metadata": {"symbol": "BTC"}},
        ]},
    )

    captured: dict = {}

    def _chat_handler(request: httpx.Request) -> httpx.Response:
        import json as _json
        captured["body"] = _json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": '{"decision":"execute","confidence":80,"reasoning":"kb 적중","warnings":[]}'},
                "total_duration": 20_000_000,
            },
        )

    respx_mock_embeddings.post("/api/chat").mock(side_effect=_chat_handler)

    r = client.post(
        "/v1/analyze/trading-signal",
        headers=headers,
        json={
            "symbol": "BTC", "side": "buy", "strategy": "rsi",
            "price": "50000", "indicators": "RSI=30",
            "kb_collections": ["signals.test"], "kb_top_k": 3,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["kb_used"] == [{"collection": "signals.test", "hit_count": 1}]
    user_msg = captured["body"]["messages"][1]["content"]
    assert "참고 지식" in user_msg
    assert "[signals.test]" in user_msg
    assert "BTC 매수 RSI=30" in user_msg


def test_kb_unknown_collection_does_not_break(client, issued_key, respx_mock_embeddings):
    """존재하지 않는 컬렉션 지정해도 분석은 진행 + kb_used에 error 표시."""
    respx_mock_embeddings.post("/api/chat").mock(
        return_value=httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": '{"decision":"skip","confidence":40,"reasoning":"no data","warnings":[]}'},
                "total_duration": 5_000_000,
            },
        )
    )

    r = client.post(
        "/v1/analyze/trading-signal",
        headers={"X-API-Key": issued_key["key"]},
        json={
            "symbol": "BTC", "side": "buy", "strategy": "rsi",
            "price": "1", "indicators": "x",
            "kb_collections": ["does-not-exist"],
        },
    )
    assert r.status_code == 200
    assert r.json()["kb_used"] == [
        {"collection": "does-not-exist", "hit_count": 0, "error": "not_found"}
    ]


def test_news_sentiment_with_kb(client, admin_token, issued_key, respx_mock_embeddings):
    _create_signals_kb(client, admin_token)
    headers = {"X-API-Key": issued_key["key"]}
    client.post(
        "/v1/kb/signals.test/upsert",
        headers=headers,
        json={"items": [{"text": "비트코인 ETF 승인 사례 — 단기 호재"}]},
    )

    captured: dict = {}

    def _chat_handler(request: httpx.Request) -> httpx.Response:
        import json as _json
        captured["body"] = _json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": '{"sentiment":"bullish","score":0.7,"key_points":["ETF 승인"]}'},
                "total_duration": 15_000_000,
            },
        )

    respx_mock_embeddings.post("/api/chat").mock(side_effect=_chat_handler)

    r = client.post(
        "/v1/analyze/news-sentiment",
        headers=headers,
        json={
            "title": "BTC ETF 승인", "body": "내용 생략", "source": "Reuters",
            "kb_collections": ["signals.test"],
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["kb_used"] == [{"collection": "signals.test", "hit_count": 1}]
    user_msg = captured["body"]["messages"][1]["content"]
    assert "참고 지식" in user_msg
