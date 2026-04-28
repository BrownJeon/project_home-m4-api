"""뉴스 감성 분석 프롬프트 템플릿.

prompt-engineer 영역. output_schema 는 tester 회귀 검증용.
"""

# JSON Schema (draft-07) — SYSTEM 프롬프트 안 인라인 스키마와 동기화.
output_schema: dict = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "required": ["sentiment", "score", "key_points"],
    "additionalProperties": True,
    "properties": {
        "sentiment": {"type": "string", "enum": ["bullish", "neutral", "bearish"]},
        "score": {"type": "number", "minimum": -1.0, "maximum": 1.0},
        "key_points": {
            "type": "array",
            "items": {"type": "string"},
            "minItems": 1,
        },
        "tickers_mentioned": {
            "type": "array",
            "items": {"type": "string"},
        },
    },
}

SYSTEM = """\
당신은 금융 뉴스 분석가입니다. 입력 뉴스 본문에 대해 시장 영향 감성을 평가하고
JSON 형식으로만 응답하십시오.

응답 스키마:
{
  "sentiment": "bullish" | "neutral" | "bearish",
  "score": -1.0 ~ 1.0 (음수=하락, 양수=상승),
  "key_points": ["핵심 포인트 1", "..."],
  "tickers_mentioned": ["KRW-BTC", "AAPL", ...]
}
"""

USER_TEMPLATE = """\
=== 뉴스 ===
제목: {title}
출처: {source}
본문:
{body}
{kb_block}
위 뉴스의 시장 영향을 평가하여 JSON 한 개로만 응답하세요.
"""

KB_BLOCK_TEMPLATE = """
=== 참고 지식 (KB 검색 결과) ===
{kb_text}
"""


def build_messages(title: str, body: str, source: str = "", kb_text: str = "") -> list[dict]:
    kb_block = KB_BLOCK_TEMPLATE.format(kb_text=kb_text) if kb_text else ""
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": USER_TEMPLATE.format(
                title=title, source=source or "(미상)", body=body, kb_block=kb_block,
            ),
        },
    ]
