---
project: home-m4-api
updated: 2026-11-18
tags:
  - type/context
---
# 현재 상태

## 지금 상태

**현재 — 2026-11-18 07:52 task-012 완료.** 07:21자동백업13개를새native격리환경에실복원해13컬렉션14,109포인트전체ID/vector/payload논리데이터/schema/count와39개exacttop5검색동등을확인했다. source13해시불변·운영PID/runs/cron/script/deep전후유지·시험nativeexit0/포트해제·Tester독립QA통과. 운영은조회만·기존VM/data수정/기동없음,원본/시험자료private보존. sudo/앱버전변경/commitpush없음. → [[task-012-qdrant-backup-restore-verification]]

**task-011 완료 당시 상태 — 2026-11-18 07:25.** Qdrant 매일04:00KST·14일native snapshot 백업cron을등록하고07:21실제스케줄러호출로13개/1,663,616,512bytes·실패0/삭제0/API일치·deep정상을확인했다. 임시항목0/daily1/기존cron3개원문보존·독립QA/문서검토PASS. 다음정규실행11/19 04:00KST예정,복원/장기운용/offsite검증과구분. 서비스중단·sudo·gitcommit/push없음. 원본VM/data최소12/02 06:43:44KST보존·삭제별도승인유지. → [[task-011-qdrant-scheduled-backup]]

**task-010 완료 당시 상태 — 2026-11-18 07:08.** 중복 Ollama 정리·Ollama/Redis/Qdrant brownjeon LaunchDaemon 전환과07:02:11 계획 authrestart 뒤 무GUI 관측구간의실제기능을확인했다. 기존키 인증·실제 uncached KB검색·임베딩/생성/Metal·TTS/MPS·deep3true·독립QA/문서검토PASS. Qdrant13컬렉션14,109포인트대조·수동백업13개완료,자동백업cron은미등록. 기존node_exporter실행파일은사용자가root:wheel로정정했고동일SHA/metrics정상확인. OpenClaw는이전제외·삭제없음. 원본VM/container/data는최소2026-12-02 06:43:44KST까지보존·삭제별도승인. 정전FileVault수동해제한계유지. 앱코드/버전변경·gitcommit/push없음. 아래준비/과거상태는당시이력이다. → [[task-010-m4-service-launchdaemon-migration]]

**당시 준비 기록 — 2026-11-18 task-010.** M4 공용 서비스의 GUI 로그인 의존성을 줄이는 LaunchDaemon 이전이다. Ollama는 단일 system daemon(brownjeon·기존0.40.6·LAN 유지)으로 전환했고 실제 임베딩·생성·Metal·deep 및 독립 읽기 전용 QA를 확인했다. Redis도 동일8.6.2·RDB·loopback을 유지한 system daemon으로 전환했고 기존 API 키 인증과 독립 읽기 전용 QA를 확인했다. Qdrant는 동일스냅샷의Linux/macOS 실복원·13컬렉션13983포인트 논리데이터/검색대조를통과했고 운영설치준비까지완료했다. 사용자root설치·최종frozen전환과무GUI재부팅은남았다. **OpenClaw gateway/daily는 삭제 예정이라는 사용자 결정으로 이전에서 제외**하며 삭제·중지를 실행하지 않는다. sudo는 사용자 직접, 계정 분리 없음. → [[task-010-m4-service-launchdaemon-migration]] 참조. 아래 8월 미배포·미해결 기록은 당시 기록이며 이번 작업에서 현재 상태를 재확인한 것으로 간주하지 않는다.

**⏸ 배포 대기 — 2026-08-28 task-002.** Ollama 호출 타임아웃 계층화 + 타임아웃 504 구분 구현·감사·검증이 전부 끝났으나 **작업 트리에만 있고 commit/push 를 하지 않았다** (이 저장소는 push 가 곧 공유 운영서버 자동배포라 사용자 승인 사항). → [[task-002-ollama-timeout-504]] 참조. 배포 시 클라이언트 영향은 **타임아웃 응답이 500/502 → 504 로 바뀌는 것 하나**이고, Reviewer 가 StockInvest·TradingInvest·BJJ·VoiceVault 클라이언트 소스를 직접 대조해 아무도 상태코드로 분기하지 않음을 확인했다.


**✅ 완료 — 2026-08-19 포트 8000 표준화 + git push 자동배포 구축.** → [[task-001-deploy-automation-port-8000]] 참조. `~/home-m4-api-run`이 독립 git clone으로 전환됐고, 실제 서비스는 포트 8000에서 정상 동작 중(`git push` → `webhook-deploy` 자동배포 실측 성공, 실패 시 자동 롤백 포함). `com.miraclepenguin.ai-api` launchd는 unload·비활성화 처리(`~/Library/LaunchAgents/disabled-20260819/`).

**🔴→✅ 2026-08-09~08-10 — AI 게이트웨이가 최소 3주(7/16~8/09) 다운돼 있던 것을 StockInvest 팀이 발견·복구.**

