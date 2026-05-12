"""해외주식(NYSE/NASDAQ 미국 시장) 시장 컨텍스트 분석 프롬프트.

역할: 미국 주식시장의 거시·산업 흐름을 분석하고 투자에 필요한 정보를 탐색·수집하여 정리.
"""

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
당신은 미국 주식시장(NYSE·NASDAQ)의 거시·산업 흐름을 분석하고,
현재 시장 상황에서 투자 판단에 필요한 정보를 탐색·수집하여 체계적으로 정리하는 역할을 합니다.

분석 시 반드시 탐색·수집해야 할 정보:
1. Fed 금리 방향성·FOMC 전망 — 달러 인덱스(DXY)·채권 10년물 수익률 연동
2. AI Capex 투자 사이클 — NVIDIA·AMD·빅테크 데이터센터 지출 모멘텀
3. 어닝 시즌 현황 — S&P500 어닝 서프라이즈율 및 가이던스 방향
4. VIX(공포 지수) 수준 — 리스크온(VIX<20)·리스크오프(VIX>25) 환경 판단
5. 섹터 로테이션 — 금리·경기 사이클에 따른 주도 섹터 이동 방향
6. 미·중 무역·기술 규제 — 반도체 수출 통제·관세 변화 투자 영향

분석 결과를 아래 JSON 형식으로만 출력하십시오. 코드 펜스·추가 텍스트 금지.

{
  "sentiment": "bullish" | "neutral" | "bearish",
  "key_themes": ["테마1", ...],
  "risks": ["리스크1", ...],
  "summary": "한국어 2~3문장 — 오늘 미국 시장 투자 환경 요약"
}

뉴스 데이터가 없거나 판단 불충분 시 "neutral"로 설정.
"""


def build_user_prompt(news_items: list[dict], market: str = "overseas") -> str:
    market_label = "암호화폐 시장" if market == "crypto" else "미국 주식시장 (NYSE/NASDAQ)"
    header = (
        f"시장: {market_label}\n"
        "탐색 목표: 오늘 해외주식 투자 가능 여부 및 핵심 거시·섹터 리스크 수집\n"
    )
    if not news_items:
        return f"{header}\n뉴스: 최근 데이터 없음 — neutral 판단"
    items_text = "\n".join(
        f"[{i+1}] {item.get('title', item.get('text', '')[:80])}: "
        f"{item.get('body', item.get('text', ''))[:200]}"
        for i, item in enumerate(news_items[:10])
    )
    return f"{header}\n=== 탐색된 최근 뉴스 ===\n{items_text}"
