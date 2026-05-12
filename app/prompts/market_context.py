"""시장 컨텍스트 요약 프롬프트."""

output_schema: dict = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "type": "object",
    "required": ["sentiment", "key_themes", "risks", "summary"],
    "properties": {
        "sentiment": {"type": "string", "enum": ["bullish", "neutral", "bearish"]},
        "key_themes": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        "risks": {"type": "array", "items": {"type": "string"}, "maxItems": 5},
        "summary": {"type": "string", "minLength": 10},
    },
}

SYSTEM = """\
당신은 금융 시장 분석가입니다. 제공된 뉴스 기사를 바탕으로 현재 시장 상황을 JSON으로 요약하십시오.
뉴스가 없는 경우 neutral로 판단하십시오.
코드 펜스 없이 JSON만 출력하십시오.

응답 스키마:
{
  "sentiment": "bullish" | "neutral" | "bearish",
  "key_themes": ["테마1", ...],       // 최대 5개
  "risks": ["리스크1", ...],           // 최대 5개
  "summary": "한국어 시장 요약 (2~3문장)"
}
"""


def build_user_prompt(news_items: list[dict], market: str) -> str:
    market_label = {"domestic": "한국 주식", "overseas": "미국 주식", "crypto": "암호화폐"}.get(market, market)
    if not news_items:
        return f"시장: {market_label}\n뉴스: 최근 데이터 없음"
    items_text = "\n".join(
        f"[{i+1}] {item.get('title','')}: {item.get('body','')[:200]}"
        for i, item in enumerate(news_items[:10])
    )
    return f"시장: {market_label}\n\n=== 최근 뉴스 ===\n{items_text}"
