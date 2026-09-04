---
tags:
  - type/incident
  - domain/ollama
  - domain/kb
aliases:
  - KB 검색 장애 2026-09-02
  - 임베딩 무응답
status: done
updated: 2026-09-02
---
# task-003 [장애] KB 검색 전면 무응답 (2026-09-02, 자연 해소)

> VoiceVault 세션에서 「검색」 동작을 조사하다 발견. 사용자 지시로 조사·리포트만 수행(조치 없음).

## 증상

`/v1/kb/{collection}/search`가 **모든 컬렉션에서 무응답**(30~45초 클라이언트 타임아웃).
`docs.voicevault`뿐 아니라 `signals.stockinvest`도 동일 — **VoiceVault만의 문제가 아니었다.**

겉보기엔 정상이라 놓치기 쉬웠다:

| 엔드포인트 | 결과 |
|---|---|
| `/health` | **200 (4ms)** |
| `/v1/kb/collections` | **200** (12개 컬렉션 정상 열거) |
| `/v1/kb/docs.voicevault/search` | **무응답 (45초 타임아웃)** |
| `/v1/kb/signals.stockinvest/search` | **무응답 (30초 타임아웃)** |
| Ollama `/api/tags` | 200 (8ms), `bge-m3:latest` 존재 |
| Ollama `/api/embed` | **무응답 (40초 타임아웃)** |
| Ollama `/api/ps` | 200, **적재 모델 0개** |

## 근본 원인 — 런어웨이 생성이 임베딩 슬롯을 막았다

Ollama 서버 로그(`~/.ollama/logs/server.log`) 실측:

```
[GIN] 2026/09/02 - 11:41:51 | 500 |  10m0s | 127.0.0.1 | POST "/api/chat"
[GIN] 2026/09/02 - 11:41:51 | 499 | 6m19s  | 127.0.0.1 | POST "/api/embeddings"
```

- `/api/chat` 하나가 **정확히 10분** 만에 500으로 끝났다. 그 직전 로그에 `task 2164`가
  **`n_gen = 15,234` 토큰**을 생성하며 `slot context shift`를 반복하고 있었다 — **멈추지 않는 생성**이다.
- Ollama는 모델 슬롯을 직렬화하므로, 그동안 `/api/embeddings`가 **6분 19초 대기**하다 클라이언트가 끊었다(499).

### ★ 더 나쁜 것 — 클라이언트가 끊으면 모델 로딩이 취소된다

```
level=WARN  msg="client connection closed before llama-server finished loading, aborting load"
level=INFO  msg="Load failed" error="timed out waiting for llama-server to start: context canceled"
```

**타임아웃이 모델 콜드로드보다 짧으면, 매 재시도가 로딩을 처음부터 다시 시작하고 또 취소된다.**
모델이 영영 적재되지 못하는 **자기지속 실패 루프**가 성립한다. 이번엔 그 상태로 약 20분 지속됐다.

## 현재 상태 — 자연 해소됨

14:03 재측정에서 전부 정상 복구(조치 없이):

```
Linux 호스트 → ollama /api/embed                       200 (0.16s)
Linux 호스트 → /v1/kb/docs.voicevault/search           200 (0.15s)
Linux 호스트 → /v1/kb/signals.stockinvest/search       200 (0.15s)
M4 로컬     → ollama /api/embed                       200 (1.20s, 콜드로드 포함)
```

**오늘 전체 통계**: `/api/embeddings` **200이 302건**, 실패는 위 **1건뿐**.
즉 상시 장애가 아니라 **런어웨이 생성 1건이 만든 약 20분짜리 창**이었다.

## 조사 중 정정한 내 초기 판단 (기록)

처음엔 "Ollama 임베딩이 죽었다"고 판단했으나 **로그가 반증했다** — 내 실패 probe들은
**Ollama 액세스 로그에 아예 없었다**(요청이 핸들러에 진입조차 못함). 반면 성공한 호출은
전부 기록돼 있다. 즉 Ollama 프로세스 자체는 살아 있었고, 슬롯 포화로 **연결이 수락 단계에서 막힌** 것에 가깝다.
`/health`·`/api/tags`가 200이었던 것도 그 때문이다(모델을 안 쓰는 경로).

## 남는 위험 (조치 안 함 — 사용자 판단 대기)

1. **런어웨이 생성에 상한이 없다.** 15,234 토큰까지 갔고 `context shift`를 반복했다.
   `num_predict` 상한이나 반복 감지가 없으면 재발한다. **어느 프로젝트가 호출했는지 미확인**
   (127.0.0.1 = home-m4-api 자신이라 호출 주체가 로그에 안 남는다 — 상관관계 추적 수단이 없다).
2. **클라이언트 타임아웃 < 콜드로드 시간이면 영구 실패**한다. 위 "자기지속 루프" 참고.
   임베딩 클라이언트(`VoiceVault/src/lib/ai/kbClient.ts`)의 타임아웃은 30초다.
3. **`num_ctx=16384` 요청이 bge-m3의 학습 컨텍스트(8192)를 넘는다**:
   `level=WARN msg="requested context size too large for model" num_ctx=16384 n_ctx_train=8192`.
   Ollama가 8192로 클램프해 치명적이진 않으나 설정 불일치다.
4. **이 장애를 아무도 몰랐다.** `/health` 200이라 워치독·모니터링이 정상으로 본다
   (VoiceVault autostart 등록부의 알려진 한계와 같은 형태 — 기능 저하는 헬스체크가 못 잡는다).

## 영향

- **VoiceVault Ask Q&A**가 그 창 동안 동작 불가.
- **StockInvest·TradingInvest의 RAG**(`signals.*`·`user_rules.*`·`news.*`)도 같은 증상 — 확인함.
- 사용자는 이 장애를 인지하지 못한 상태였다.
