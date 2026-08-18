---
project: home-m4-api
updated: 2026-07-12
tags:
  - type/context
---
# 현재 상태

## 지금 상태

**🔴 진행 중(차단) — 2026-08-18 포트 8000 표준화 + git push 자동배포 구축.** → [[task-001-deploy-automation-port-8000]] 참조. NFS 소스 쪽(배포 스크립트 재작성·워치독 스크립트·마이그레이션 런북·로컬 시뮬레이션으로 검증한 버그 2건 수정)은 전부 완료·push됨. **M4가 SSH로 응답하지 않아 실제 마이그레이션(로컬 실행사본 git clone 전환 + 포트 8001→8000 전환)은 착수 못한 상태 — M4 기동 확인되는 대로 task-001 체크리스트부터 이어서 진행.**

**🔴→✅ 2026-08-09~08-10 — AI 게이트웨이가 최소 3주(7/16~8/09) 다운돼 있던 것을 StockInvest 팀이 발견·복구.**

**근본 원인이 두 겹이었다**: (1) 표면적으로는 `com.miraclepenguin.ai-api`(FastAPI)가 `~/Library/LaunchAgents`의 per-user LaunchAgent인데 맥미니에 GUI 로그인 세션이 없어 자동재시작이 아예 안 걸리는 상태였음(`KeepAlive:true`여도 로드 자체가 안 됨). (2) **더 근본적으로**: `/Library/LaunchDaemons` 시스템 데몬이나 `cron` 워치독으로 전환을 시도했으나 **세션 없는 백그라운드 프로세스는 이 프로젝트 경로(NFS 마운트 `/Users/brownjeon/NFS/...`)를 읽지도 쓰지도 못한다**(EPERM — `.venv/pyvenv.cfg` 읽기조차 실패)는 게 새로 드러남. SSH 대화형 세션에서는 항상 정상 동작(Unix 퍼미션은 전부 777로 무관) — macOS TCC/세션 기반 네트워크 볼륨 접근 제어로 추정, 정확한 메커니즘은 미확인.

**✅ 최종 해결(2026-08-10 06:12 안정성 확인 완료)**: 실행에 필요한 파일 전체(`.venv` 802MB + `app/`+`data/`)를 **로컬 디스크 `/Users/brownjeon/home-m4-api-run`으로 복사**(rsync)하고, **cron 워치독**(`~/ai-api-watchdog.sh`, crontab `* * * * *`, 이미 있던 데일리리포트 잡과 병존)이 이 로컬 사본에서 헬스체크→재기동을 담당하도록 전환. 원래 있던 `.env` 심볼릭 링크는 애초에 로컬(`/Users/brownjeon/services/home-m4-api/.env`)이라 그대로 유지됨. 2 cron 주기 동안 플래핑 없이 안정 확인.

**⚠️ 중요한 구조 변화 — 다음 세션은 반드시 인지할 것**: **소스(NFS, git 관리)와 실행 사본(로컬 `/Users/brownjeon/home-m4-api-run`)이 이제 분리돼 있다.** NFS 쪽 코드를 고쳐도 로컬 실행 사본에 다시 rsync하기 전까지는 반영되지 않는다. `~/Library/LaunchAgents/com.miraclepenguin.ai-api.plist`(구, 비활성화됨, `.bak`)와 `/Library/LaunchDaemons/com.miraclepenguin.ai-api.plist`(신규 시도, 등록은 됐으나 항상 실패해서 크래시루프 중 — 무해하나 `sudo launchctl bootout system/com.miraclepenguin.ai-api` + plist 삭제로 정리 권장)는 더 이상 실제 서비스를 담당하지 않는다. 상세 경위: StockInvest `agent-vault/10-Flow/tasks/T-014-favorites-ai-refresh-failure.md`.

**참고(2026-08-18 진행 중)**: 포트 8000 vs 8001 불일치는 [[task-001-deploy-automation-port-8000]]에서 처리 중 — 8000을 표준으로 확정, M4 기동 확인되는 대로 실제 전환 예정.

## 다음 할 일
- **[task-001 진행 중]** 로컬 실행사본 rsync→git clone 전환 + 포트 8001→8000 전환 + StockInvest `.env` 되돌리기 — M4 기동 대기 중, 상세 체크리스트는 [[task-001-deploy-automation-port-8000]] 참조
- 실패 중인 `/Library/LaunchDaemons/com.miraclepenguin.ai-api.plist` 정리(sudo 필요, 무해하나 권장) — task-001 체크리스트에 포함
- `qdrant_client` "Collection already exists" 409 — 기동 시마다 트레이스백 찍힘(무해 추정이나 idempotency 처리 필요)
- NFS(`/Users/brownjeon/NFS/...`) 세션 없는 프로세스 EPERM의 정확한 원인(TCC 메커니즘 추정) 확인은 미착수 — 필요성 낮음(우회로 해결됨)

## 열린 결정
(아직 없음)
