---
task_id: task-011
title: Qdrant 일별 자동 백업 등록·실제 cron 실행 검증 완료
status: done
waiting: []
roles_involved: [leader, reviewer, tester]
related_tasks: [task-010, task-002]
tags:
  - type/task
  - domain/infra
  - domain/operations
  - domain/qdrant
aliases:
  - Qdrant 자동 백업
  - qdrant-scheduled-backup
execution_context:
  schema_version: 1
  origin_tool: codex
  current_tool: codex
  current_procedure: codex_scoped
  current_scope: "Codex가 기존 M4 native script를 재사용해 brownjeon 매일04시KST cron 등록·실제스케줄러1회호출/새13snapshot 검증·임시항목제거·독립QA/문서정정을직접완료. 앱코드/버전·gitpush·계정/SSH/pf/OpenClaw/키서버변경·sudo실행없음. old자산보존조건유지. 사용자 후속 승인으로 이 task-010~012 범위만 선별 commit/push·원격/운영 결과 확인을 추가 수행한다."
  last_event_id: exec-005
roadmap: none
roadmap_reason: "기존 Qdrant 백업 스크립트의 운영 스케줄 등록과 실제 실행 확인"
created: 2026-11-18
updated: 2026-11-18
---

# task-011 — Qdrant 자동 백업

## 실행 도구·절차 이력

| 이벤트 ID | 시각(KST) | 사건 | 이전 → 현재 담당 / 절차 | 범위·남은 일 | 근거 |
|---|---|---|---|---|---|
| exec-001 | 2026-11-18 07:16 | start / readonly preflight | 없음 → codex / codex_scoped | 기존 runtime 재사용·일별04:00 cron 등록·실제 cron 실행 검증·문서 정정. 실제 등록 전. | 사용자 자동백업 등록/실행 요청,07:15:24 사전 SSH 직접 조회. |
| exec-002 | 2026-11-18 07:19 | cron registered / real scheduler check pending | codex → codex / codex_scoped | daily04시와07:21일회검증항목등록확인. 기존3개보존·cronlogregularUID501/0600선준비. 실제실행/임시제거/결과검증은남음. | 등록직전SHA검사·개인crontab비권한설치·07:19:44별도읽기전용재조회. sudo없음. |
| exec-003 | 2026-11-18 07:23 | real cron execution PASS / temporary schedule removed | codex → codex / codex_scoped | 07:21 실제cron계보·새13snapshot/1.66GB·API일치·13/0/0/deepPASS. 임시0/daily1/기존3항목바이트보존. 독립QA PASS·문서정리중. | 메인cronwatch/receipt직접결과,Tester07:22독립읽기전용. child종료코드미수집·첫04시정규회차미래와구분. |
| exec-004 | 2026-11-18 07:25 | scheduled backup verification / complete | codex → codex / codex_scoped | daily1/임시0/기존3cron보존·실제cron호출13개성공/삭제0·API일치·deep/독립QA·문서검토완료. 요청범위완료. | 07:21메인실행·07:22Tester·Reviewer정적PASS·운영문서diffcheck. 첫04시정규회차11/19미래·childwait종료코드/복원미검증구분. |
| exec-005 | 2026-11-18 08:06 | scoped commit/push authorized | codex → codex / codex_scoped | 사용자 요청으로 task-010~012 관련 변경만 최신 원격 main 기준에 선별 공개한다. 기능 완료 상태는 보존. 별도 역할/정책/훅·로컬 미푸시 타 작업 커밋 제외. | 사용자 최신 commit/push 요청. 원격 기준 ddeb9427, 원본 로컬 HEAD fe35c4b는 그대로 보존. |

## 목표와 승인 경계

- 사용자: Qdrant 자동 백업도 등록하고 실제 실행까지 확인. 운영 변경 사전 고지·필요 sudo 사용자 직접.
- 기존 운영 문서의 매일04:00 KST와14일 native snapshot 보존을 재사용한다. brownjeon 개인 crontab을 비권한으로 변경하며 기존3개 active 항목은 그대로 보존한다.
- 상시 항목1개와 스케줄러 실제 실행 증명을 위한 임시1회 항목을 등록한다. 실제 실행 확인 후 임시 항목은 제거한다. 서비스 중지·앱/모델/키/포트/계정/SSH/pf/OpenClaw/키서버 변경·gitcommit/push 없음.
- snapshot 생성 중 수 초 디스크 I/O가 추가된다. 기존 native script의14일 정리만 허용하며 oldVM/container/data·migration-task-010 보호 자료 삭제는 금지다. old자산 최소2026-12-02 06:43:44KST까지 보존·이후삭제별도승인 조건 유지.
- 운영 사전 고지: 매일04시·14일 보존·임시 검증 항목·IO영향·서비스 중단 없음·sudo불필요·되돌리기는이번항목만제거. 사용자 요청으로 승인된 등록을 반복 질문하지 않는다.

## 관련 과거 이력 요약

