"""news_sentiment 프롬프트 회귀 — output_schema sanity + 정상/위반 케이스."""
import pytest
from jsonschema import Draft7Validator, ValidationError, validate

from app.prompts.news_sentiment import SYSTEM, build_messages, output_schema


# ---------- 1. Schema sanity ----------

def test_schema_is_valid_draft7():
    Draft7Validator.check_schema(output_schema)


def test_schema_required_fields():
    # tickers_mentioned 는 선택 (LLM 이 누락해도 OK)
    assert set(output_schema["required"]) == {"sentiment", "score", "key_points"}


def test_schema_sentiment_enum():
    assert set(output_schema["properties"]["sentiment"]["enum"]) == {"bullish", "neutral", "bearish"}


# ---------- 2. SYSTEM 동기화 ----------

def test_system_prompt_mentions_all_required_keys():
    for key in output_schema["required"]:
        assert key in SYSTEM, f"SYSTEM 프롬프트에 '{key}' 누락"


def test_system_prompt_mentions_sentiment_enum():
    for v in output_schema["properties"]["sentiment"]["enum"]:
        assert v in SYSTEM, f"SYSTEM 프롬프트에 enum '{v}' 누락"


# ---------- 3. 정상 응답 ----------

VALID_RESPONSES = [
    {"sentiment": "bullish", "score": 0.7, "key_points": ["ETF 승인"]},
    {"sentiment": "bearish", "score": -0.5, "key_points": ["CPI 반등", "유가 급등"]},
    {"sentiment": "neutral", "score": 0.0, "key_points": ["혼재"], "tickers_mentioned": ["AAPL", "MSFT"]},
    # 경계값
    {"sentiment": "bullish", "score": 1.0, "key_points": ["max"]},
    {"sentiment": "bearish", "score": -1.0, "key_points": ["min"]},
]


@pytest.mark.parametrize("resp", VALID_RESPONSES)
def test_valid_responses_pass_schema(resp):
    validate(instance=resp, schema=output_schema)


# ---------- 4. 위반 응답 ----------

INVALID_RESPONSES = [
    # sentiment 누락
    {"score": 0.5, "key_points": ["x"]},
    # sentiment enum 위반
    {"sentiment": "positive", "score": 0.5, "key_points": ["x"]},
    # score 범위 초과
    {"sentiment": "bullish", "score": 1.5, "key_points": ["x"]},
    {"sentiment": "bearish", "score": -2.0, "key_points": ["x"]},
    # key_points 빈 배열
    {"sentiment": "neutral", "score": 0.0, "key_points": []},
    # key_points 타입 위반
    {"sentiment": "bullish", "score": 0.5, "key_points": "ETF 승인"},
    # tickers_mentioned 타입 위반
    {"sentiment": "bullish", "score": 0.5, "key_points": ["x"], "tickers_mentioned": "AAPL"},
]


@pytest.mark.parametrize("resp", INVALID_RESPONSES)
def test_invalid_responses_fail_schema(resp):
    with pytest.raises(ValidationError):
        validate(instance=resp, schema=output_schema)


# ---------- 5. build_messages sanity ----------

def test_build_messages_kb_block():
    msgs = build_messages(
        title="BTC ETF 승인", body="...", source="Reuters",
        kb_text="[news.macro]\n- 과거 ETF 승인 사례",
    )
    user = msgs[1]["content"]
    assert "참고 지식" in user
    assert "ETF 승인 사례" in user


def test_build_messages_no_kb():
    msgs = build_messages(title="BTC ETF 승인", body="...", source="Reuters")
    user = msgs[1]["content"]
    assert "참고 지식" not in user


def test_build_messages_default_source():
    msgs = build_messages(title="t", body="b")
    assert "(미상)" in msgs[1]["content"]
