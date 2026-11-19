# home-m4-api

홈서버(Mac mini M4) 위에서 동작하는 **공용 AI API 게이트웨이**. Ollama(LLM) 위에 인증·rate limit·표준 라우팅을 얹어 워크스페이스 내 모든 프로젝트가 단일 엔드포인트로 호출.

## 정체성 한 줄
"각 프로젝트가 Ollama를 직접 부르지 말고, **이 게이트웨이를 통해서만** LLM·임베딩·도메인 분석을 호출한다."

## 의존 인프라 (M4)
| 컴포넌트 | 위치 | 비고 |
|---|---|---|
| Ollama | `:11434` | `OLLAMA_HOST=0.0.0.0:11434` 영속. KB 임베딩 = `bge-m3` (한국어 default), `nomic-embed-text` (영어 전용) |
| Redis | `:6379` | RDB persist 활성, 키·rate limit·usage·KB 메타 영속 |
| Qdrant | `:6333` | docker compose, `restart: unless-stopped` → 부팅 자동 복귀, 볼륨 `~/services/qdrant_storage` |
| 본 서비스 | `:8000` | `~/home-m4-api-run`(독립 git clone) + cron 워치독, git push 자동배포 |

## 기동
```bash
# 개발 (NFS 소스에서 직접)
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# 운영 — launchd 아님. NFS와 독립된 로컬 git clone(~/home-m4-api-run)에서
# git push → webhook-deploy 자동배포 + cron 워치독(.deploy.lock으로 조율).
# 상세: README.md §6
```

## 코드 영역 규약 (팀원별 충돌 방지)

| 영역 | 담당 에이전트 | 경로 |
|---|---|---|
| 사양·통합·README·로컬 LLM 문서·인프라 compose | leader (Opus) | `app/main.py`, `app/config.py`, `app/routes/health.py`, `README.md`, `docs/local-llm.md`, `docker-compose.yml` |
| 라우트·스토어·인증·Ollama·KB | developer (Opus) | `app/routes/*` (단 prompts 제외), `app/store.py`, `app/auth.py`, `app/ratelimit.py`, `app/ollama_client.py`, `app/cache.py`, `app/kb.py` |
| 도메인 프롬프트·KB 시드 | prompt-engineer (Sonnet) | `app/prompts/*`, `tests/test_prompts/*`, `docs/kb-seeds/*` |
| 테스트·정적분석 | tester (Haiku) | `tests/*`, `pytest.ini`/`pyproject.toml`, `requirements-dev.txt` |

## 신규 분석 라우트 추가 절차
1. **prompt-engineer**: `app/prompts/<domain>.py` 작성 — `system_prompt`, `build_user_prompt(...)`, `output_schema`(옵션)
2. **prompt-engineer**: `tests/test_prompts/test_<domain>.py` 스냅샷·스키마 검증
3. **leader**: 라우트 사양 정리 → developer 인계
4. **developer**: `app/routes/analyze.py` 에 Pydantic Request 모델 + 핸들러 추가, `_extract_json` 재사용
5. **tester**: 통합 테스트 + 회귀 검증

## 키 발급
```bash
ADMIN_TOKEN=<.env에서_복사>
curl -sX POST http://192.168.219.100:8000/admin/keys \
  -H "X-Admin-Token: ${ADMIN_TOKEN}" -H "Content-Type: application/json" \
  -d '{"project": "<프로젝트명>"}'
# 응답의 key는 한 번만 노출 — 즉시 클라이언트 .env에 저장
```

## 참조 문서
- **로컬 LLM 동작·구현 패턴** → 모든 LLM 관련 작업은 [docs/local-llm.md](docs/local-llm.md) 를 단일 출처로 참조
- 셋업 절차·운영 메모 → [README.md](README.md)
- 워크스페이스 팀 협업 규약 → `../docs/agent-teams-guide.md`, `../docs/create-subagent-role.md`

## 프로젝트 전용 Claude 설정
- 권한·env: [.claude/settings.json](.claude/settings.json) (체크인) — 본 프로젝트 디렉토리 진입 시에만 적용. 워크스페이스 `../.claude/settings.json` 와 자동 병합 (deny > allow 우선)
- 개인 권한 누적: `.claude/settings.local.json` (gitignore) — 권한 승인 자동 기록

