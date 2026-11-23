"""/v1/chat 라우트 — 시스템 프롬프트 자동 주입 (Phase 1) + KB RAG 주입 (Phase 3) 검증.

커버리지 Phase 1 (기존 7건):
  1. system 메시지 없을 때 → SYSTEM_PROMPT 자동 prepend (Ollama 호출 인자 검증)
  2. 클라이언트가 system 메시지를 보낸 경우 → 그대로 보존 (덮어쓰기 금지)
  3. 환경변수 CHAT_SYSTEM_PROMPT_INJECTION=false → 인젝션 안 됨
  4. JSON 응답 스키마 (model/message/eval_count/total_duration_ms/kb_used) 유지

커버리지 Phase 3 (신규 5건):
  5. 클라이언트 명시 kb_collections → KB 검색 호출됨, kb_used 반환
  6. 클라이언트 미명시 + auto_augment OFF → KB 미주입 (회귀 보호)
  7. 클라이언트 미명시 + auto_augment ON + default 컬렉션 설정 → 자동 KB 주입
  8. 존재하지 않는 컬렉션 명시 → 분석 차단 안 되고 kb_used 에 error 포함
  9. 토큰 한도 초과 시 컨텍스트 자르기 동작

기존 회귀는 conftest.py 의 공통 픽스처가 보장.
"""
import json
import os

import httpx
import pytest
import respx

from app.prompts.analyst_chat import SYSTEM_PROMPT
from app.routes.chat import (
    _gather_kb_context_for_chat,
    _last_user_content,
    _sanitize_json_tail,
    inject_kb_context,
    inject_system_prompt,
)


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
    # Phase 3: kb_used 필드는 빈 배열로 항상 존재해야 함
    assert "kb_used" in body
    assert body["kb_used"] == []


# ---------- Phase 3: KB RAG 주입 단위 테스트 ----------

def test_inject_kb_context_appends_to_system():
    """inject_kb_context — system 메시지가 있을 때 ## 참고 컨텍스트 append."""
    messages = [
        {"role": "system", "content": "기존 시스템 프롬프트"},
        {"role": "user", "content": "BTC 평가해줘"},
    ]
    kb_text = "[signals.test]\n- BTC 매수 RSI=28 적중"
    result = inject_kb_context(messages, kb_text)
    assert result[0]["role"] == "system"
    assert "## 참고 컨텍스트" in result[0]["content"]
    assert "[signals.test]" in result[0]["content"]
    assert result[1]["role"] == "user"


def test_inject_kb_context_noop_when_empty():
    """inject_kb_context — kb_text 가 빈 문자열이면 messages 그대로 반환."""
    messages = [{"role": "user", "content": "테스트"}]
    result = inject_kb_context(messages, "")
    assert result == messages


def test_last_user_content_returns_last():
    """_last_user_content — 마지막 user 메시지 content 반환."""
    messages = [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "첫 번째"},
        {"role": "assistant", "content": "응답"},
        {"role": "user", "content": "두 번째"},
    ]
    assert _last_user_content(messages) == "두 번째"


def test_last_user_content_empty_when_no_user():
    """_last_user_content — user 메시지 없으면 빈 문자열."""
    messages = [{"role": "system", "content": "sys"}]
    assert _last_user_content(messages) == ""


# ---------- Phase 3: /v1/chat 라우트 통합 테스트 ----------

def test_chat_kb_explicit_collections_calls_search(client, issued_key, respx_mock_embeddings):
    """클라이언트가 kb_collections 명시 → KB 검색 호출됨, kb_used 반환.

    컬렉션이 실제로 없는 경우이므로 kb_used 에 error=not_found 가 포함된다.
    분석(chat) 자체는 정상 200.
    """
    with respx.mock(base_url="http://localhost:11434", assert_all_called=False) as m:
        m.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.1, 0.2, 0.3, 0.4]})
        )
        m.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "message": {"role": "assistant", "content": '{"selectedIndices":[]}'},
                    "eval_count": 10,
                    "total_duration": 100_000_000,
                },
            )
        )
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "model": "llama3",
                "messages": [{"role": "user", "content": "RSI=28 BTC 매수"}],
                "kb_collections": ["signals.test_nonexistent"],
                "kb_top_k": 3,
            },
        )

    assert r.status_code == 200
    body = r.json()
    assert "kb_used" in body
    assert len(body["kb_used"]) == 1
    assert body["kb_used"][0]["collection"] == "signals.test_nonexistent"
    assert body["kb_used"][0].get("error") == "not_found"


