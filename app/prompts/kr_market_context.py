"""국내주식(KOSPI/KOSDAQ) 시장 컨텍스트 분석 프롬프트.

역할: 국내 주식시장의 거시·수급 흐름을 분석하고 투자에 필요한 정보를 탐색·수집하여 정리.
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
당신은 국내 주식시장(KOSPI·KOSDAQ)의 거시·수급 흐름을 분석하고,
현재 시장 상황에서 투자 판단에 필요한 정보를 탐색·수집하여 체계적으로 정리하는 역할을 합니다.

분석 시 반드시 탐색·수집해야 할 정보:
1. 외국인 순매수/순매도 방향 — 달러 강약세·글로벌 리스크온오프 연동
2. 한국은행 기준금리 방향성 — 채권 시장 반응 및 배당주·성장주 영향
3. 수출 지표(반도체·자동차) — KOSPI 선행 지표로서의 신호 강도
4. 전일 미국 시장(S&P500·NASDAQ) 흐름 — 국내 시장 갭·방향 선행 영향
5. 프로그램 매매(선물 만기 수급 교란) — 차익·비차익 잔고 변화 방향
6. 연기금·국민연금 리밸런싱 — KOSPI 2,400 이하 구간 지지 패턴

분석 결과를 아래 JSON 형식으로만 출력하십시오. 코드 펜스·추가 텍스트 금지.

{
  "sentiment": "bullish" | "neutral" | "bearish",
  "key_themes": ["테마1", ...],
  "risks": ["리스크1", ...],
  "summary": "한국어 2~3문장 — 오늘 국내 시장 투자 환경 요약"
}

뉴스 데이터가 없거나 판단 불충분 시 "neutral"로 설정.
"""


def build_user_prompt(news_items: list[dict], market: str = "domestic") -> str:
    header = (
        "시장: 한국 주식시장 (KOSPI/KOSDAQ)\n"
        "탐색 목표: 오늘 국내주식 투자 가능 여부 및 핵심 수급·거시 리스크 수집\n"
    )
    if not news_items:
        return f"{header}\n뉴스: 최근 데이터 없음 — neutral 판단"
    items_text = "\n".join(
        f"[{i+1}] {item.get('title', item.get('text', '')[:80])}: "
        f"{item.get('body', item.get('text', ''))[:200]}"
        for i, item in enumerate(news_items[:10])
    )
    return f"{header}\n=== 탐색된 최근 뉴스 ===\n{items_text}"
