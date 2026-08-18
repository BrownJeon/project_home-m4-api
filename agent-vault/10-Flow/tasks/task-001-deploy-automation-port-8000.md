---
task_id: task-001
title: 포트 8000 표준화 + git push 자동배포 구축
status: doing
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
updated: 2026-08-18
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

### 🔴 차단 중 — M4(192.168.219.163)가 SSH로 응답하지 않음

2026-08-18 세션 중 여러 차례 확인 — 이 세션의 Bash뿐 아니라 `webhook-deploy`(실제 배포를 수행하는 인프라 호스트, Linux)가 직접 시도한 SSH도 `Connection timed out`. 세션 네트워크 제약이 아니라 M4 자체가 꺼져있거나 네트워크에서 빠진 것으로 추정. **사용자 확인: 지금 서버 상태 확인 불가, "꺼져있다"는 전제로 작업 계속.**

### ▶ M4 기동 확인되면 이어서 할 일 (순서대로, `docs/deploy-migration-runbook.md`에 정확한 커맨드 있음)

1. [ ] 사전 확인 — `ping`/`ssh ... echo ok`로 M4 응답 확인
2. [ ] `~/ai-api-watchdog.sh` 실제 원문 확보 → 이 저장소의 `scripts/ai-api-watchdog.sh`(T-014 로그 기반 추정 재구성본)와 대조·일치시키고 경고 주석 제거
3. [ ] 로컬 실행사본(`~/home-m4-api-run`)을 rsync 사본에서 독립 git clone으로 전환 (기존 8001 프로세스는 살려둔 채)
4. [ ] `deploy-home-m4-api.sh` 수동 1회 실행 → 실제 포트 전환(8001→8000). 성공 시 TradingInvest·TheCareerMng·bjj-trainning은 자동 복구
5. [ ] 곧바로 StockInvest `.env`(`AI_API_BASE`) 8001→8000 되돌리고 `pm2 restart stockinvest --update-env`
6. [ ] 검증 — no-op 커밋 push로 자동배포 확인, 4개 프로젝트 실기능 스모크테스트, `ps aux`로 프로세스 정확히 1개(포트 8000) 확인, 의도적 실패 커밋으로 롤백 경로 확인(선택)
7. [ ] (선택) 크래시루프 중인 `/Library/LaunchDaemons/com.miraclepenguin.ai-api.plist` sudo 정리

### 참고 — 함께 발견한 사실(이번 task 범위 밖, 별도 기록)

- **bjj-trainning은 이 게이트웨이의 실제 소비자**(`/v1/video/animate`, AnimateDiff) — 이전 API 인벤토리 리포트에서 "무관한 별개 서비스"로 오분류했던 것의 정정. `.env`도 8000으로 맞춰져 있어 별도 조치 불필요, 위 4단계에서 자동 복구됨.
- `HOME-SERVER_CONFIG/docs/cicd-pipeline.md`는 "Gitea Actions/act_runner" 서술이 stale — 실제 운영은 `webhook-deploy`(자체구현, PM2). 문서에 경고 주석만 추가해둠, 전체 재작성은 범위 밖.
- `/v1/video/animate` 단일요청 6.75~7분 + 게이트웨이 `--workers 1` → 그동안 다른 모든 요청 블로킹 가능 — 구조적 재정비 후보(별도 task).

## 최종 요약 (작업 완료 후 작성)
<!-- M4 재기동 후 위 체크리스트 전부 완료·검증되면 이 섹션에 사용자용 한국어 요약 작성 -->