- [[task-010-m4-service-launchdaemon-migration]] — native1.12.4 전환·무GUI 계획재부팅·기능 완료. runtime `~/services/qdrant-native/backup_qdrant.sh` SHA f60d218baee21be5ac9597db21ddf0ee29ab1681aac06d8d408d9aac4c7619c3, 수동06:43 백업13개성공. 자동스케줄은미등록이었다.
- [[task-002-ollama-timeout-504]] — 과거 R4에서 백업 cron 부재를 발견·기록했다. 이전 기록만으로 실제 자동 실행을 주장하지 않고 이번에 등록과 새 실행을 확인한다.

## 변경·검증 계획

- crontab -l 원문은 M4의 private0700 디렉터리에0600 백업하고 값·기존명령 전체를 출력하지 않는다. 최초 SHA ed93f0617f326f3f4d8d5eed055f2afc66b7a348079908cd8e9cc490db69d06b와설치직전/사후비교로타변경을보존한다.
- daily 명령: `/usr/bin/env PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin /bin/bash /Users/brownjeon/services/qdrant-native/backup_qdrant.sh` + privatecronlog리다이렉션, 고유 task-011 marker. 매일 `0 4 * * *`.
- 다음 몇 분 안에 같은 명령을 실행할 일회 날짜/시각 항목을 추가한다. cron→shell→backup 부모관계와시작/완료 로그offset·snapshot 증가·성공/실패/정리카운터·private권한을 관측한다. 직접 수동 실행을 cron 성공으로 표시하지 않는다.
- 실행 전 runtime SHA/mode·Qdrant정상·native14일초과파일없음·여유공간254,873,825,280bytes·KST+0900·cronPID291·기존백업항목0을확인했다. 기존snapshot13개/1,663,616,512bytes.
- 완료 뒤 임시 marker만 현재 crontab에서 제거하고 daily1개·기존3개보존을확인한다. 실패 시 동작/기존설정 보존 상태를 보고하고 이번 marker만 제거해 복구 가능하다. 이전 전체 crontab을 무조건 덮어쓰는 롤백은 하지 않는다.
- 새 snapshot13개·생성시각/크기·Qdrant스냅샷목록·job정상/deep를 확인한다. 복원시험은 이전task의별도결과이며이번자동백업에서새복원시험을했다고쓰지않는다.

## 메인 기록

- [2026-11-18 07:16][codex] 읽기전용 사전 확인: cron active3/backup0·runtime SHA f60d... owner501/0700·KST+0900·native13개/14일초과0·deep3true·oldVM/data존재. 실제등록은아직없다.

- [2026-11-18 07:19][codex] 사전고지한비권한cron설치를실행했다. 원문은M4backup-task-011/에0600보존,기존SHA동일재확인후daily0 4/임시7:21항목등록. cronlog는등록전에O_NOFOLLOW regular/UID501/0600확인(Reviewer요건반영). 별도07:19:44조회에서daily1/임시1·로그권한을확인했다. 아직실제cron실행성공을주장하지않는다.

- [2026-11-18 07:23][codex] 07:21 cron→sh→bash(UID501)계보를실시간관측했고07:21:08.443709새로그summary13/0/0·새snapshot13/1663616512bytes·API13파일크기일치·기존13identity/size/mtime보존·deep3true를확인했다. try/finally로임시marker만제거,최종daily1/임시0·기존원문바이트보존. 원문/receipt는M4backup-task-011/0700/0600. child실제wait종료코드는수집하지않았고outer0을child0으로쓰지않는다. 11/19 04시정규회차는미래이며이번검증은같은명령의실제cron호출이다.
- [2026-11-18 07:23][codex] Tester07:22별도readonlyQA PASS: 현재cron/파일API26개/스크립트·로그권한/기존VMdata/deep정상,실시간계보는mainreceipt대조와구분. 현재운영반영은완료했고문서/최종정적검토를정리중이다.

## Reviewer 기록

## QA 기록


## QA 기록 — 실제 예약 백업 후 독립 확인

- [2026-11-18 07:23][tester/codex] task-011 독립 읽기 전용 QA **PASS**(07:22:15~49 KST, 기존 home_ubuntu→M4 SSH, BatchMode·StrictHostKeyChecking=yes). 현재 crontab은 private final 기록과 바이트 일치하고 before 기록의 모든 기존 행이 그대로 보존됐다. 04:00 daily 백업 항목 1개·임시 marker 0개·전체 active 4개. runtime은 일반 파일 UID501/0700, SHA `f60d218baee21be5ac9597db21ddf0ee29ab1681aac06d8d408d9aac4c7619c3` 일치, backup/cron log는 일반 파일 UID501/0600이었다. 예약 내용 원문은 출력하지 않았다.
- [2026-11-18 07:23][tester/codex] Qdrant snapshot API와 디스크는 총 26개, 06:43 기존 13개와 07:21 신규 13개가 각각 1,663,616,512 bytes이고 26개 모두 API size와 파일 크기가 일치했다. 기존 파일의 내용 해시는 이 역할이 비교하지 않았으며 보존 여부는 존재·크기와 영수증의 이전 snapshot 불변 기록을 구분한다. backup log 마지막 카운터는 13 성공/0 실패/0 정리, `/health/deep` 세 항목 true이고 old VM/data 디렉터리도 존재했다.
- [2026-11-18 07:23][tester/codex] private 실행 영수증에 07:21:08 완료·신규13/기존13 보존·API 확인13 및 cron UID0→sh UID501→bash UID501 계보가 기록돼 있음을 확인했다. 이는 메인의 당시 실측 기록 대조이며 tester가 당시 프로세스를 직접 본 것은 아니다. backup 프로세스 종료코드는 확인하지 않았고 외부 확인 명령의 성공을 cron job exit0으로 해석하지 않는다. 새 백업 실행·서비스/cron 설정 변경·sudo·키/컬렉션 내용 조회는 하지 않았으며 실제 복원은 이 QA에서 수행하지 않았다.

