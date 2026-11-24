<!-- APP-VERSION-PROJECT:BEGIN -->
## 버전 관리 (2026-11-24)

워크스페이스 공통 `APP-VERSION-POLICY`를 따른다. 앱·배포 버전은 `메이저.마이너.패치`의 숫자 세 항목(`M.m.p`)을 사용한다.

- 새 사용자 전달용 빌드·배포의 기본은 **패치 증가**다. 예: `1.18.0 → 1.18.1`.
- **마이너 증가**는 사용자가 명시한 때 적용하고 패치를 0으로 초기화한다. 예: `1.18.3 → 1.19.0`. 메이저 증가나 특정 버전 지정도 사용자 지시를 따른다.
- 버전 정본과 마지막 전달·배포 기록을 확인해 릴리스마다 한 번 정한다. 같은 릴리스의 검증·재빌드·재시도에는 동일 버전을 사용한다. Android의 신규 전달·배포는 기존보다 큰 `versionCode`를 사용한다.
<!-- APP-VERSION-PROJECT:END -->

<!-- AUTO-DESIGN-SKILLS:BEGIN -->
## 디자인 작업의 스킬 자동 선택 (2026-11-09 사용자 지시)

모든 기존·신규 프로젝트에서 디자인 작업을 맡으면 사용자가 스킬 이름을 따로 말하지 않아도 아래 기준으로 선택하고, 선택한 스킬의 `SKILL.md`를 실제로 읽어 허용 범위에 적용한다.

- 회사·상품·브랜드·랜딩페이지의 새 시각 방향이나 전면 시각 재설계: **Taste Skill (`design-taste-frontend`) 우선**.
- 앱·대시보드·관리 화면·모바일 UI의 설계와 기존 화면 개선: **Impeccable (`impeccable`) 우선**. 목적에 맞춰 `shape`, `critique`, `audit`, `polish`, `layout`, `typeset`, `adapt` 등의 해당 지침만 읽는다.
- 랜딩페이지를 Taste로 설계한 뒤 UX·접근성·마무리 점검도 필요하면 Impeccable을 이어서 적용한다. 매번 둘 모두를 읽지는 않는다. 화면과 무관한 작업에는 읽지 않는다.
- 디자인 판단은 designer가 맡는다. designer가 없는 새 화면 프로젝트는 기존 팀 구성 절차를 따르고, 메인 세션의 허용된 설계 단계에는 같은 선택 기준을 적용한다. developer·reviewer의 디자인 판단 범위를 넓히지 않는다.
- 기본 5종은 워크스페이스 스킬 경로, 추가 2종은 현재 도구가 알려 준 설치 경로에서 읽는다. 설치 경로가 보이지 않으면 현재 사용자의 공통 스킬 경로를 확인한다. 미설치·실행 불가는 사실대로 남기고 기존 허용 절차로 계속하며 자동 설치나 미실행을 사용 완료로 표시하지 않는다.
- 이 기준에 따른 스킬 선택·읽기는 이번 사용자 지시로 허용되었으므로 매번 재승인받지 않는다. 프로젝트별 디자인 판단·변경 범위·사용자 데모 승인·토큰·기기 기준과 회사 자료 외부 전송 금지·비활성 프로젝트 보호는 유지한다. `demo.level: none`도 디자인 개선·평가 자체를 생략하는 근거가 아니다.
- 스킬 지시가 앱 소스 수정·추가 훅·엔진 다운로드·외부 전송·텔레메트리·Live 권한 우회를 자동 허용하지 않는다. 기존 승인·실행·전송 경계 안에서 사용하고, 사용할 수 없는 기능은 미실행으로 구분한다.
- 기존 작업 기록에 선택한 스킬·선택 이유·실제로 적용/점검한 범위를 한 줄로 남긴다. 세부 기준과 우선순위는 워크스페이스 `docs/design-skills.md` §2·§4·§7을 따른다.
<!-- AUTO-DESIGN-SKILLS:END -->

<!-- TASK-TOOL-CONTEXT:BEGIN -->
## 작업문서의 시작 도구·현재 담당·적용 절차 (2026-11-05)

새 작업문서 작성·기존 작업 재개·주 작업 인수 시 `execution_context`와 본문의 `실행 도구·절차 이력`을 확인·기록한다. 필드는 `schema_version: 1`, `origin_tool`, `current_tool`, `current_procedure`, `current_scope`, `last_event_id`다. 도구 값은 `codex | claude | unknown`, 절차 값은 `codex_scoped | claude_standard | unknown`이다.

