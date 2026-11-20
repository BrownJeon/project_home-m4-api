---
task_id: task-012
title: Qdrant 자동 백업 격리 복원·데이터/검색 검증 완료
status: done
waiting: []
roles_involved: [leader, developer, reviewer, tester]
related_tasks: [task-010, task-011]
tags:
  - type/task
  - domain/infra
  - domain/operations
  - domain/qdrant
aliases:
  - Qdrant 자동백업 복원 검증
  - qdrant-backup-restore-verification
execution_context:
  schema_version: 1
  origin_tool: codex
  current_tool: codex
  current_procedure: codex_scoped
  current_scope: "Codex가 자동백업collection snapshot13개를새native격리환경에복원해14109전체포인트논리데이터/39검색대조·원본사후SHA·운영가드·정상시험종료·독립QA/문서정정을직접완료. 운영은조회만·서비스/cron·기존VM/data변경없음. sudo/앱배포/commitpush없음. 사용자 후속 승인으로 이 task-010~012 범위만 선별 commit/push·원격/운영 결과 확인을 추가 수행한다."
  last_event_id: exec-004
roadmap: none
roadmap_reason: "기존 자동백업 산출물의 격리 복원·데이터와 검색 검증"
created: 2026-11-18
updated: 2026-11-18
---

# task-012 — 자동 백업 복원 검증

## 실행 도구·절차 이력

| 이벤트 ID | 시각(KST) | 사건 | 이전 → 현재 담당 / 절차 | 범위·남은 일 | 근거 |
|---|---|---|---|---|---|
| exec-001 | 2026-11-18 07:30 | start / readonly preflight | 없음 → codex / codex_scoped | 07:21자동생성collection snapshot13개를새격리경로로복사·복원해전체데이터/검색대조. 구현/검토/실행남음. | 사용자요청·07:29:55직접preflight. |
| exec-002 | 2026-11-18 07:47 | guarded helper QA PASS / isolated recovery started | codex → codex / codex_scoped | 초기helper사전QA결함6건수정,SHAc65c0c8601a1cf13d0a83049210cae0e55737d1401b4dbe29891bbdbe9049234의Reviewer/TesterPASS뒤M4staging/--execute시작. 현재새work에서collection복원중,운영변경없음. | 07:46QA/07:47stages recover실측. native data/config/inputs모두새work. |
| exec-003 | 2026-11-18 07:52 | isolated restore/data/search PASS / complete | codex → codex / codex_scoped | 07:47:59 resultpassed·13col14109·39/39검색·source13사후SHA/identity동일·운영guard동일·nativeexit0/clean/forcedfalse. Tester07:49독립현재상태·재해시QA/문서완료. 요청범위완료. | M4private result/comparison/stages 직접결과·별도Tester현재조회. 운영서비스/cron/oldVMdata쓰기·sudo/commitpush없음. |
| exec-004 | 2026-11-18 08:06 | scoped commit/push authorized | codex → codex / codex_scoped | 사용자 요청으로 task-010~012 관련 변경만 최신 원격 main 기준에 선별 공개한다. 기능 완료 상태는 보존. 별도 역할/정책/훅·로컬 미푸시 타 작업 커밋 제외. | 사용자 최신 commit/push 요청. 원격 기준 ddeb9427, 원본 로컬 HEAD fe35c4b는 그대로 보존. |

## 목표와 승인·보호 경계