def test_chat_no_kb_injection_when_auto_augment_off(client, issued_key):
    """클라이언트 미명시 + CHAT_KB_AUTO_AUGMENT=false(기본) → KB 미주입, kb_used=[] (회귀 보호)."""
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
                "messages": [{"role": "user", "content": "BTC 평가"}],
            },
        )

    assert r.status_code == 200
    body = r.json()
    # KB 미주입이므로 kb_used 빈 배열
    assert body["kb_used"] == []
    # Ollama 에 전달된 messages 에 "## 참고 컨텍스트" 없음
    sent_msgs = captured["body"]["messages"]
    for msg in sent_msgs:
        assert "## 참고 컨텍스트" not in msg.get("content", "")


def test_chat_auto_augment_on_injects_kb(client, issued_key, monkeypatch):
    """CHAT_KB_AUTO_AUGMENT=true + default 컬렉션 설정 → 자동 KB 주입 시도.

    컬렉션이 실제로 없으므로 kb_used 에 error=not_found 가 포함되지만 200 응답.
    """
    from app.config import get_settings

    monkeypatch.setenv("CHAT_KB_AUTO_AUGMENT", "true")
    monkeypatch.setenv("CHAT_KB_DEFAULT_COLLECTIONS", "signals.auto_test")
    get_settings.cache_clear()

    with respx.mock(base_url="http://localhost:11434", assert_all_called=False) as m:
        m.post("/api/embeddings").mock(
            return_value=httpx.Response(200, json={"embedding": [0.1, 0.2, 0.3, 0.4]})
        )
        m.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "message": {"role": "assistant", "content": "ok"},
                    "eval_count": 4,
                    "total_duration": 40_000_000,
                },
            )
        )
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "model": "llama3",
                "messages": [{"role": "user", "content": "자동 augment 테스트"}],
            },
        )

    assert r.status_code == 200
    body = r.json()
    # auto_augment 로 KB 검색 시도됨 (컬렉션 없어서 error=not_found)
    assert len(body["kb_used"]) >= 1
    assert body["kb_used"][0]["collection"] == "signals.auto_test"


@pytest.mark.asyncio
async def test_gather_kb_context_truncates_at_max_chars():
    """토큰 한도 초과 시 컨텍스트 자르기 — max_chars 초과하면 hit 추가 중단."""
    # 이 테스트는 실제 Qdrant 검색 없이 _gather_kb_context_for_chat 직접 테스트.
    # 빈 컬렉션 리스트 → 빈 결과 반환 확인 (LookupError path)
    text, used = await _gather_kb_context_for_chat(
        collections=[],
        query="테스트",
        top_k=3,
        max_chars=100,
        allowed_scopes=["*"],
    )
    assert text == ""
    assert used == []


@pytest.mark.asyncio
async def test_gather_kb_context_max_chars_limits_output(monkeypatch):
    """max_chars=50 일 때 긴 텍스트가 있어도 누적 문자가 한도 이내로 유지됨.

    실제 Qdrant/임베딩 없이 kb.search 를 mock 으로 대체.
    """
    import app.kb as kb_module
    import app.routes.chat as chat_module

    long_text = "A" * 200  # 한 hit 만으로도 200자

    async def _mock_search(collection, query, top_k=5, filter_=None):
        return [
            {"id": "1", "score": 0.9, "text": long_text, "metadata": {}},
            {"id": "2", "score": 0.8, "text": "짧은텍스트", "metadata": {}},
        ]

    async def _mock_get_meta(name):
        return {"name": name, "model": "bge-m3", "dim": 4, "created_at": ""}

    monkeypatch.setattr(kb_module, "search", _mock_search)
    monkeypatch.setattr(kb_module, "get_collection_meta", _mock_get_meta)

    text, used = await _gather_kb_context_for_chat(
        collections=["test_col"],
        query="테스트",
        top_k=3,
        max_chars=50,  # 50자 한도 — long_text(200자) 는 첫 hit 으로 들어가지만 이후 중단
        allowed_scopes=["*"],
    )
    # long_text 가 들어가면 max_chars(50) 초과이지만 첫 hit 은 일단 포함
    # (total_chars=0 에서 시작하면 조건에 따라 첫 hit 포함 여부 확인)
    # 핵심: 두 번째 hit("짧은텍스트") 는 max_chars 초과로 포함되지 않아야 함
    assert "짧은텍스트" not in text
    assert used[0]["collection"] == "test_col"


# ---------- Phase 3.5: _sanitize_json_tail 단위 테스트 ----------

def test_sanitize_normal_json_unchanged():
    """정상 JSON — 꼬리 없음 → 원문 그대로, changed=False."""
    s = '{"a":1}'
    out, changed = _sanitize_json_tail(s)
    assert out == s
    assert changed is False


def test_sanitize_trims_note_tail():
    """JSON 뒤에 'Note: foo' 가 붙은 회귀 케이스 — 닫는 } 이후 절단."""
    s = '{"a":1}\n\nNote: foo'
    out, changed = _sanitize_json_tail(s)
    assert out == '{"a":1}'
    assert changed is True