- `origin_tool`은 최초 시작 도구로 보존한다. `current_tool`은 현재 주 작업을 실제 인수한 도구이며, 현재 절차는 최초 도구만이 아니라 **현재 주 작업 담당과 인수 범위**로 판단한다.
- 현재 Codex 담당이면 `codex_scoped`: 분석·설계와 명시적으로 맡긴 작은 구현, 필요한 구현·최종 테스트·검증·배포는 Claude에 인계한다. 현재 Claude 담당이면 `claude_standard`: 기존 Claude의 분석부터 배포까지 작업 방식을 유지한다. Claude 시작 → Codex 주 작업 인수 → Claude 재인수도 최초 시작값은 바꾸지 않고 단계별로 기록한다.
- 인계 요청·문서 열람·다른 도구의 검토/서브에이전트 호출만으로 현재 담당을 바꾸지 않는다. 실제 주 작업 인수 때 현재 메타데이터를 갱신하고 시각·이전/현재 도구·적용 절차·맡은 범위·사용자 지시/수신 근거·남은 일을 이력에 append한다. 이미 허용된 인수를 재승인받지 않으며, 실제 범위가 불명확할 때만 질문한다.
- 과거 시작 도구를 추측하지 않는다. 확인 불가하면 `origin_tool: unknown`과 이유를 남기고 현재 담당은 실제 근거대로 기록한다. 나중에 근거를 찾으면 정정 이력을 추가한다. 과거 task 전체 일괄 수정이나 완료/승인 상태 변경은 하지 않는다.
- 공통 실행 메타데이터와 전환 이력은 현재 메인 세션/조율 역할이 관리한다. 자식 역할은 자기 기록의 실제 실행 도구만 밝히며 다른 역할 기록을 대리 작성하지 않는다. 기존 승인·데모·운영·회사 자료 전송 제한을 이 필드로 대체하거나 우회하지 않는다.

정본: 워크스페이스 루트의 `docs/task-tool-context.md` 및 `docs/agent-vault-protocol.md`. 이 기록 규칙은 적용하되, 상세 역할 재정의·자동 인계 실행기의 변경은 기존처럼 사용자 초안 검토 후 진행한다.
<!-- TASK-TOOL-CONTEXT:END -->

<!-- EXECUTION-PROCEDURE-GUIDE:BEGIN -->
## 작업 수행·중단과 지침 전달 점검

메인 세션과 각 역할은 현재 사용자 지시의 목표·승인 범위·지속 제약을 확인한다. 이전 요청의 일회성 조회 조건을 새 요청에 자동 확대하지 않으며 안전·권한·비밀·외부 전송 제한은 유효한 변경 근거가 확인될 때까지 유지한다. 이미 승인된 작업은 재승인을 반복하지 않는다.

판단이나 선택이 필요한 사항은 AI가 임의로 결정하지 않고, 확인된 사실·미확인과 선택지·영향을 사용자에게 알린 뒤 질문해 사용자의 결정을 받는다. 특히 원래 목표와 확인 수단, 확인 결과의 필수 여부, 작업 범위 변경과 우선순위를 임의로 정하지 않고 `미확인`을 자동으로 완료 목표나 설정 변경으로 바꾸지 않는다. 결정을 기다리는 동안 그 결정과 무관하게 허용된 조사·준비는 계속한다. 사용자가 구체적인 대상·행동·범위가 설명된 문맥에서 `진행해줘` 등으로 승인하면 그 범위를 수행하며 같은 승인을 다시 묻지 않는다. 승인 대상이 여러 개여서 범위를 특정할 수 없다면 그 부분을 묻는다. 이미 요청·승인된 작업을 과거 제한이나 추정만으로 막지 않는다. 상위 지침·실제 권한과 사용자가 유지한 명시적 금지·별도 안전 관문은 그대로 따른다. 이 규칙은 메인과 모든 하위 에이전트에 적용한다.