- 사용자 요청: 자동 백업 생성 스냅샷도 격리 환경에 복원해 데이터·검색 정상 확인. 운영 서비스와 기존 VM·데이터는 건드리지 않는다.
- 운영은 Qdrant 읽기전용 GET 및 count/scroll/search POST만 사용한다. 운영 PUT/DELETE/PATCH·snapshot 생성·process signal·launchctl변경·cron수정·Docker/Colima기동·oldVM/storage접근/복사/삭제 금지. gateway endpoint/config도변경하지않는다.
- 이번자동백업은컬렉션별13개다. task-011실제cron receipt target07:21:00~완료07:21:08의파일mtime/API목록으로각컬렉션1개를선택한다. source13개총1,663,616,512bytes. 원본은읽기만하고private새work로복사해SHA/identity검증한다.
- M4새전용0700시험디렉터리와loopback16333/16334만사용. storage/snapshots/config/log는전부새work내부로고정,명시적temp_path없음. 운영final-verify설정은data가production경로여서그대로재사용하지않는다.
- native1.12.4동일바이너리·65536nofile·nice10·순차복원/조회·응답/포인트/시간상한을사용. 기존VM은기동하지않는다. 추가I/O/메모리는있지만운영재시작없음. 자기PopenPID만TERM/정상종료확인하고포트해제를검증한다. 시험자료는private보존,임의삭제없음.
- 데이터 비교는검증시점의운영읽기전용결과와각복원컬렉션의전체ID/vector/payload논리digest·schema·exactcount를대조한다. 동시쓰기에따른시점차이가있으면복원실패로자동단정하거나운영을멈추지않는다. 스냅샷집합전체DB/Redis원자성보장은이번목표가아니다.
- 비밀·컬렉션명·payload/vector/검색본문출력금지. 외부결과는개수·해시식별자·성공여부,원문증거는M4private0600만.

## 관련 과거 이력

- [[task-011-qdrant-scheduled-backup]] — 매일04:00KST등록·07:21실제cron으로13snapshot/1.66GB성공. 새복원시험은미실행이었다.
- [[task-010-m4-service-launchdaemon-migration]] — native1.12.4전환·복원호환성/논리비교·무GUI완료. 비교모듈SHA91215b1eb9d04635060af581cb9f061823734f9feee68dc82d1db4ca7dea8939의순수inventory/search기능을재사용하되Docker/main운영로직은호출하지않는다.

## 검증 기준

- 자동생성source13개증거·복사SHA·private권한·원본사후불변.
- 복원13개green·exactcount14,109(검증시점기준)·전체논리ID/vector/payload및schema일치.
- 모든컬렉션저장벡터최대3개씩총39질의의exact top5검색동등(1e-5·경계동점허용). gateway설정/LLM임베딩호출없음.
- 운영3개job PID/runs와cron원문불변·deep·oldVM/data비변경경계,시험PID정상종료·16333/4해제.

## 메인 기록

- [2026-11-18 07:30][codex] preflight 07:29:55: source13개/1,663,616,512bytes·current13collections14109points/max4174/nonempty13·aliases0·39queries·free253GB. 16333/4빈포트,productionPID305/304/303 runs1·Colima없음. binarySHA9c35.../기존비교모듈SHA91215...일치. 현재실복원미실행.

- [2026-11-18 07:47][codex] 초기SHAc9b635...는사전정적/mockQA에서deep응답키·stream상한등6건을보완했고수정SHAc65c0c...의Reviewer정적/Tester격리회귀PASS를수신했다. 수정담당재개누락으로잠시지연됐으나M4실행전이었다. runtimehelper를task-012-tools-20261118/verify-c65c0c86.py UID501/0700·동일SHA로staging해명시--execute를시작했다. 07:47:22 stage recover직접확인. 운영/cron/oldVM·data변경없음.

## Developer 기록

- [07:38][codex] `scripts/launchd/verify-qdrant-collection-backups.py` 초기 구현 부분완료. 고정 SHA library를 importlib module 객체에 compile/exec(nonmain)하여 재사용하고 api는 bounded HTTP exact-route allowlist, run은 lsof/정확 job print/crontab-l만 허용해 Docker/서비스 제어를 차단했다. receipt 시간구간·API size의13개 snapshot 선택, source NOFOLLOW/identity/SHA·0400 private copy, 새work config/no temp_path/nice10/nofile65536·자기PID/listener 매복원검사, 전체논리/검색 비교 및 실패시 source/운영 guard·정리 결과 private 보존을 구현했다. Python3.9 grammar/static compile PASS. SHA256 `c9b635270683a2920bf84c142fb7b91cf0d8753e7d2a4c1073b750c9f35bb865`. import/main·SSH·운영·테스트·oldVM/data 접근·commit/push 미실행. 약403줄로 안전경계 때문에 최초 목표분량보다 늘었고, 실제 receipt/recovery API/형식·자원 호환은 Reviewer/Tester와 메인 후속 검증 대상이다.

