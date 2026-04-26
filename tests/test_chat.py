"""/v1/chat 라우트 — 시스템 프롬프트 자동 주입 검증 (Phase 1).

커버리지:
  1. system 메시지 없을 때 → SYSTEM_PROMPT 자동 prepend (Ollama 호출 인자 검증)
  2. 클라이언트가 system 메시지를 보낸 경우 → 그대로 보존 (덮어쓰기 금지)
  3. 환경변수 CHAT_SYSTEM_PROMPT_INJECTION=false → 인젝션 안 됨
  4. JSON 응답 스키마 (model/message/eval_count/total_duration_ms) 유지

기존 42건 회귀는 conftest.py 의 공통 픽스처가 보장.
"""
import json
import os

import httpx
import pytest
import respx

from app.prompts.analyst_chat import SYSTEM_PROMPT
from app.routes.chat import inject_system_prompt


# ---------- inject_system_prompt 단위 테스트 ----------

def test_inject_prepends_when_no_system():
    """messages 가 user 메시지만 있을 때 SYSTEM_PROMPT 를 첫 번째로 prepend."""
    messages = [{"role": "user", "content": "BTC 매수 여부 평가해줘"}]
    result = inject_system_prompt(messages)
    assert result[0]["role"] == "system"
    assert result[0]["content"] == SYSTEM_PROMPT
    assert result[1] == messages[0]


def test_inject_prepends_when_empty():
    """messages 가 빈 리스트면 system 메시지만 반환."""
    result = inject_system_prompt([])
    assert len(result) == 1
    assert result[0]["role"] == "system"
    assert result[0]["content"] == SYSTEM_PROMPT


def test_inject_passthrough_when_system_exists():
    """클라이언트가 보낸 system 메시지가 이미 있으면 그대로 통과 (덮어쓰기 금지)."""
    client_system = "나는 클라이언트가 지정한 시스템 프롬프트"
    messages = [
        {"role": "system", "content": client_system},
        {"role": "user", "content": "분석해줘"},
    ]
    result = inject_system_prompt(messages)
    assert result[0]["content"] == client_system
    assert len(result) == 2


# ---------- /v1/chat 라우트 통합 테스트 ----------

def test_chat_injects_system_prompt_when_no_system(client, issued_key):
    """user 메시지만 보낼 때 Ollama 로 전달되는 messages[0] 이 SYSTEM_PROMPT 여야 함."""
    captured: dict = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": '{"selectedIndices":[0]}'},
                "eval_count": 10,
                "total_duration": 200_000_000,
            },
        )

    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        m.post("/api/chat").mock(side_effect=_handler)
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "model": "llama3",
                "messages": [{"role": "user", "content": "BTC RSI=28 매수 평가"}],
                "options": {"temperature": 0.3},
            },
        )

    assert r.status_code == 200
    sent_messages = captured["body"]["messages"]
    assert sent_messages[0]["role"] == "system"
    assert sent_messages[0]["content"] == SYSTEM_PROMPT
    assert sent_messages[1]["role"] == "user"


def test_chat_preserves_client_system_message(client, issued_key):
    """클라이언트가 system 메시지를 직접 보내면 SYSTEM_PROMPT 로 덮어쓰지 않음."""
    client_system = "클라이언트 지정 시스템"
    captured: dict = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": "ok"},
                "eval_count": 5,
                "total_duration": 50_000_000,
            },
        )

    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        m.post("/api/chat").mock(side_effect=_handler)
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "model": "llama3",
                "messages": [
                    {"role": "system", "content": client_system},
                    {"role": "user", "content": "분석해줘"},
                ],
            },
        )

    assert r.status_code == 200
    sent_messages = captured["body"]["messages"]
    assert sent_messages[0]["content"] == client_system
    assert len(sent_messages) == 2


def test_chat_no_injection_when_env_off(client, issued_key, monkeypatch):
    """CHAT_SYSTEM_PROMPT_INJECTION=false 일 때 SYSTEM_PROMPT 주입 안 됨."""
    from app.config import get_settings

    monkeypatch.setenv("CHAT_SYSTEM_PROMPT_INJECTION", "false")
    get_settings.cache_clear()

    captured: dict = {}

    def _handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "llama3",
                "message": {"role": "assistant", "content": "ok"},
                "eval_count": 3,
                "total_duration": 30_000_000,
            },
        )

    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        m.post("/api/chat").mock(side_effect=_handler)
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "model": "llama3",
                "messages": [{"role": "user", "content": "분석해줘"}],
            },
        )

    assert r.status_code == 200
    sent_messages = captured["body"]["messages"]
    # 주입 OFF → messages[0] 은 user 메시지 그대로
    assert sent_messages[0]["role"] == "user"


def test_chat_response_schema(client, issued_key):
    """응답 스키마: model / message / eval_count / total_duration_ms 필드 보존."""
    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        m.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "message": {"role": "assistant", "content": "ok"},
                    "eval_count": 7,
                    "total_duration": 123_000_000,
                },
            )
        )
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "model": "llama3",
                "messages": [{"role": "user", "content": "테스트"}],
            },
        )

    assert r.status_code == 200
    body = r.json()
    assert body["model"] == "llama3"
    assert body["message"] == {"role": "assistant", "content": "ok"}
    assert body["eval_count"] == 7
    assert body["total_duration_ms"] == 123