## Leader 기록 — 운영문서 정정

- [2026-11-18 07:23 KST][leader/codex] 메인이 전달한 실제 daily 등록·07:21 동일 명령의 cron 호출 성공을 README 현재 백업 문단과 local-llm §9.6.1에 반영했다. 기존 06:43 수동 이력은 보존하고, 정규 04시 첫 실행은 2026-11-19 예정으로 구분했다. 두 로그·임시 marker 제거·기존 cron 보존·고유 daily 행만 제거하는 복구·native 14일 정리와 old 자산 보존/삭제 별도 승인을 기록했다. git diff --check 및 등록 명령/예정 시각/로그 구분 정적 확인을 통과했다. 본 역할은 SSH·운영·스크립트 변경·commit/push를 수행하지 않았으며 공통 metadata/상태/보드를 변경하지 않았다.

## 완료 기록 (메인 세션)

- [2026-11-18 07:25][codex] 실제cron실행/산출물/원본snapshot보존/deep·임시항목제거·일별1개/기존cron보존을완료했다. Tester독립현재상태QA와Reviewer신규검증문서정적PASS·Leader운영문서정정완료를수신했다. 상세는 docs/verification/task-011/qdrant-scheduled-backup-20261118.md. 첫정규04시11/19미래와실제임시시각cron호출을구분하며자동실행1회만으로장기운용/복원/offsite/실패알림까지완료로확대하지않는다. taskdone/대기없음,서비스중단/sudo/commitpush없음.

## 최종 요약 (사용자용 — Leader)

### [task-011] Qdrant 일별 자동 백업

- **상태**: ✅ 완료.
- **무엇이 바뀌었나**: brownjeon cron에매일04:00KST native snapshot 백업1개를등록했다. 기존14일기준보존·native내정리만유지하고기존cron3개/oldVM·data보존조건을유지했다.
- **배포**: ✅ M4 운영cron직접반영·2026-11-18 07:21 실제호출검증완료. 앱코드/버전변경·gitcommit/push없음. 같은반영의다른작업: 없음.
- **AI 가 검증한 것**: cron→sh→bash사용자계보·성공13/실패0/삭제0·새snapshot13개1663616512bytes·QdrantAPI일치·기존snapshot13개보존·deep3true·임시0/daily1/기존cron원문보존. 독립readonlyQA·문서정적검토PASS. 검증 못 한 것: 첫정규04시회차(2026-11-19 04:00KST예정)·cronchild wait종료코드·새복원시험·장기운용.
- **👉 사용자가 확인할 것**: 없음.
- **👉 사용자가 결정할 것**: 없음.
- **남은 일**: 이번요청범위없음.
- **이슈·위험**: 같은M4디스크의snapshot이며외부사본은아니다. oldVM/container/data는최소2026-12-02 06:43:44KST까지보존·이후에도삭제별도승인. 되돌리기는현재crontab의고유dailymarker1줄만제거해타항목보존. 문서는미커밋·미push,앱배포없음.

## 후속 공개 범위 — 2026-11-18 08:06 KST

- 사용자가 task-010~012 변경만 commit/push하도록 명시했다. 원격 main 기준 `ddeb9427`의 별도 관리 worktree에서 관련37개 파일을 선별한다. 기존 로컬 미푸시 `fe35c4b`(ISS-0002)와 별도 정책·역할·훅 변경은 포함하지 않는다.
- 공용 CLAUDE.md는 인프라 표3행만 선택한다. 새 AGENTS.md는 기존 별도 정책 본문과 섞인 미추적 파일이어서 공개 대상에서 제외하고 동일 인프라 정정은 CLAUDE.md에 포함한다. 원본 작업 트리와 index는 보존한다.
- 위 최종 요약의 미커밋·미push는 기능 검증 종료 당시 이력이다. 이번 공개는 사용자 승인 범위에서 QA 후 수행하며, 실제 원격 SHA·webhook·운영 기능 결과는 M4 private `/Users/brownjeon/services/home-m4-api/publication-task-010-012-20261118.json` 영수증에 별도로 남긴다.
- 애플리케이션 코드·의존성·표시 버전은 기존 릴리스 그대로다. push의 자동배포로 API가 재기동될 수 있으며 실패 시 기존 배포 스크립트의 자동 롤백 경로를 따른다. 수동 재기동·sudo·기존 VM/data 정리는 수행하지 않는다.