- [07:44][codex] helper 검토 지적 6건 수정: 실제 deep 키, search RuntimeError blanket Difference 변환 제거, min(count,3) sample/설정 vector field 기반 query 수 및 총 기대값 검증·row query_count/empty None, 미기동 normal_termination None, source streaming 사전 크기 상한·최종 읽기량 일치, guard/source hash 확보 즉시 result 보존을 반영했다. Python3.9 grammar/static compile PASS. SHA256 `c65c0c8601a1cf13d0a83049210cae0e55737d1401b4dbe29891bbdbe9049234`. import/main·SSH·M4 운영·mock 실행은 미실행이며 Reviewer/Tester 재검증 대상이다.

## Reviewer 기록

- [07:32] Codex: 계획 정적 검토. source 경로·신원 고정, 시험 PID/포트와 운영 읽기전용 경계, 동시쓰기 불일치 유보 및 관측 범위 구분 권고. 코드·실복원·운영 접근 미검토.
- [07:45] Codex: 수정본 c65c0c8 정적 재검토 PASS. deep 키·검색 판정·미기동 종료 상태·복사 상한·실패 시 관측 보존 확인. 실복원·운영 접근·Tester 회귀는 수행하지 않음.
- [08:10] Codex: task-010~012 공개 범위 감사 PASS. 최초 staged tree 5ab1e102의 37개 경로·manifest SHA 및 CLAUDE 인프라 3행을 확인하고 board 시점 표기와 이력 해석 후속 정정을 검토했다. 비밀 패턴 제한 스캔 결과 0건이며 원본 worktree·운영 서버는 접근하지 않았다. 후속 변경의 최종 stage/tree 고정은 메인 담당.

## QA 기록

## QA 기록 — 복원 helper 초기 격리 검증

- [2026-11-18 07:40][tester/codex] 초기 helper SHA `c9b635270683a2920bf84c142fb7b91cf0d8753e7d2a4c1073b750c9f35bb865` 격리 QA **FAIL**. `guards()`가 직접 확인된 deep 응답 `ollama/redis/qdrant=true`를 `_ok` 키를 기대해 거부함을 mock 재현. source 사전 fstat 이후 임시 fake 파일에 데이터 추가 시 identity 오류는 기록되나 원래 크기 3바이트를 초과한 9바이트가 사본에 먼저 기록됨을 재현했다. 두 결함을 메인/Reviewer에 알렸다.
- [2026-11-18 07:40][tester/codex] 같은 SHA에서 Python3.9 구문 파싱/현재 interpreter compile, import·무인자·help의 운영 프로세스 호출 없음, live PUT/DELETE/허용 외 POST 거부, native 잘못된 URI·리스너 불일치 거부 및 올바른 mock PUT 허용, 자기 mock 프로세스 정상/강제 종료와 private 실패 영수증·stdout fake 비밀 비노출은 통과했다. 고유 임시 파일 삭제; 실제 M4/SSH/Docker/네트워크/운영 데이터·복원은 미실행이다.

## QA 기록 — 복원 helper 수정본 격리 재검증

- [2026-11-18 07:46][tester/codex] helper SHA `c65c0c8601a1cf13d0a83049210cae0e55737d1401b4dbe29891bbdbe9049234` 수정 영향 격리 QA **PASS**(Reviewer 재검토 별도). 실제 응답 형식 `ollama/redis/qdrant` 모두 true 허용·false 거부, 3바이트 source를 읽는 중 9바이트로 증가시키면 최초 크기 초과 쓰기 전 거부, 명시적 read limit, Python3.9 구문 파싱/현재 interpreter compile 및 import/noargs/help 무운영 호출을 확인했다. process 없는 실패는 normal_termination=None으로 기록된다.
- [2026-11-18 07:46][tester/codex] 가짜 13개 컬렉션·mock 파일/API/Popen으로 `execute`를 격리해 정상 39질의와 빈 collection의 search_match=None·총 36질의, None 샘플/예상보다 적은 query 거부, 검색 RuntimeError의 Difference 자동 오분류 방지, guard 확보 직후 오류 및 source-copy 대조 실패 때 선행 guard/hash가 result에 보존됨을 확인했다. prior SHA의 API mutation 차단과 자체 프로세스 정리 시험은 기존 QA 기록에 구분한다. 실제 M4/SSH/Docker/네트워크·운영 데이터·실복원 미실행, 고유 임시 자료 삭제.

## QA 기록 — 실제 자동백업 격리 복원 후 독립 확인

