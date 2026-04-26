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