**근본 원인이 두 겹이었다**: (1) 표면적으로는 `com.miraclepenguin.ai-api`(FastAPI)가 `~/Library/LaunchAgents`의 per-user LaunchAgent인데 맥미니에 GUI 로그인 세션이 없어 자동재시작이 아예 안 걸리는 상태였음(`KeepAlive:true`여도 로드 자체가 안 됨). (2) **더 근본적으로**: `/Library/LaunchDaemons` 시스템 데몬이나 `cron` 워치독으로 전환을 시도했으나 **세션 없는 백그라운드 프로세스는 이 프로젝트 경로(NFS 마운트 `/Users/brownjeon/NFS/...`)를 읽지도 쓰지도 못한다**(EPERM — `.venv/pyvenv.cfg` 읽기조차 실패)는 게 새로 드러남. SSH 대화형 세션에서는 항상 정상 동작(Unix 퍼미션은 전부 777로 무관) — macOS TCC/세션 기반 네트워크 볼륨 접근 제어로 추정, 정확한 메커니즘은 미확인.

**✅ 최종 해결(2026-08-10 06:12 안정성 확인 완료)**: 실행에 필요한 파일 전체(`.venv` 802MB + `app/`+`data/`)를 **로컬 디스크 `/Users/brownjeon/home-m4-api-run`으로 복사**(rsync)하고, **cron 워치독**(`~/ai-api-watchdog.sh`, crontab `* * * * *`, 이미 있던 데일리리포트 잡과 병존)이 이 로컬 사본에서 헬스체크→재기동을 담당하도록 전환. 원래 있던 `.env` 심볼릭 링크는 애초에 로컬(`/Users/brownjeon/services/home-m4-api/.env`)이라 그대로 유지됨. 2 cron 주기 동안 플래핑 없이 안정 확인.

**⚠️ 구조 변화(2026-08-19에 최종 정리됨)**: 소스(NFS, git 관리)와 실행 사본(`~/home-m4-api-run`, 이제 독립 git clone)은 분리돼 있다. **정정**: `/Library/LaunchDaemons/com.miraclepenguin.ai-api.plist`는 T-014 당시 "launchctl bootstrap이 매번 실패한다"고 기록됐었지만, 실제로는 그 이후 어느 시점부터 `running` 상태로 계속 살아있었다 — `KeepAlive:true`라 kill해도 즉시 재기동되며, NFS 옛 경로+포트 8001로 8000 서비스와 별개로 조용히 계속 돌고 있었던 게 2026-08-19 마이그레이션 도중 실측으로 드러남(사용자가 `sudo launchctl bootout` + plist 삭제로 완전 제거, 확인 완료 — `~/Library/LaunchAgents` 쪽도 이미 정리됨). 이제 launchd는 이 서비스와 완전히 무관하다. 상세 경위: StockInvest `agent-vault/10-Flow/tasks/T-014-favorites-ai-refresh-failure.md`, 이 프로젝트 `agent-vault/10-Flow/tasks/task-001-deploy-automation-port-8000.md`.

## 다음 할 일
- **[사용자 승인 필요] task-002 배포** — `git add` → commit → push 하면 webhook-deploy 가 자동 반영. 신규 env 6종은 전부 `app/config.py` 기본값이 있어 `.env` 수정 없이도 안전하다(값을 바꾸려면 `~/services/home-m4-api/.env` 직접 편집 — git 으로 안 들어간다)
- **[사용자 액션] 학습 데이터 고아화** — `~/services/home-m4-api/data/trainset/trainset-2026-04-27.jsonl` 을 `~/home-m4-api-run/data/trainset/` 으로 이동해야 구동 서비스가 본다
- **[사용자 액션] Qdrant 자동 백업 cron 부재** — `docs/local-llm.md §9.6.1` 이 적은 `0 4 * * *` 잡이 M4 crontab 에 없다. KB 벡터 자동 백업이 실제로 안 돌고 있음
- **[미조사]** `/v1/news/fetch` 발 redis ConnectionError 497건 + FileNotFoundError 497건 (별도 task 필요)
- **[미확증]** MEDIUM-1 — `kb.ping()` 의 `asyncio.wait_for` 반복 취소가 Qdrant REST 커넥션 풀에 누수를 남기는지. 로컬 `:memory:` 모드로는 재현 불가(HTTP 풀 자체가 없음)라 테스트를 skip 처리했다. 운영 실측 필요
- `qdrant_client` "Collection already exists" 409 — 기동 시마다 트레이스백 찍힘(무해 추정이나 idempotency 처리 필요)
- NFS(`/Users/brownjeon/NFS/...`) 세션 없는 프로세스 EPERM의 정확한 원인(TCC 메커니즘 추정) 확인은 미착수 — 필요성 낮음(우회로 해결됨)

## 열린 결정
(아직 없음)