## 현재 미해결
- **[task-002, 배포 대기]** Ollama 타임아웃 계층화 + 504 구분 변경분이 **작업 트리에만 있다**(commit/push 안 함 — push 가 곧 공유 운영서버 자동배포라 사용자 승인 필요). 상세·배포 절차: [[task-002-ollama-timeout-504]]
- **[task-002 R4 부산물, 사용자 액션 필요]** `~/services/home-m4-api/data/trainset/trainset-2026-04-27.jsonl` 이 **구동 서비스에서 안 보인다** — 구동 cwd 가 `~/home-m4-api-run` 이라 `./data/trainset` 이 다른 곳으로 풀린다. 파일 이동 필요
- **[task-002 R4 부산물, 사용자 액션 필요]** `docs/local-llm.md §9.6.1` 이 적은 **Qdrant 자동 snapshot 백업 cron 이 M4 에 등록돼 있지 않다.** KB 벡터 자동 백업이 실제로 안 돌고 있음
- **[미조사]** `/v1/news/fetch` 발 `redis.ConnectionError` 497건 + `FileNotFoundError` 497건이 `~/ai-api-local-logs/stderr.log` 에 누적. 현재 `/health/deep` 은 redis ok — 과거 구간 이슈로 추정되나 원인 미확인
- M4에서 Qdrant 컨테이너 실 기동 검증 미완료 (B-7 검증 §6)
- KB 권한 분리(키별 collection scope) 미구현 — 1차는 모든 키 모든 collection 접근 (B-7 위험·미해결)
- 클라이언트(tradinginvest/stockinvest) 연동 미시작 (B-4) — `ai-client.ts` 에 KB 함수 추가 필요
- prompt-engineer 회귀 테스트 미작성 (D 옵션)
- 운영 보강(`/metrics`, 구조화 로깅, nginx+Authelia) 미진행 (B-5)

## 완료
- 2026-08-28 **task-002 — Ollama 호출 타임아웃 계층화 + 타임아웃 504 구분** (구현·감사·검증 완료, **배포 미실행**). 단일 `read=300` → 연산별(tags 15 / embed 60 / chat·generate 600 / delete 30) + `X-LLM-Read-Timeout` 헤더(상한 900) + `app/errors.py` 전역 핸들러로 504/503/502 구분. 동일계열 전수점검에서 async 라우트 내 동기 httpx 블로킹 2건·Qdrant 실효 5초·eval 하네스 60초도 함께 수정. 상세: [[task-002-ollama-timeout-504]]
- 2026-08-19 배포 아키텍처 전환 완료 — `~/home-m4-api-run`(독립 git clone) + `git push` 자동배포(webhook-deploy, 실패 시 자동 롤백) + cron 워치독 락 조율. 포트 8000 표준 확정·전환. 상세: [docs/deploy-migration-runbook.md](docs/deploy-migration-runbook.md), [[task-001-deploy-automation-port-8000]]
- B-2 캐시 (`app/cache.py`) — embed 라우트만 적용. `RESPONSE_CACHE_TTL=0` 기본 OFF, >0 이면 sha256 키로 적중. chat/generate/analyze는 비결정적이라 의도적으로 캐시 비대상
- B-3 테스트 인프라 + 25건 통과 (auth/ratelimit/admin/analyze/cache/health)
- B-7 Phase 1 KB/RAG — Qdrant + nomic-embed-text + `/v1/kb/*` 7개 라우트, `app/kb.py`/`app/routes/kb.py`, `docker-compose.yml` 자동 기동, `/health/deep` qdrant_ok, `docs/local-llm.md §9`, `docs/kb-seeds/*.json` 시드 4종. 회귀 테스트 12건 추가 → 총 37건 통과

## 배포

배포 절차의 **정본은 [`docs/deploy-order.md`](docs/deploy-order.md)** 다. 배포 전에 그 문서를 먼저 읽는다.

