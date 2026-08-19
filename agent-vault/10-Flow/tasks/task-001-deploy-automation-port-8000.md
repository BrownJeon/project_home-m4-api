---
task_id: task-001
title: 포트 8000 표준화 + git push 자동배포 구축
status: done
roles_involved: [leader]
related_tasks: []
tags:
  - type/task
  - domain/deploy
aliases:
  - 배포자동화
  - deploy-automation
  - 포트 8000 표준화
  - 8001→8000 전환
created: 2026-08-18
updated: 2026-08-19
---

## 목표 (Leader 작성)

`git commit`(push)만으로 자동배포되는 구조를 만들고, 그 전제로 게이트웨이 표준 포트를 8000으로 확정한다(2026-08-09~10 T-014 다운타임 복구 때 임시로 8001로 바뀐 걸 되돌림). 사용자 지시(요약): "8000 포트로 처리된 이력 조사 → 모든 API를 8000으로 통일 → 그 위에서 배포 자동화 진행". 이후 사용자 재확인: "지금 서버상태 확인 불가 — API서버 꺼져있다는 전제로 작업하고, 재기동 후 후처리 진행".

## 관련 과거 이력 요약

이 프로젝트 자체 vault엔 이전 task가 없음(첫 task). 다만 이번 작업의 직접적 배경은 **StockInvest** 프로젝트 vault의 `T-014-favorites-ai-refresh-failure.md`(2026-08-09, status: done) — 3주 다운타임 발견·복구, launchd가 세션 없는 백그라운드 프로세스에서 NFS 마운트에 EPERM 나는 근본원인 확정, 로컬 실행사본(`~/home-m4-api-run`)+cron 워치독 전환 결정. 이 task는 그 복구의 후속 정리(포트 되돌리기 + 배포 자동화 정식화)에 해당한다. (다른 프로젝트 vault라 위키링크 대신 파일명으로만 참조.)

## Leader 지시사항 — 진행 상황 및 재개 체크리스트

이번 세션은 서브에이전트 팀을 소집하지 않고 leader 역할을 겸해 직접 진행했다(단일 세션, 조사→계획→구현→검증 전부 leader 수행).

### ✅ 완료 (NFS 소스, 전부 push 완료)

| 커밋 | 내용 |
|---|---|
| `fa3fbf9` | `deploy-home-m4-api.sh` 재작성(launchd 경로 제거, 독립 git clone 기반, 포트 8000), `.gitignore` 정리 + 잘못 커밋되던 로그 추적 해제, 죽은 launchd plist 삭제, `scripts/ai-api-watchdog.sh` 기준선 추가, README/CLAUDE.md 배포 섹션 갱신 |
| `6316fd5` | `docs/deploy-migration-runbook.md` 추가(M4 재기동 후 실행할 정확한 단계별 절차) |
| `8f621fe` | 로컬 시뮬레이션(mock uvicorn/pip)으로 배포 스크립트를 실제 실행해 버그 2건 발견·수정: (1) 락 파일디스크립터가 백그라운드 프로세스에 상속돼 배포 후 flock이 영원히 안 풀리는 버그 — `200>&-`로 수정 (2) pkill 직후 고정 sleep만으로는 포트 해제가 보장 안 돼 재기동 실패 가능 — `stop_matching()`으로 실제 프로세스 종료를 폴링 후 재기동하도록 수정. 검증 시나리오: 정상배포/연속배포/완전실패+롤백실패/`git clean -fdx` 데이터보존/워치독-배포 락 조율/macOS `mkdir` 락 폴백 — 전부 통과 |

### ✅ 차단 해소 — M4 IP 재할당(192.168.219.163→192.168.219.100) 이후 SSH 응답 확인 (2026-08-19)

2026-08-18 세션 당시 SSH `Connection timed out`이던 원인은 M4 다운이 아니라 **IP 재할당**이었던 것으로 확인됨. 워크스페이스 전체 IP 정보를 163→100으로 갱신하는 작업(전 프로젝트 `.env`/소스 fallback/nginx `api.*` proxy_pass/prometheus 타겟/실제 배포스크립트 `MAC_HOST` 포함)이 완료된 뒤, `ssh -o BatchMode=yes brownjeon@192.168.219.100 "echo SSH_OK"` 재시도 결과 정상 응답 확인. 이제 M4는 살아있고 네트워크상 정상 도달 가능하다.

### ✅ 전부 완료 (2026-08-19, M4 SSH 라이브 세션에서 직접 실행·검증)

