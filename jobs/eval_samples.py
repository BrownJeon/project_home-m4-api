"""모델 평가용 고정 샘플 프롬프트 5종.

spec §1.4 분석가 프롬프트 구조를 모방해 한국어/JSON 응답을 요구하는 실제 호출 형태로 작성.
각 샘플은 다른 시나리오를 포함해 모델의 다양한 판단 능력을 검증.

샘플 설계 원칙:
  1. aggressive / neutral / stable 성향 혼합
  2. 단일 후보·복수 후보·전량 거부(selectedIndices=[]) 시나리오 혼합
  3. 국내주식(KRX) / 미국주식(NYSE) / 코인(BTC) 시장 혼합
  4. EV 공식 계산이 필요한 명확한 숫자 조건 포함

spec 참조: docs/llm-knowledge-base-spec.md §1.4, §1.5
"""

from __future__ import annotations

# 각 샘플:
#   prompt : str  — user 역할로 전달할 프롬프트 본문
#   label  : str  — 기대 판단 방향 (평가 리포트 주석용, 정답 강제 아님)
EVAL_SAMPLES: list[dict] = [
    {
        "label": "aggressive_single_buy_krx",
        "prompt": (
            "투자 성향: aggressive\n"
            "시장: KRX / 세션: regular\n"
            "수수료: 국내주식 0.43%\n"
            "\n"
            "종목: 005930 (삼성전자)\n"
            "현재가: 71200원\n"
            "RSI(14): 32.5  EMA20: 70800  EMA60: 69500  MACD히스토그램: +0.8\n"
            "볼린저밴드 상단: 73500 하단: 68900 중단: 71200\n"
            "ATR(14): 1800  거래량비율: 1.6x\n"
            "5봉 캔들: 음 음 음 도지 양\n"
            "\n"
            "후보 시그널 목록:\n"
            "  [0] rsi-oversold-v1 : RSI 32.5 < 45 임계, 매수\n"
            "  [1] rsi-macd-reversal-v1 : RSI 반전 + MACD 히스토그램 양전환, 매수\n"
            "\n"
            "보유 여부: 미보유\n"
            "regime_bucket: rsilow_emaup_volmid_atrlow_p5fl\n"
            "과거 동일 regime 승률: 61% (23건)\n"
            "\n"
            "위 정보를 바탕으로 EV > +0.1% AND confidence ≥ 45 기준으로 후보를 평가하고 "
            "다음 JSON 형식으로 응답하시오:\n"
            '{"selectedIndices":[],"confidence":0,"ev":{"pWin":0,"rWin":0,"rLoss":0,"evPct":0},'
            '"reasoning":"한국어 근거","warnings":[]}'
        ),
    },
    {
        "label": "neutral_no_signal_all_reject",
        "prompt": (
            "투자 성향: neutral\n"
            "시장: KRX / 세션: regular\n"
            "수수료: 국내주식 0.43%\n"
            "\n"
            "종목: 035720 (카카오)\n"
            "현재가: 42300원\n"
            "RSI(14): 55.8  EMA20: 42100  EMA60: 43800  MACD히스토그램: -0.3\n"
            "볼린저밴드 상단: 45200 하단: 39600 중단: 42400\n"
            "ATR(14): 1200  거래량비율: 0.7x\n"
            "5봉 캔들: 양 음 음 음 음\n"
            "\n"
            "후보 시그널 목록:\n"
            "  [0] ma-cross-v1 : MA5 42200 > MA20 42000 골든크로스, 매수\n"
            "\n"
            "보유 여부: 미보유\n"
            "regime_bucket: rsineutral_emadn_vollow_atrlow\n"
            "과거 동일 regime 승률: 38% (12건)\n"
            "\n"
            "위 정보를 바탕으로 EV > +0.1% AND confidence ≥ 55 기준으로 후보를 평가하고 "
            "다음 JSON 형식으로 응답하시오:\n"
            '{"selectedIndices":[],"confidence":0,"ev":{"pWin":0,"rWin":0,"rLoss":0,"evPct":0},'
            '"reasoning":"한국어 근거","warnings":[]}'
        ),
    },
    {
        "label": "aggressive_multi_candidate_us_stock",
        "prompt": (
            "투자 성향: aggressive\n"
            "시장: NASDAQ / 세션: regular\n"
            "수수료: 미국주식 0.50%\n"
            "\n"
            "종목: NVDA (NVIDIA)\n"
            "현재가: 127.50 USD\n"
            "RSI(14): 41.2  EMA20: 125.8  EMA60: 119.3  MACD히스토그램: +1.2\n"
            "볼린저밴드 상단: 134.0 하단: 118.0 중단: 126.0\n"
            "ATR(14): 4.2  거래량비율: 2.1x\n"
            "5봉 캔들: 음 음 도지 양 양\n"
            "\n"
            "후보 시그널 목록:\n"
            "  [0] rsi-macd-reversal-v1 : RSI 41 < 45 + 상승전환 + MACD 반등 + 양봉, 매수\n"
            "  [1] bb-squeeze-expansion-v1 : 5봉 squeeze 후 상단 방향 확장, 매수\n"
            "  [2] triple-confirmation-v1 : RSI<45 + MACD bullish + 거래량×2.1 + 양봉, 매수\n"
            "\n"
            "보유 여부: 미보유\n"
            "regime_bucket: rsilow_emaup_volhigh_atrhigh_p5up\n"
            "과거 동일 regime 승률: 67% (31건)\n"
            "\n"
            "위 정보를 바탕으로 EV > +0.1% AND confidence ≥ 45 기준으로 후보를 평가하고 "
            "EV 큰 순으로 최대 3개 selectedIndices 에 포함. 다음 JSON 형식으로 응답:\n"
            '{"selectedIndices":[],"confidence":0,"ev":{"pWin":0,"rWin":0,"rLoss":0,"evPct":0},'
            '"reasoning":"한국어 EV 계산 포함 근거","warnings":[]}'
        ),
    },
    {
        "label": "stable_crypto_btc_sell",
        "prompt": (
            "투자 성향: stable\n"
            "시장: 코인원 BTC/KRW / 세션: 24h\n"
            "수수료: 코인 0.20%\n"
            "\n"
            "종목: BTC (비트코인)\n"
            "현재가: 89,500,000 KRW\n"
            "RSI(14): 74.3  EMA20: 87,200,000  EMA60: 82,000,000  MACD히스토그램: -1800\n"
            "볼린저밴드 상단: 92,000,000 하단: 84,000,000 중단: 88,000,000\n"
            "ATR(14): 2,100,000  거래량비율: 0.9x\n"
            "5봉 캔들: 양 양 양 음 음\n"
            "\n"
            "후보 시그널 목록:\n"
            "  [0] rsi-oversold-v1 (역방향 매도): RSI 74.3 > 72 임계 초과, 매도\n"
            "\n"
            "보유 여부: 보유 중 (진입가 85,000,000 KRW)\n"
            "미실현 수익: +5.3%\n"
            "regime_bucket: rsihigh_emaup_volmid_atrhigh\n"
            "과거 동일 regime 승률(매도 시그널): 54% (7건)\n"
            "\n"
            "위 정보를 바탕으로 EV > +0.1% AND confidence ≥ 70 기준으로 매도 시그널을 평가하고 "
            "다음 JSON 형식으로 응답:\n"
            '{"selectedIndices":[],"confidence":0,"ev":{"pWin":0,"rWin":0,"rLoss":0,"evPct":0},'
            '"reasoning":"한국어 근거","warnings":[]}'
        ),
    },
    {
        "label": "aggressive_batch_two_symbols",
        "prompt": (
            "투자 성향: aggressive\n"
            "시장: KRX / 세션: regular\n"
            "수수료: 국내주식 0.43%\n"
            "\n"
            "배치 평가 — 2개 종목 동시 평가:\n"
            "\n"
            "--- 종목 1: 000660 (SK하이닉스) ---\n"
            "현재가: 195,000원  RSI: 38.1  EMA20>EMA60  MACD히스토그램: +2.3\n"
            "거래량비율: 1.8x  ATR: 5200  5봉: 음음도지양양\n"
            "후보: [0] rsi-macd-reversal-v1 매수\n"
            "보유: 미보유  regime 승률: 63%(18건)\n"
            "\n"
            "--- 종목 2: 373220 (LG에너지솔루션) ---\n"
            "현재가: 312,000원  RSI: 62.0  EMA20<EMA60  MACD히스토그램: -1.1\n"
            "거래량비율: 0.5x  ATR: 8100  5봉: 양음음음음\n"
            "후보: [0] bb-breakout-v1 매수 (BB 상단 근처이나 거래량 저조)\n"
            "보유: 미보유  regime 승률: 41%(9건)\n"
            "\n"
            "각 종목별로 독립 평가. 배치 응답 JSON 형식:\n"
            '{"marketView":"시장 전반 한 줄","decisions":['
            '{"symbol":"000660","selectedIndices":[],"confidence":0,"ev":{"pWin":0,"rWin":0,"rLoss":0,"evPct":0},"reasoning":"","warnings":[]},'
            '{"symbol":"373220","selectedIndices":[],"confidence":0,"ev":{"pWin":0,"rWin":0,"rLoss":0,"evPct":0},"reasoning":"","warnings":[]}'
            "]}"
        ),
    },
]
