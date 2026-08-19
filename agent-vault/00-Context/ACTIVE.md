---
project: home-m4-api
updated: 2026-07-12
tags:
  - type/context
---
# 현재 상태

## 지금 상태

**✅ 완료 — 2026-08-19 포트 8000 표준화 + git push 자동배포 구축.** → [[task-001-deploy-automation-port-8000]] 참조. `~/home-m4-api-run`이 독립 git clone으로 전환됐고, 실제 서비스는 포트 8000에서 정상 동작 중(`git push` → `webhook-deploy` 자동배포 실측 성공, 실패 시 자동 롤백 포함). `com.miraclepenguin.ai-api` launchd는 unload·비활성화 처리(`~/Library/LaunchAgents/disabled-20260819/`).

**🔴→✅ 2026-08-09~08-10 — AI 게이트웨이가 최소 3주(7/16~8/09) 다운돼 있던 것을 StockInvest 팀이 발견·복구.**

**근본 원인이 두 겹이었다**: (1) 표면적으로는 `com.miraclepenguin.ai-api`(FastAPI)가 `~/Library/LaunchAgents`의 per-user LaunchAgent인데 맥미니에 GUI 로그인 세션이 없어 자동재시작이 아예 안 걸리는 상태였음(`KeepAlive:true`여도 로드 자체가 안 됨). (2) **더 근본적으로**: `/Library/LaunchDaemons` 시스템 데몬이나 `cron` 워치독으로 전환을 시도했으나 **세션 없는 백그라운드 프로세스는 이 프로젝트 경로(NFS 마운트 `/Users/brownjeon/NFS/...`)를 읽지도 쓰지도 못한다**(EPERM — `.venv/pyvenv.cfg` 읽기조차 실패)는 게 새로 드러남. SSH 대화형 세션에서는 항상 정상 동작(Unix 퍼미션은 전부 777로 무관) — macOS TCC/세션 기반 네트워크 볼륨 접근 제어로 추정, 정확한 메커니즘은 미확인.

**✅ 최종 해결(2026-08-10 06:12 안정성 확인 완료)**: 실행에 필요한 파일 전체(`.venv` 802MB + `app/`+`data/`)를 **로컬 디스크 `/Users/brownjeon/home-m4-api-run`으로 복사**(rsync)하고, **cron 워치독**(`~/ai-api-watchdog.sh`, crontab `* * * * *`, 이미 있던 데일리리포트 잡과 병존)이 이 로컬 사본에서 헬스체크→재기동을 담당하도록 전환. 원래 있던 `.env` 심볼릭 링크는 애초에 로컬(`/Users/brownjeon/services/home-m4-api/.env`)이라 그대로 유지됨. 2 cron 주기 동안 플래핑 없이 안정 확인.

**⚠️ 구조 변화(2026-08-19에 최종 정리됨)**: 소스(NFS, git 관리)와 실행 사본(`~/home-m4-api-run`, 이제 독립 git clone)은 분리돼 있다. **정정**: `/Library/LaunchDaemons/com.miraclepenguin.ai-api.plist`는 T-014 당시 "launchctl bootstrap이 매번 실패한다"고 기록됐었지만, 실제로는 그 이후 어느 시점부터 `running` 상태로 계속 살아있었다 — `KeepAlive:true`라 kill해도 즉시 재기동되며, NFS 옛 경로+포트 8001로 8000 서비스와 별개로 조용히 계속 돌고 있었던 게 2026-08-19 마이그레이션 도중 실측으로 드러남(사용자가 `sudo launchctl bootout` + plist 삭제로 완전 제거, 확인 완료 — `~/Library/LaunchAgents` 쪽도 이미 정리됨). 이제 launchd는 이 서비스와 완전히 무관하다. 상세 경위: StockInvest `agent-vault/10-Flow/tasks/T-014-favorites-ai-refresh-failure.md`, 이 프로젝트 `agent-vault/10-Flow/tasks/task-001-deploy-automation-port-8000.md`.

## 다음 할 일
- `qdrant_client` "Collection already exists" 409 — 기동 시마다 트레이스백 찍힘(무해 추정이나 idempotency 처리 필요)
- NFS(`/Users/brownjeon/NFS/...`) 세션 없는 프로세스 EPERM의 정확한 원인(TCC 메커니즘 추정) 확인은 미착수 — 필요성 낮음(우회로 해결됨)

## 열린 결정
(아직 없음)