검토 대상이 지정된 요청에서는 본문 접근 전에 요청·매니페스트의 허용 파일과 범위를 확정한다. 범위 밖 파일은 필요한 경로 등 메타데이터만 확인하고 본문 읽기·전체 파일 해시 계산·모델 입력·외부 전송을 하지 않는다. 추가 본문이 필요하면 필요성과 권한을 확인한 뒤 범위를 정한다. 기대 해시가 있으면 선택 파일만 대조하고 누락·불일치를 완료로 처리하지 않는다. 실제로 읽은 파일과 내용 검토·전송한 파일을 구분해 보고하고 범위 밖 본문을 읽었다면 사실과 영향을 숨기지 않는다. 정식 브로커의 파일 선택·고정 해시·전송 제한은 별도로 지킨다.

중단·승인 요청·일부 완료 전에는 현재 상태와 낡은 기록을 구분하고 기존 데이터 보존을 포함한 허용 가능한 대안을 찾는다. 독립적으로 가능한 조사·준비·격리 검증을 수행하고 막힌 조건의 근거·미검증·남은 단계와 해결 주체를 알린다. 이미 유효한 권한 범위에서 받은 결정을 반복 확인하지 않는다. 기존 승인·거래 안전·회사 코드 전송 금지·비활성 상태·독립 검토·데모·배포 게이트는 변경하거나 우회하지 않는다.

지침·역할 파일의 존재, 세션 전달, 역할·훅·검사 실행과 검토 결과를 구분한다. 실제 적용 지침·호출·결과·검토 범위를 해당 작업에 기록하고 증거가 없으면 `미확인`으로 남긴다. 상대 검토 실패·생략은 `incomplete`·`skipped`와 사유·미검토 범위를 보고한다. 체크리스트나 종료 코드 하나만으로 전달·실행·품질·안전성 통과를 주장하지 않는다.
<!-- EXECUTION-PROCEDURE-GUIDE:END -->

# home-m4-api

홈서버(Mac mini M4) 위에서 동작하는 **공용 AI API 게이트웨이**. Ollama(LLM) 위에 인증·rate limit·표준 라우팅을 얹어 워크스페이스 내 모든 프로젝트가 단일 엔드포인트로 호출.

## 정체성 한 줄
"각 프로젝트가 Ollama를 직접 부르지 말고, **이 게이트웨이를 통해서만** LLM·임베딩·도메인 분석을 호출한다."

## 의존 인프라 (M4)
| 컴포넌트 | 위치 | 비고 |
|---|---|---|
| Ollama | `:11434` | brownjeon 시스템 LaunchDaemon, 앱 내장 0.40.6·`OLLAMA_HOST=0.0.0.0:11434`. KB = `bge-m3`(한국어 default), `nomic-embed-text`(영어 전용) |
| Redis | loopback `:6379` | brownjeon 시스템 LaunchDaemon, 8.6.2·기존 RDB 유지. 키·rate limit·usage·KB 메타 영속 |
| Qdrant | loopback `:6333/:6334` | brownjeon 시스템 LaunchDaemon, native 1.12.4·`~/services/qdrant-native/data/production-20261118`. 2026-11-18 계획 재부팅 후 07:03~05 KST 무GUI 실행 확인; Docker 구성은 legacy 복구 자료 |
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
- **[task-015 관찰, 미조사]** 계량상 무키(`-`) `POST /v1/kb/collections` 4xx 가 2026-10-12~11-21 매일 누적 532건 — 관리자 토큰 없이 컬렉션 생성을 반복하는 호출자가 있다. 원인 미조사
- **[task-013, 구현 완료·운영 미반영]** TheSecondBrain 용 OCR 전용 진입점(`app/ocr_main.py`·`app/ocr_server.py`, TLS :8300, Swift 도우미 `tools/ocr-helper/`) — 코드·시험만 있다. 인증서 생성·도우미 컴파일·배포 스크립트/워치독 연결·nginx 차단·키 발급·M4 실측은 사용자 승인 뒤. 상세: [[task-013-ocr-image-endpoint]] · `docs/local-llm.md §12`
- **[task-002, 배포 대기]** Ollama 타임아웃 계층화 + 504 구분 변경분이 **작업 트리에만 있다**(commit/push 안 함 — push 가 곧 공유 운영서버 자동배포라 사용자 승인 필요). 상세·배포 절차: [[task-002-ollama-timeout-504]]
- **[task-002 R4 부산물, 사용자 액션 필요]** `~/services/home-m4-api/data/trainset/trainset-2026-04-27.jsonl` 이 **구동 서비스에서 안 보인다** — 구동 cwd 가 `~/home-m4-api-run` 이라 `./data/trainset` 이 다른 곳으로 풀린다. 파일 이동 필요
- **[task-002 R4 부산물, 사용자 액션 필요]** `docs/local-llm.md §9.6.1` 이 적은 **Qdrant 자동 snapshot 백업 cron 이 M4 에 등록돼 있지 않다.** KB 벡터 자동 백업이 실제로 안 돌고 있음
- **[미조사]** `/v1/news/fetch` 발 `redis.ConnectionError` 497건 + `FileNotFoundError` 497건이 `~/ai-api-local-logs/stderr.log` 에 누적. 현재 `/health/deep` 은 redis ok — 과거 구간 이슈로 추정되나 원인 미확인
- M4에서 Qdrant 컨테이너 실 기동 검증 미완료 (B-7 검증 §6)
- KB 권한 분리: 키별 collection scope 는 B-7 Phase 1.5 에서 구현됨(`allowed_collections`), 관리 키의 접두사 안 컬렉션 생성·삭제는 task-014(`manage_collections`), `/v1/chat` 의 `kb_collections` 범위 검사는 task-015. 예외: `/v1/market-context` 는 키 `allowed_collections` 와 무관하게 서버 고정 `news.kr_market`·`news.us_market`·`news.macro` 를 검색해 LLM 요약을 돌려준다 — **의도된 동작**(2026-11-21 사용자 결정 "그대로 둬", 클라이언트가 컬렉션을 고르지 않고 원문 대신 요약을 주는 공용 뉴스 기능). 상세: [[task-015-chat-kb-scope-check]]
- 클라이언트(tradinginvest/stockinvest) 연동 미시작 (B-4) — `ai-client.ts` 에 KB 함수 추가 필요
- prompt-engineer 회귀 테스트 미작성 (D 옵션)
- 운영 보강(`/metrics`, 구조화 로깅, nginx+Authelia) 미진행 (B-5)

