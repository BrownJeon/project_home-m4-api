"""trading_signal 프롬프트 회귀 — output_schema sanity + 정상/위반 케이스.

prompt-engineer 영역. SYSTEM 프롬프트 변경 시 본 테스트가 회귀를 잡아냄.
"""
import pytest
from jsonschema import Draft7Validator, ValidationError, validate

from app.prompts.trading_signal import SYSTEM, build_messages, output_schema


# ---------- 1. Schema sanity ----------

def test_schema_is_valid_draft7():
    """output_schema 자체가 valid JSON Schema 인지 검증."""
    Draft7Validator.check_schema(output_schema)


def test_schema_required_fields():
    assert set(output_schema["required"]) == {"decision", "confidence", "reasoning", "warnings"}


def test_schema_decision_enum():
    enum = output_schema["properties"]["decision"]["enum"]
    assert set(enum) == {"execute", "skip", "warn"}


# ---------- 2. SYSTEM 프롬프트가 인라인 스키마와 동기화돼 있는지 ----------

def test_system_prompt_mentions_all_required_keys():
    """LLM 이 직접 보는 SYSTEM 프롬프트에 schema 의 모든 required 키가 등장."""
    for key in output_schema["required"]:
        assert key in SYSTEM, f"SYSTEM 프롬프트에 '{key}' 누락 — output_schema 와 비동기"


def test_system_prompt_mentions_decision_enum():
    for v in output_schema["properties"]["decision"]["enum"]:
        assert v in SYSTEM, f"SYSTEM 프롬프트에 enum 값 '{v}' 누락"


# ---------- 3. 정상 응답이 schema 만족 ----------

VALID_RESPONSES = [
    {"decision": "execute", "confidence": 80, "reasoning": "RSI 과매도 + 거래량 증가", "warnings": []},
    {"decision": "skip", "confidence": 40, "reasoning": "추세 불명확", "warnings": ["volatility 높음"]},
    {"decision": "warn", "confidence": 60, "reasoning": "FOMC 24h 전 진입 위험", "warnings": ["FOMC 발표 임박", "유가 변동성"]},
    # additionalProperties=True 테스트
    {"decision": "execute", "confidence": 75, "reasoning": "OK", "warnings": [], "extra_field": "ignored"},
]


@pytest.mark.parametrize("resp", VALID_RESPONSES)
def test_valid_responses_pass_schema(resp):
    validate(instance=resp, schema=output_schema)  # 위반 시 예외


# ---------- 4. 위반 응답이 거부됨 ----------

INVALID_RESPONSES = [
    # decision 누락
    {"confidence": 80, "reasoning": "x", "warnings": []},
    # decision enum 위반
    {"decision": "buy", "confidence": 80, "reasoning": "x", "warnings": []},
    # confidence 음수
    {"decision": "execute", "confidence": -1, "reasoning": "x", "warnings": []},
    # confidence 100 초과
    {"decision": "execute", "confidence": 200, "reasoning": "x", "warnings": []},
    # confidence 타입 위반 (float)
    {"decision": "execute", "confidence": 80.5, "reasoning": "x", "warnings": []},
    # reasoning 빈 문자열
    {"decision": "execute", "confidence": 80, "reasoning": "", "warnings": []},
    # warnings 타입 위반 (string)
    {"decision": "execute", "confidence": 80, "reasoning": "x", "warnings": "none"},
    # warnings 안 string 아님
    {"decision": "execute", "confidence": 80, "reasoning": "x", "warnings": [123]},
]


@pytest.mark.parametrize("resp", INVALID_RESPONSES)
def test_invalid_responses_fail_schema(resp):
    with pytest.raises(ValidationError):
        validate(instance=resp, schema=output_schema)


# ---------- 5. build_messages 호출 sanity ----------

def test_build_messages_includes_kb_block_when_provided():
    msgs = build_messages(
        symbol="BTC", side="buy", strategy="rsi", price="50000", indicators="RSI=30",
        context="", kb_text="[news.macro]\n- BTC ETF 승인",
    )
    user = msgs[1]["content"]
    assert "참고 지식" in user
    assert "BTC ETF 승인" in user


def test_build_messages_no_kb_block_when_empty():
    msgs = build_messages(
        symbol="BTC", side="buy", strategy="rsi", price="50000", indicators="RSI=30",
    )
    user = msgs[1]["content"]
    assert "참고 지식" not in user