| 항목 | 값 |
|---|---|
| 배포 명령 | `git push` → webhook 자동배포 |
| 실행 주체 | `.claude/agents/deployer.md` (QA PASS 이후에만 기동) |
| 대상 프로세스 | (pm2 아님 — cron 워치독) |
| 현재 상태 | ⚠️ **다른 프로젝트와 배포 경로가 다르다.** 우분투 pm2 가 아니라 맥 M4 의 독립 클론(:8000)에서 돌고, push 가 곧 배포라 **사용자 승인 사항**이다 |

- 배포는 **`origin` 의 ref 기준**이다 — push 되지 않은 커밋은 나가지 않는다.
- `--with-migrate`(DB 마이그레이션)는 **사용자 승인 사항**이다. 개발과 운영이 같은 NAS MariaDB 를 보고, 롤백은 코드만 되돌린다.
- 배포 실패로 수정했다면 곧바로 재배포하지 않고 **Reviewer 부터 전체 재순환**한다.

워크스페이스 공통: [배포 메커니즘](../docs/dev-deploy-workflow.md) · [연계 정책](../docs/deployer-integration-procedure.md) · [롤아웃 순서](../docs/deploy-rollout-order.md)

## 에이전트 팀 세션 프로토콜

이 CLAUDE.md 로드 및 현재 상태 요약 완료 후, 아래 팀 소집 문구를 자동 출력한다.

```
---
🚀 에이전트 팀 소집
프로젝트: 맥미니M4 API서버 (home-m4-api)
팀 구성:
  - leader          (Opus)   — 요구사항 분석·작업 분배·최종 보고
  - developer       (Opus)   — FastAPI 라우트·인증·Redis·Ollama 클라이언트 구현
  - prompt-engineer (Sonnet) — 도메인 프롬프트 설계·튜닝·회귀 테스트 작성
  - reviewer        (Sonnet) — 인증 누락·Ollama 직접 호출·Redis 키 불일치 독립 감사
  - tester          (Haiku)  — 단위·통합·보안·rate limit 검증
  - deployer        (Haiku)  — 운영 배포(git push → webhook 자동배포, :8000)·결과 판정. push 는 사용자 승인 사항
  - judge           (Haiku)  — Jev 판정: 작업 접수 분류·developer 모델·Codex 개입(C1 설계·C2 리뷰 후·C3 재발)
  - codex           (Haiku)  — judge 판정 시에만 Codex 읽기 전용 외부 검토, 실패는 보고 후 진행

워크플로우: Leader(→Judge 접수) → [Judge C1 → Codex?] → Developer + Prompt-Engineer → Reviewer → [Judge C2 → Codex? → Reviewer 판정] → Tester → Deployer → Leader
작업 지시 방법:
  → leader에게 직접 요청하면 팀이 역할별로 분담해서 처리합니다.
  → 팀 정리 시: "팀 정리해줘" 또는 "Clean up the team"
---
```

## 검증 비용 규칙 (LSN-0009 · 2026-11-19 사용자 지시)

Developer → Reviewer → QA 재순환은 생략하지 않되, 수정 크기에 맞춰 범위를 나눈다. 정본: 워크스페이스 `docs/cost-guide.md` §8, 워크스페이스 `CLAUDE.md` 검증 순환 "재순환의 범위".

- **자동 테스트는 수정마다 전부 실행한다**(이 프로젝트의 단위·lint·화면/계측 등 고정 검사). 결과는 통과/실패만 읽는다.
- **수정 범위를 대조한다.** 바뀐 파일을 의도한 수정 범위와 비교해, 범위 밖 파일이 바뀌었거나 요구·구조가 바뀌었으면 전체 재순환으로 올린다.
- **범위 안의 작은 수정**은 Reviewer가 수정 부분을 재검증하고 QA는 수정 지점만 확인한다.
- **사용자 전달·배포 직전에는 전체 QA를 1회 반드시 실행한다.** 같은 파일 안의 다른 기능 변화는 범위 대조로 보이지 않으므로 이 단계가 안전망이다.
- 기기·화면 확인은 단계별 수동 조작 대신 단언을 묶은 스크립트 1회 실행으로 모은다. 끝난 서브에이전트는 컨텍스트가 150k를 넘으면 다시 깨우지 않고 필요한 범위만 새로 소환한다.

비용 기준이며 승인 경계가 아니다. 데모 게이트·사용자 승인·배포 확인·light 트랙 등 기존 규칙은 그대로 따른다.
