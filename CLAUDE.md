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
curl -sX POST http://192.168.219.163:8000/admin/keys \
  -H "X-Admin-Token: ${ADMIN_TOKEN}" -H "Content-Type: application/json" \
  -d '{"project": "<프로젝트명>"}'
# 응답의 key는 한 번만 노출 — 즉시 클라이언트 .env에 저장
```

## 참조 문서
- **로컬 LLM 동작·구현 패턴** → 모든 LLM 관련 작업은 [docs/local-llm.md](docs/local-llm.md) 를 단일 출처로 참조
- 셋업 절차·운영 메모 → [README.md](README.md)
- 워크스페이스 팀 협업 규약 → `../docs/agent-teams-guide.md`, `../docs/create-subagent-role..md`

## 프로젝트 전용 Claude 설정
- 권한·env: [.claude/settings.json](.claude/settings.json) (체크인) — 본 프로젝트 디렉토리 진입 시에만 적용. 워크스페이스 `../.claude/settings.json` 와 자동 병합 (deny > allow 우선)
- 개인 권한 누적: `.claude/settings.local.json` (gitignore) — 권한 승인 자동 기록

## 현재 미해결
- **M4 로컬 실행사본(`~/home-m4-api-run`)을 rsync 사본에서 독립 git clone으로 전환하는 1회성 마이그레이션 미실행** — 절차는 [docs/deploy-migration-runbook.md](docs/deploy-migration-runbook.md) 참조. **2026-08-18 기준 M4가 SSH로 응답하지 않아(webhook-deploy 호스트에서 시도해도 timeout) 착수조차 못한 상태** — M4 재기동/네트워크 확인이 선행 조건. 완료 전까지는 `deploy-home-m4-api.sh`를 push해도 실제 서비스에 반영 안 됨(단, 안전하게 no-op으로 실패함 — 운영 프로세스는 무사)
- M4에서 Qdrant 컨테이너 실 기동 검증 미완료 (B-7 검증 §6)
- KB 권한 분리(키별 collection scope) 미구현 — 1차는 모든 키 모든 collection 접근 (B-7 위험·미해결)
- 클라이언트(tradinginvest/stockinvest) 연동 미시작 (B-4) — `ai-client.ts` 에 KB 함수 추가 필요
- prompt-engineer 회귀 테스트 미작성 (D 옵션)
- 운영 보강(`/metrics`, 구조화 로깅, nginx+Authelia) 미진행 (B-5)

## 완료
- B-2 캐시 (`app/cache.py`) — embed 라우트만 적용. `RESPONSE_CACHE_TTL=0` 기본 OFF, >0 이면 sha256 키로 적중. chat/generate/analyze는 비결정적이라 의도적으로 캐시 비대상
- B-3 테스트 인프라 + 25건 통과 (auth/ratelimit/admin/analyze/cache/health)
- B-7 Phase 1 KB/RAG — Qdrant + nomic-embed-text + `/v1/kb/*` 7개 라우트, `app/kb.py`/`app/routes/kb.py`, `docker-compose.yml` 자동 기동, `/health/deep` qdrant_ok, `docs/local-llm.md §9`, `docs/kb-seeds/*.json` 시드 4종. 회귀 테스트 12건 추가 → 총 37건 통과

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

워크플로우: Leader → Developer + Prompt-Engineer → Reviewer → Tester → Leader
작업 지시 방법:
  → leader에게 직접 요청하면 팀이 역할별로 분담해서 처리합니다.
  → 팀 정리 시: "팀 정리해줘" 또는 "Clean up the team"
---
```