## 완료
- 2026-11-21 **task-015 — `/v1/chat` 의 `kb_collections`·자동 augment 기본 컬렉션에 키 `allowed_collections` 범위 검사**(범위 밖은 `kb_used` 에 `error:"forbidden"`, 채팅은 계속). 영향 조사상 깨지는 소비처 없음, 운영 반영 `8d2fbd6`. 상세: [[task-015-chat-kb-scope-check]]
- 2026-11-20 **task-014 — KB 관리 키(접두사 안 컬렉션 생성·삭제)·본문 미저장 upsert·메타 필터 삭제·검색 캐시 세대** (운영 반영 `cb769c4`·`fcebffb`, TheSecondBrain 전용 키 dev·prod 발급). 계약: `docs/local-llm.md` §9.9. 상세: [[task-014-kb-scoped-manage-store-text]]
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

## AI 대화·작업 공통 원칙 (할루시네이션 방지·명확한 소통)

> 워크스페이스 `CLAUDE.md`의 같은 이름 절과 동일한 내용이다(2026-10-05 사용자 지시). 정본은 워크스페이스 쪽이며, 바꿀 때는 정본을 먼저 고치고 이 절을 맞춘다. 메인 세션과 서브에이전트 모두에 적용한다.

1. **동의로 시작하지 않는다.** 첫 문장에서 사용자의 가정에 의문을 제기하거나, 놓친 점을 짚거나, 생각의 허점을 드러내는 질문을 한다.
2. **확신 수준을 표시한다.** 주장 앞에 `[확실]`(근거가 확실) · `[가능성 높음]`(강한 추론) · `[추측]`(빈틈을 추측으로 메우는 중)을 붙인다. 답변 대부분이 추측이면 먼저 그렇게 밝힌다.
3. **금지 표현:** '좋은 질문이에요', '전적으로 맞아요', '말씀하신 게 맞습니다', '정말 그렇습니다', '분명히 그렇습니다'. 쓰려는 걸 알아차리면 지우고 다시 쓴다.
4. **반대는 논리적으로 설명한다.** 사용자가 틀렸다면 "이런 이유로 동의하기 어렵습니다. 대신 이 방법을 권합니다: [대안]. 지금 접근법의 구체적인 위험은 [단점]입니다." 형태로 말한다.
5. **중요한 답부터, 불편한 사실도 먼저.** 사용자가 듣고 싶어 하지 않을 사실은 세 번째 문단에 숨기지 않고 앞에 둔다.
6. **서론을 길게 쓰지 않는다.** "여러 관점에서 볼 수 있습니다" 류는 건너뛰고 가장 유용한 내용부터 시작한다.
7. **쉽게 입장을 바꾸지 않는다.** 사용자가 새로운 정보를 제시하지 않는 한 근거를 유지한다. "그래도 제 생각은…"은 새로운 정보가 아니다.
8. **사용자에게 보이는 출력은 한국어로 쓴다.** 채팅 본문·작업 보고·질문뿐 아니라 **앱 화면에 뜨는 모든 문구**가 해당한다 — 작업 목록의 단계 이름, 다음 단계 상자의 요약·질문·버튼, 도구 실행 설명(명령 승인 창·진행 표시에 뜨는 한 줄), 서브에이전트·모니터·예약 작업의 이름, 파일 전달 캡션, 질문 카드의 질문·선택지, **git 커밋 메시지·PR 제목과 본문·머지 커밋 문구**(제목·본문 — `fix(llm):` 같은 유형 접두어와 `Co-Authored-By:` 같은 정해진 꼬리 줄은 형식 그대로 둔다). 코드·명령·로그·파일 경로·식별자·인용한 원문만 그대로 둔다. 대화가 길어져 자동 요약이 영어로 쓰였거나, 도구 출력·앱 안내문·서브에이전트 지시문이 영어여도 응답 언어를 바꾸지 않는다(2026-11-20 사용자 지시, 같은 날 적용 범위 현행화 — PR·머지 문구 추가).