1. [x] 사전 확인 — SSH 응답 확인
2. [x] `~/ai-api-watchdog.sh` 실제 원문 확보·대조 — `.venv/bin/python3.14 -m uvicorn`(직접 바이너리 아님) + 로그는 `~/ai-api-local-logs/`(리포 `logs/` 아님) + 락/graceful-stop 원래 없었음(원본이 기존 프로세스 안 죽이고 무조건 새로 띄워 좀비 프로세스 누적되는 걸 M4에서 실측 확인 — PID 두 개가 동시에 8001을 참칭 중이었음, 정리함). `scripts/ai-api-watchdog.sh`를 실측값에 맞게 수정 + `~/ai-api-watchdog.sh`를 심볼릭 링크로 교체
3. [x] `~/home-m4-api-run`을 독립 git clone으로 전환 — `.env`/`.venv`/`data`/`logs` 무손실 보존 확인
4. [x] `deploy-home-m4-api.sh` 실행 → 포트 8001→8000 전환 성공(`>>> OK sha=e5d7d66 port=8000`). **도중 발견**: `requirements.txt`가 Python 3.14용 사전빌드 wheel이 없는 구버전(`pydantic==2.10.3` 등)을 핀 하고 있어 최초 배포가 실패(`pydantic-core` Rust 빌드가 PyO3 3.14 미지원) — M4에 실제 설치돼 동작 중이던 버전으로 `requirements.txt` 갱신(commit `e5d7d66`) 후 재시도해 성공
5. [x] StockInvest `.env` 8001→8000 되돌리고 `pm2 restart stockinvest --update-env` — `/api/health` 정상(`safetyStatus: green`) 확인
6. [x] 검증 — webhook-deploy 로그 `>>> OK` 확인, `ps aux`로 8000 프로세스 정확히 1개 확인, TradingInvest/TheCareerMng/bjj-trainning은 `.env`가 이미 8000이라 별도 조치 없이 자동 복구
7. [x] 죽은 `com.miraclepenguin.ai-api` launchd 정리 — `~/Library/LaunchAgents` 쪽은 unload+`disabled-20260819/`로 이동. `/Library/LaunchDaemons` 쪽 시스템 데몬(sudo 필요)도 **사용자가 직접 `sudo launchctl bootout` + plist 삭제로 완전 제거**, `ps aux`/`launchctl list` 재확인으로 완전히 깨끗해진 것 확인(2026-08-19)

**추가로 발견·수정**(이번 task 실행 중 확장): bjj-trainning의 `classVideoService.js`/`chainAiVideoGenerator.js` `AI_API_BASE` 폴백 기본값도 `:8001`→`:8000`으로 수정(commit `328fe29`, bjj-trainning repo).

**해결됨 — 8001 미스터리 프로세스의 진짜 원인**: 마이그레이션 도중 8001에 프로세스가 계속 재생성되는 걸 관찰, 처음엔 다른 세션의 수동 개입으로 추정했으나 실측 결과 **`/Library/LaunchDaemons/com.miraclepenguin.ai-api.plist`(시스템 LaunchDaemon)가 `KeepAlive:true`로 계속 `running` 상태**였던 게 진짜 원인 — T-014는 이게 "launchctl bootstrap 매번 실패"라 기록했지만 그 이후 어느 시점부터 실제로 성공해서 계속 돌고 있었음(NFS 옛 경로 + 포트 8001 하드코딩). 사용자가 `sudo launchctl bootout` + plist 삭제로 완전 제거, `ps aux`에 8000 프로세스 1개만 남는 것까지 확인 완료. 8000 서비스 자체엔 이 기간 내내 영향 없었음(포트 상이, 충돌 없음). 상세: `docs/deploy-migration-runbook.md`.

### 참고 — 함께 발견한 사실(이번 task 범위 밖, 별도 기록)

- **bjj-trainning은 이 게이트웨이의 실제 소비자**(`/v1/video/animate`, AnimateDiff) — 이전 API 인벤토리 리포트에서 "무관한 별개 서비스"로 오분류했던 것의 정정. `.env`도 8000으로 맞춰져 있어 별도 조치 불필요, 위 4단계에서 자동 복구됨.
- `HOME-SERVER_CONFIG/docs/cicd-pipeline.md`는 "Gitea Actions/act_runner" 서술이 stale — 실제 운영은 `webhook-deploy`(자체구현, PM2). 문서에 경고 주석만 추가해둠, 전체 재작성은 범위 밖.
- `/v1/video/animate` 단일요청 6.75~7분 + 게이트웨이 `--workers 1` → 그동안 다른 모든 요청 블로킹 가능 — 구조적 재정비 후보(별도 task).

## 최종 요약 (작업 완료 후 작성)

M4 API 게이트웨이의 포트를 표준값인 8000으로 되돌리고, "git push만 하면 자동 배포되는" 구조를 실제로 완성했습니다. 예전엔 배포 스크립트가 죽은 launchd를 가정하고 있어서 push할 때마다 조용히 실패하며 서비스를 오히려 죽이는 상태였는데, 이제는 로컬 독립 git clone 기반으로 재작성해 실제로 동작을 확인했습니다(배포 실패 시 자동으로 이전 버전으로 롤백되는 안전장치도 포함).

작업 도중 두 가지를 추가로 발견해 고쳤습니다: (1) `requirements.txt`가 오래된 버전을 고정해놔서 최신 Python에서 배포가 실패하던 것 (2) 이미 죽었다고 알려졌던 옛 launchd 서비스가 사실은 여전히 등록된 채 계속 재시작을 시도하고 있던 것. TradingInvest·TheCareerMng·bjj-trainning은 이미 8000을 보고 있어 별도 조치 없이 자동 복구됐고, StockInvest만 설정을 8000으로 되돌려 재시작했습니다.

작업 중 포트 8001에 정체불명의 프로세스가 계속 되살아나는 일이 있었는데, 추적해보니 T-014 때 "항상 실패한다"고 기록했던 시스템 launchd 서비스가 사실은 그 이후 계속 살아서 돌고 있었던 것이었습니다. 사용자가 직접 sudo로 완전히 제거해 지금은 8000 프로세스 하나만 깨끗하게 남았습니다 — 실제 서비스(8000)에는 이 기간 내내 영향 없었습니다.
