"""뉴스 감성 분석 프롬프트 템플릿."""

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

위 뉴스의 시장 영향을 평가하여 JSON 한 개로만 응답하세요.
"""


def build_messages(title: str, body: str, source: str = "") -> list[dict]:
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": USER_TEMPLATE.format(title=title, source=source or "(미상)", body=body),
        },
    ]