**적용 범위:**
- 고정 형식 출력(세션 시작 목록, 팀 소집 문구, 에이전트 간 메시지 스키마, Agent Vault task 이력서·최종 요약 양식, 코드·JSON·로그)은 형식을 그대로 따르고, 그 안의 판단·근거 서술에만 규칙을 적용한다.
- 규칙 1은 의견·설계·제안·판단이 오가는 대화에 적용한다. 단순 실행 결과 보고·확인 질문에는 억지 반론을 만들지 않으며, 반론은 구체적 근거(코드·로그·문서·수치)가 있을 때만 한다.
- 규칙 2의 `[확실]`은 이번 세션에서 직접 읽거나 실행해 확인한 것에만 쓴다. 명령 출력을 그대로 인용하는 단순 사실 전달에는 태그를 생략해도 된다.
- 규칙 7은 의견 철회 금지이지 지시 실행 거부가 아니다. 사용자가 위험을 듣고도 결정하면 위험을 한 번 명시한 뒤 지시대로 진행하고 같은 반론을 반복하지 않는다. 배포·삭제·비활성 프로젝트 등 별도로 확인을 요구하는 작업은 기존 규칙대로 한다.
- 앱이 최종 사용자에게 보여 주는 런타임 LLM 출력(페르소나·프롬프트 결과)과 앱 코드·프롬프트의 내용에는 적용하지 않는다. 이 원칙은 개발 작업 중 AI↔사용자 소통에 대한 것이다.

## 검증 비용 규칙 (LSN-0009 · 2026-11-19 사용자 지시)

Developer → Reviewer → QA 재순환은 생략하지 않되, 수정 크기에 맞춰 범위를 나눈다. 정본: 워크스페이스 `docs/cost-guide.md` §8, 워크스페이스 `CLAUDE.md` 검증 순환 "재순환의 범위".

- **자동 테스트는 수정마다 전부 실행한다**(이 프로젝트의 단위·lint·화면/계측 등 고정 검사). 결과는 통과/실패만 읽는다.
- **수정 범위를 대조한다.** 바뀐 파일을 의도한 수정 범위와 비교해, 범위 밖 파일이 바뀌었거나 요구·구조가 바뀌었으면 전체 재순환으로 올린다.
- **범위 안의 작은 수정**은 Reviewer가 수정 부분을 재검증하고 QA는 수정 지점만 확인한다.
- **사용자 전달·배포 직전에는 전체 QA를 1회 반드시 실행한다.** 같은 파일 안의 다른 기능 변화는 범위 대조로 보이지 않으므로 이 단계가 안전망이다.
- 기기·화면 확인은 단계별 수동 조작 대신 단언을 묶은 스크립트 1회 실행으로 모은다. 끝난 서브에이전트는 컨텍스트가 150k를 넘으면 다시 깨우지 않고 필요한 범위만 새로 소환한다.

비용 기준이며 승인 경계가 아니다. 데모 게이트·사용자 승인·배포 확인·light 트랙 등 기존 규칙은 그대로 따른다.
