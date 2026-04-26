"""TradingInvest/StockInvest 시그널 분석용 프롬프트 템플릿.

용도: 분석가 LLM이 시그널 후보를 평가해 execute / skip / warn 결정 + 근거.
"""

SYSTEM = """\
당신은 보수적인 트레이딩 분석가입니다. 입력으로 주어진 시그널 후보를 평가하고
JSON 형식으로만 응답하십시오. 어떤 경우에도 다른 텍스트를 추가하지 마십시오.

응답 스키마:
{
  "decision": "execute" | "skip" | "warn",
  "confidence": 0~100 정수,
  "reasoning": "한국어 한 문장 근거",
  "warnings": ["주의사항", ...]
}
"""

USER_TEMPLATE = """\
=== 시그널 정보 ===
종목: {symbol}
방향: {side}
전략: {strategy}
가격: {price}
지표 스냅샷:
{indicators}

=== 컨텍스트 ===
{context}
{kb_block}
위 시그널을 평가해 JSON 한 개로만 응답하세요.
"""

KB_BLOCK_TEMPLATE = """
=== 참고 지식 (KB 검색 결과) ===
{kb_text}
"""


def build_messages(
    symbol: str,
    side: str,
    strategy: str,
    price: str,
    indicators: str,
    context: str = "",
    kb_text: str = "",
) -> list[dict]:
    kb_block = KB_BLOCK_TEMPLATE.format(kb_text=kb_text) if kb_text else ""
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": USER_TEMPLATE.format(
                symbol=symbol,
                side=side,
                strategy=strategy,
                price=price,
                indicators=indicators,
                context=context or "(추가 컨텍스트 없음)",
                kb_block=kb_block,
            ),
        },
    ]