- [2026-11-18 07:49][tester/codex] 실제 격리 복원 이후 독립 읽기 전용 QA **PASS**(07:49 KST, 기존 home_ubuntu→M4 SSH, BatchMode·StrictHostKeyChecking=yes). private 실행 결과에는 13개 collection/14,109 points, 39 실제 질의/기대 39, 전부 digest/search 일치·tie 0, native 종료0·cleanup true·강제종료 false가 기록됐다. comparison 원문에서 schema/count/전체 논리 digest 각 13/13 일치, stages에서 input 복사·복원·비교 각 13회 기록을 집계했다. 이는 메인 helper가 수행한 실복원/검색의 영수증 대조이며 tester의 재실행은 아니다.
- [2026-11-18 07:49][tester/codex] 현재 원본 snapshot과 독립 격리 사본 13쌍 총 1,663,616,512 bytes의 SHA를 직접 재계산해 전부 원본·복사·이전/사후 영수증 해시가 일치했고 원본 identity는 13/13 동일했다. 입력 사본 UID501/0400, 시험/입력/config 디렉터리 UID501/0700, result/comparison/stages/config 파일 UID501/0600을 확인했다. 컬렉션명·내용·검색 본문은 출력하지 않았다.
- [2026-11-18 07:49][tester/codex] 현재 system job Ollama/Redis/Qdrant PID305/304/303·runs1과 helper 사전/사후 guards 일치, 현재 crontab 및 백업 스크립트 SHA 일치, deep 세 항목 true, 격리 16333/16334 빈 포트 및 관련 시험 프로세스 0개·Colima/limactl/docker 등 프로세스 0개를 확인했다. 실제 복원·새 snapshot·키/모델/검색 재호출·sudo·VM 기동 및 운영 설정 변경은 하지 않았다. 기록된 39개 저장 벡터 기반 질의는 모든 가능 검색이나 gateway 텍스트 E2E를 증명하지 않는다.

## Leader 기록 — 운영문서 최소 정정

- [2026-11-18 07:50 KST][leader/codex] 메인의 실제 격리 복원 결과를 README 현재 Qdrant 백업 문단 끝과 local-llm §9.6.2에 각각 검증 문단 한 개·근거 링크로 추가했다. 이번 snapshot 13개/13컬렉션·14,109 points와 저장 벡터 39개 exact top5 질의에 한정하며, 모든 미래 백업·모든 검색·gateway 텍스트 E2E·DB/Redis 원자성으로 확대하지 않았다. 지정 두 문서 git diff --check exit0. 본 역할은 SSH·운영·코드·공통 metadata/ACTIVE/board·commit/push를 수행하거나 변경하지 않았다.

## 실제 격리복원 완료 (메인 세션)

- [2026-11-18 07:52][codex] 수정본c65c0c...만M4에서명시--execute로수행했다. 07:47:59 resultpassed:자동생성13snapshot을복사/복원,13col14109points전체logicalID/vector/payload·schema/count일치,39/expected39 exacttop5검색동등/tie0. 원본13사후SHA/identity불변·운영job/cron/scriptSHA/deep가드전후동일. 자기nativeexit0/cleanuptrue/normaltrue/forcedfalse/16333·4해제. source·private0400input/0700work/0600증거보존.
- [2026-11-18 07:52][codex] Tester07:49별도readonlyQA로원본/사본13쌍재해시·identity/권한·현재job/cron/script/deep·시험포트/프로세스부재를직접확인했다. 복원/39검색/exit0은메인실행영수증대조로구분했고재실행하지않았다. Leader가지정운영문서두곳에범위한정결과/링크를추가했다. 검증상세: docs/verification/task-012/qdrant-backup-restore-20261118.md. 운영/cron/기존VMdata변경·sudo·앱버전변경·gitcommit/push없음.

## 최종 요약 (사용자용 — Leader)

### [task-012] 자동 백업을 실제 격리 복원해 데이터와 검색 확인

