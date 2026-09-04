---
type: task
id: task-004
title: LLM 응답 불가 — 모델 스래싱 + CPU 고갈 (2026-09-04)
status: open
created: 2026-09-04
tags: [type/task, domain/ollama, domain/incident]
aliases: [M4 LLM 느림, 모델 스래싱]
---

# task-004 — `/v1/chat`이 사실상 응답하지 못한다

## 0. 어떻게 발견됐나
VoiceVault의 Ask Q&A를 백그라운드로 전환([[task-032-ask-background]])하면서 실패가
DB에 기록되기 시작했고, **Ask가 배포 이래 답변을 한 번도 완성한 적이 없다**는 사실이 드러났다.
동기 시절엔 502만 반환하고 흔적이 안 남아 보이지 않았다.

## 1. 실측 (2026-09-04 19:0x~19:2x, Leader)

| 측정 | 결과 |
|---|---|
| `/health` | **200 / 26ms** ← 겉보기 정상 |
| `/v1/kb/docs.voicevault/search` | 30초 타임아웃 → 재시도 시 **200 / 9초** (같은 날 16시엔 0.2~1초) |
| `/v1/chat` (짧은 질문) | 120초 타임아웃, 재시도 시 **301초 후 연결 끊김** |
| Ollama 직접, **이미 로드된** `llama3.1:8b`, `"1+1="` 8토큰 | **26초** (정상이면 1초 미만) |
| Ollama 직접, 미로드 `glm-4.7-flash` | 120초 내 무응답 |

## 2. 원인 (두 겹)

### ① 모델 스래싱 — 프로젝트마다 다른 모델을 요구한다
| 프로젝트 | `AI_API_MODEL` |
|---|---|
| VoiceVault | `glm-4.7-flash` |
| StockInvest | `qwen2.5:14b-instruct` |
| TradingInvest | `qwen2.5:14b-instruct` |
| home-m4-api 기본 | `llama3.1:8b` ← **현재 로드된 것** |

`OLLAMA_MAX_LOADED_MODELS`·`OLLAMA_KEEP_ALIVE` **둘 다 미설정**(launchctl 확인).
→ 요청이 올 때마다 7~9GB 모델을 **언로드/로드**한다. VoiceVault 요청 하나가
llama3.1:8b를 밀어내고 glm을 올리고, 다음 StockInvest 요청이 다시 밀어낸다.

### ② CPU 고갈 — 서버에서 배경화면이 돌고 있다
| 프로세스 | CPU | 누적 |
|---|---|---|
| `WallpaperAerialsExtension` | **52.1%** | 37.6시간 |
| `VTDecoderXPCService` | 15.7% | 16.0시간 |

합계 ~68%. **이미 로드된 8B 모델의 8토큰 생성이 26초**인 것은 로드 지연이 아니라
순수 추론 속도 문제이고, 이 경합이 유력한 설명이다.

## 3. 조치 후보 (사용자 승인 대기 — 공유 서버라 임의 변경 금지)

1. **배경화면·화면보호기 끄기** — CPU 절반 회수. 부작용 없고 되돌리기 쉬움. **우선 권고.**
2. **모델 정책 정리** — 셋 중 하나:
   - `OLLAMA_MAX_LOADED_MODELS=2~3` + `OLLAMA_KEEP_ALIVE=-1`(메모리 여유 확인 필요)
   - 프로젝트 모델을 하나로 통일
   - VoiceVault만 `llama3.1:8b`로 변경(가장 간단 — 이미 상주. 답변 품질 변화는 감수)
3. **`/health`가 이 상태를 못 잡는다** — 26ms/200이면서 실제 기능은 전부 실패.
   [[project_autostart_registry]]에 기록된 맹점과 같은 형태. 실기능 프로브 검토 필요.

## 4. 이 장애의 소비자 영향
- VoiceVault Ask: **답변 0건**(전량 실패)
- VoiceVault 분석·마인드맵·전사 후처리: 같은 `/v1/chat` 경유 — 동일 영향 추정(미확인)
- StockInvest·TradingInvest·TheThinker·TheCareerMng: 미확인