def test_sanitize_codefence_not_sliced():
    """코드펜스 ```json 으로 시작하면 첫 비공백이 '{' 가 아니라 미슬라이스."""
    s = '```json\n{"a":1}\n```'
    out, changed = _sanitize_json_tail(s)
    assert out == s
    assert changed is False


def test_sanitize_brace_in_string_literal():
    """문자열 리터럴 내부 '}' 는 카운트 제외 — JSON 끝까지 정확히 슬라이스."""
    s = '{"reasoning":"f(x)={x|x>0}"}\n노이즈'
    out, changed = _sanitize_json_tail(s)
    assert out == '{"reasoning":"f(x)={x|x>0}"}'
    assert changed is True


def test_sanitize_escaped_quote_in_string():
    """이스케이프된 따옴표 — 문자열 종료로 오인하지 않음."""
    s = '{"reasoning":"\\"a\\""}\n노이즈'
    out, changed = _sanitize_json_tail(s)
    assert out == '{"reasoning":"\\"a\\""}'
    assert changed is True


def test_sanitize_invalid_json_unchanged():
    """JSON 으로 시작하지 않으면 원문 유지 (changed=False)."""
    s = "not json"
    out, changed = _sanitize_json_tail(s)
    assert out == s
    assert changed is False


def test_sanitize_empty_string():
    """빈 문자열 — 변경 없음."""
    out, changed = _sanitize_json_tail("")
    assert out == ""
    assert changed is False


def test_sanitize_unmatched_brace_unchanged():
    """매칭 실패(닫는 } 부재) — 원문 유지."""
    s = '{"a":1'
    out, changed = _sanitize_json_tail(s)
    assert out == s
    assert changed is False


# ---------- Phase 3.5: /v1/chat 통합 — sanitize 동작 ----------

def test_chat_sanitizes_json_tail_in_response(client, issued_key):
    """ollama 응답 content 가 '{"a":1}\\n\\nNote: foo' 일 때 라우트 응답 content 가 '{"a":1}' 로 절단됨."""
    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        m.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "message": {"role": "assistant", "content": '{"a":1}\n\nNote: foo'},
                    "eval_count": 5,
                    "total_duration": 50_000_000,
                },
            )
        )
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "model": "llama3",
                "messages": [{"role": "user", "content": "JSON 만 응답"}],
            },
        )

    assert r.status_code == 200
    body = r.json()
    assert body["message"]["content"] == '{"a":1}'
    # 응답 스키마 변경 금지 — _sanitized 플래그 노출 금지
    assert "_sanitized" not in body
    assert "_sanitized" not in body["message"]


def test_chat_sanitize_disabled_when_env_off(client, issued_key, monkeypatch):
    """CHAT_SANITIZE_JSON_TAIL=false → sanitize 미작동, 꼬리 보존."""
    from app.config import get_settings

    monkeypatch.setenv("CHAT_SANITIZE_JSON_TAIL", "false")
    get_settings.cache_clear()

    with respx.mock(base_url="http://localhost:11434", assert_all_called=True) as m:
        m.post("/api/chat").mock(
            return_value=httpx.Response(
                200,
                json={
                    "model": "llama3",
                    "message": {"role": "assistant", "content": '{"a":1}\n\nNote: foo'},
                    "eval_count": 5,
                    "total_duration": 50_000_000,
                },
            )
        )
        r = client.post(
            "/v1/chat",
            headers={"X-API-Key": issued_key["key"]},
            json={
                "model": "llama3",
                "messages": [{"role": "user", "content": "JSON 만 응답"}],
            },
        )

    assert r.status_code == 200
    body = r.json()
    # OFF 이므로 원본 보존
    assert body["message"]["content"] == '{"a":1}\n\nNote: foo'


@pytest.mark.parametrize("think", [False, True])
def test_chat_explicit_thinking_mode_forwards_and_reports_without_trace(client, issued_key, think):
    captured = {}

    def respond(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        message = {"role": "assistant", "content": "답변"}
        if think:
            message["thinking"] = "private reasoning"
        return httpx.Response(200, json={
            "model": "gemma4:12b", "message": message, "done": True, "done_reason": "stop",
        })

    with respx.mock(base_url="http://localhost:11434") as mock:
        mock.post("/api/chat").mock(side_effect=respond)
        result = client.post("/v1/chat", headers={"X-API-Key": issued_key["key"]}, json={
            "model": "gemma4:12b", "think": think,
            "messages": [{"role": "system", "content": "챗봇 전용 지침"}, {"role": "user", "content": "질문"}],
        })

    assert result.status_code == 200
    assert captured["think"] is think
    assert captured["messages"][0] == {"role": "system", "content": "챗봇 전용 지침"}
    assert result.json()["thinking_mode"] == {"requested": think, "observed": think, "done_reason": "stop"}
    assert "thinking" not in result.json()["message"]