- **상태**: ✅ 완료.
- **무엇이 바뀌었나**: 자동백업13개를새시험경로·별도native Qdrant로복원해검증했다. 운영서비스/cron/기존VM·데이터는수정하지않았으며시험프로세스는정상종료했다.
- **배포**: ⏸ 운영서비스/앱미배포 — 격리복원검증만수행. 검증도구/문서는미커밋·미push. 같은배포에함께실린다른작업: 없음.
- **AI 가 검증한 것**:13컬렉션14,109포인트전체ID/vector/payload논리digest·schema/count일치,39벡터query exacttop5검색동등,source13사후SHA·identity불변,운영PID/runs/cron/script/deep유지,자기nativeexit0/포트해제·독립사후QA. 검증 못 한 것: 모든가능검색·gateway텍스트E2E·미래모든백업·전체DB/Redis원자성.
- **👉 사용자가 확인할 것**: 없음.
- **👉 사용자가 결정할 것**: 없음.
- **남은 일**: 이번요청범위없음.
- **이슈·위험**: 이번07:21자동백업13개·검증시점데이터와39표본검색에대한결과다. 시험자료/원본backup은private보존했고oldVM/data최소12/02 06:43:44KST보존·이후삭제별도승인조건을유지한다. 기존VM내부파일은열지않아내부전체SHA불변을직접입증했다고주장하지않는다.

## 후속 공개 범위 — 2026-11-18 08:06 KST

- 사용자가 task-010~012 변경만 commit/push하도록 명시했다. 원격 main 기준 `ddeb9427`의 별도 관리 worktree에서 관련37개 파일을 선별한다. 기존 로컬 미푸시 `fe35c4b`(ISS-0002)와 별도 정책·역할·훅 변경은 포함하지 않는다.
- 공용 CLAUDE.md는 인프라 표3행만 선택한다. 새 AGENTS.md는 기존 별도 정책 본문과 섞인 미추적 파일이어서 공개 대상에서 제외하고 동일 인프라 정정은 CLAUDE.md에 포함한다. 원본 작업 트리와 index는 보존한다.
- 위 최종 요약의 미커밋·미push는 기능 검증 종료 당시 이력이다. 이번 공개는 사용자 승인 범위에서 QA 후 수행하며, 실제 원격 SHA·webhook·운영 기능 결과는 M4 private `/Users/brownjeon/services/home-m4-api/publication-task-010-012-20261118.json` 영수증에 별도로 남긴다.
- 애플리케이션 코드·의존성·표시 버전은 기존 릴리스 그대로다. push의 자동배포로 API가 재기동될 수 있으며 실패 시 기존 배포 스크립트의 자동 롤백 경로를 따른다. 수동 재기동·sudo·기존 VM/data 정리는 수행하지 않는다.

- 공개 이력 해석: 20-Log의 초기 tester `task-010 완료` 한 줄은 해당 역할·단계 QA 종료 색인이다. 전체 task 완료는 task 이력서의 최종 요약과 status를 기준으로 하며 task-010은07:08, task-011은07:25, task-012는07:52 KST에 각각 완료했다. append-only 색인의 기존 줄은 덮어쓰지 않는다.

## QA 기록 — task-010~012 선별 커밋 패키지

- [2026-11-18 08:11][tester/codex] 격리 worktree의 선별 staged 패키지 정적 QA **PASS**. 확인 당시 HEAD `ddeb9427e8d4c59573d1ca0a652999756315fd1c`, index tree `5ab1e102f4c3617292004a371d8e8cfed7700936`와 매니페스트 37개 경로 및 각 staged blob SHA가 일치했다. Bash3.2 `-n` 2개·Python3.9 AST/현재 interpreter compile 3개, plist3개 UserName/실행파일·Ollama LAN·Qdrant nofile, Qdrant YAML loopback/운영·격리 포트/temp_path 미지정, compose 비주석 본문 기존 base 일치, staged diff --check를 확인했다. app/의존성/hook/workflow staged 변경이 없고 Python helper의 main guard를 확인했으며 한정된 4개 비밀 문자열 서명 검출 0건이었다(전체 비밀 부재 증명 아님).
- [2026-11-18 08:11][tester/codex] 위 판정은 확인 당시 index에 대한 static 패키지 QA다. 이 QA 기록과 Reviewer의 후속 기록·승인된 문서 최소 정정은 이후 메인이 순차 재stage하고 새 tree를 대조해야 한다. 실제 복원·백업 스크립트 재실행·SSH·M4 운영은 이번 패키지 QA에서 하지 않았다. 이전 실제 복원/서비스 기능 검증은 앞선 별도 QA 기록을 따른다.
