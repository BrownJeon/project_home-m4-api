---
task_id: task-010
title: M4 공용 서비스 LaunchDaemon 이전 — 무GUI 재부팅·기능 검증 완료
status: done
waiting: []
roles_involved: [leader, developer, reviewer, tester, deployer]
related_tasks: [task-001, task-004]
tags:
  - type/task
  - domain/infra
  - domain/operations
  - domain/ollama
  - domain/redis
  - domain/qdrant
aliases:
  - M4 서비스 LaunchDaemon 이전
  - m4-service-launchdaemon-migration
base_ref: fe35c4b7b0ef701ac777c19fec40e76525e0f395
execution_context:
  schema_version: 1
  origin_tool: codex
  current_tool: codex
  current_procedure: codex_scoped
  current_scope: "사용자 명시 예외로 Claude 인계 없이 Codex 직접 수행 완료. Ollama 중복 정리·Ollama/Redis/Qdrant brownjeon LaunchDaemon 전환, 기존키·실제KB/모델/TTS·계획무GUI재부팅 1회 검증 및 운영문서 정정. OpenClaw 이전 제외·삭제없음. brownjeon 관리자 유지, 모든sudo사용자직접. oldVM/container/data최소2026-12-02 06:43:44KST보존·삭제별도승인, gateway push배포없음 사용자 후속 승인으로 이 task-010~012 범위만 선별 commit/push·원격/운영 결과 확인을 추가 수행한다."
  last_event_id: exec-023
roadmap: none
roadmap_reason: "기능 추가가 아닌 M4 공용 인프라의 서비스 기동 방식 이전과 운영문서 정정 작업"
created: 2026-11-17
updated: 2026-11-18
---

# task-010 — M4 공용 서비스 LaunchDaemon 이전

## 실행 도구·절차 이력

| 이벤트 ID | 시각(KST) | 사건 | 이전 → 현재 담당 / 현재 절차 | 범위·인계 대상·남은 일 | 근거 |
|---|---|---|---|---|---|
| exec-001 | 2026-11-17 21:17 | start | 없음 → codex / codex_scoped | 신규 후속 task 접수. 인계서 분석·5절 1단계 읽기 전용 조사·사용자 결정과 실행계획 준비. 필요한 구현・최종 검증・배포는 Claude 주 작업 인계 대상이며, 호출·수신·실제 인수는 각각 별도 기록한다. | 사용자 요청과 메인 세션의 본 역할 문서작성 배정. 이 task는 Codex에서 새로 시작하며 TheSecondBrain 원 작업의 시작 도구는 추측하지 않는다. |
| exec-002 | 2026-11-17 21:23 | survey | codex → codex / codex_scoped | M4의 프로세스·소켓·실행 파일·버전·gateway 설정과 상태를 읽기 전용으로 조사. Developer에 지정 개인 프로젝트 endpoint 관련 소스·설정 조사 배정. 운영 변경·최종 검증·배포는 미실행이며 사용자 결정 대기. | 기존 Ubuntu 경유 SSH, `ps`·`lsof`·허용 endpoint 키 추출·GET 상태 조회의 직접 결과. |
| exec-003 | 2026-11-17 21:29 | decisions | codex → codex / codex_scoped | 앱 내장 Ollama 유지, Qdrant Q2 및 기존 VM·데이터 14일 이상 보존/삭제 별도 승인, 명령 확인 후 지금 진행을 수신. sudo는 m4admin을 지정받았으나 실측상 계정 미존재·brownjeon admin 잔존으로 사실관계 질문 중. LAN 범위 질문 중. | 사용자의 비동기 질문 응답과 그 이후 새 SSH 읽기 전용 계정 조회. 계정 수정·sudo 실행 없음. |
| exec-004 | 2026-11-17 21:49 | decision / explanation | codex → codex / codex_scoped | Ollama LAN 접근 유지 결정을 수신. 계정 상태 질문에 대해서는 사용자가 관리자 권한 회수·m4admin 분리의 이유를 질문했으므로 P0-5 보안 목적을 설명한다. 계정 변경·sudo 주체 변경·운영 변경 승인으로 해석하지 않는다. | 사용자 비동기 응답과 P0-5 배치안 §1·§2·부록 A-5 직접 열람. |
| exec-005 | 2026-11-17 21:57 | user decision / live check | codex → codex / codex_scoped | 사용자가 관리자 계정을 분리하지 않고 brownjeon에서 모두 진행하며 brownjeon을 관리자 계정으로 사용하도록 명시했다. 새 SSH 읽기 전용 조회에서 brownjeon admin 멤버십이 이미 유지되어 권한 재부여 변경은 불필요하다. sudo 담당은 brownjeon으로 정정하며 비밀번호·sudo 입력은 사용자 직접 원칙을 유지한다. | 사용자 최신 지시와 `id -Gn brownjeon`, `dseditgroup -o checkmember -m brownjeon admin`의 yes 출력, hostname m4-api-server. 계정 변경·sudo 실행 없음. |
| exec-006 | 2026-11-17 22:19 | execution preparation | codex → codex / codex_scoped | brownjeon 관리자 유지 결정과 보고 직전 멤버십 yes를 확인했다. Ollama 단일 daemon의 명령·실패 중단·LAN 복구안을 작성하고 내부 Reviewer의 설계 문서 검토 PASS를 수신했다. 실제 운영 변경·최종 QA·Claude 인수는 미실행. | 사용자 최신 지시, 22:16:38 KST 새 SSH 조회, 지정 문서 내부 독립 검토 및 최소 보완분 재확인 메시지. |
| exec-007 | 2026-11-17 22:29 | explicit user scope override | codex → codex / codex_scoped | 사용자가 '클로드에게 인계하지 않고 너가 직접 작업'을 명시했다. 이 task의 Claude 인계 조건을 해제하고 Codex가 후속 구현·검증·운영을 직접 진행한다. 서비스별 사전 고지와 사용자 직접 sudo·데이터 보존·독립 검토는 유지한다. Ollama의 이전은 같은 M4에서 앱/터미널 기동을 단일 시스템 daemon 기동으로 바꾸는 것으로, 실행 파일·모델·호스트 이전이 아니다. | 사용자 최신 메시지. 최초 도구·현재 담당은 Codex로 유지하며 허용된 schema의 procedure 값은 codex_scoped와 실제 예외 범위를 함께 기록한다. |
| exec-008 | 2026-11-17 22:33 | direct execution preparation | codex → codex / codex_scoped | 검토안의 실제 XML과 동일한 plist 산출물을 만들고 읽기 전용 사전 점검 2개 블록을 M4에서 실제 실행해 통과했다. 사전 고지 후 brownjeon의 로컬 staging 경로에 plist 한 개를 준비하고 SHA-256·소유/권한·plutil 문법을 확인했다. system 설치·서비스 중지/기동·sudo는 미실행. | 기존 SSH 경유 사전 점검 exit 0, uid501/mode0600 staged 파일과 동일 해시 f1019d26eda3960285104a677cf757757827084d279e29f476ae9b40140946a7, plutil OK. |
| exec-009 | 2026-11-17 22:59 | user proceed / sudo handoff | codex → codex / codex_scoped | 사용자가 중복 Ollama를 하나로 정리하고 LaunchDaemon 전환을 계속하도록 명시 승인했다. sudo는 사용자 직접 입력 조건 유지. 22:57:57 재조회에서 두 기존 리스너, admin=yes, 검증된 staging 파일을 확인했고 system 파일·job은 아직 없었다. 추가 선택/승인을 다시 요구하지 않고 첫 사용자 sudo 설치 명령을 제시한다. | 사용자 최신 메시지와 신규 SSH 읽기 전용 결과. 남은 것은 사용자 직접 sudo 입력이며 미결정 항목이 아니므로 waiting:user_decision은 해제한다. |
| exec-010 | 2026-11-17 23:14 | installed / prepare coordinated start | codex → codex / codex_scoped | 사용자가 sudo 설치 완료와 중복 정리·기동 진행을 지시했다. 새 SSH에서 root:wheel644·검토본과 동일한 SHA·UserNamebrown을 확인했다. system job은 미등록, 두 기존 serve와 정상 deep 기준을 유지했다. sudo 입력을 기다리는 동안 서비스를 내려놓지 않도록 비권한 포트 대기 helper를 준비해 검토 중이다. | 사용자 설치 완료 메시지 및 23:07:30 KST 직접 확인. 사용자 터미널의 sudo-v → 비권한 대기 → sudo bootstrap 연쇄가 준비됐음을 확인한 뒤 기존 서버를 종료한다. |
| exec-011 | 2026-11-18 00:19 | Ollama live cutover / functional verification | codex → codex / codex_scoped | 사용자 직접 단순 sudo bootstrap 뒤 system PID28497을 확인하고 기존 CLI7431을 직전 재검증 후 SIGTERM으로 종료했다. 기존 앱3735도 종료되어 단일11434 listener, GUI disabled·bootout. 실임베딩/생성·Metal·LAN·deep 확인 및 독립 읽기 전용 QA PASS. Redis 준비를 이어가며 무GUI 재부팅·전체 이전은 미완료. | 00:11~00:18 KST launchctl/ps/lsof/API/Metal 로그와 Tester 별도 실측. 모든 sudo는 사용자 직접. |
| exec-012 | 2026-11-18 00:27 | Redis backup / stage | codex → codex / codex_scoped | Redis 기존 경로/버전/loopback·RDB/설정 조사, BGSAVE와 보호 백업, 기존 API 키 비모델 인증 기준 확보. 사전 고지 후 검증된 Redis plist를 M4로 staging. system 설치·중지·기동은 아직 없고 사용자 직접 sudo 설치 대기. | 00:20:57 snapshot 성공 및 00:27:10 staged SHA b91ced861f7b23cb97537934bd497cbd439b1573e6dd2fff0a3908960bb75d59/uid5010600/plutil OK, PONG 유지. |
| exec-013 | 2026-11-18 04:13 | Redis installed / clean shutdown | codex → codex / codex_scoped | 사용자 sudo 설치를 root:wheel0644·원본SHA·UserName으로 검증. 직전 GUI/INFO PID1577·실제바이너리·설정·단일리스너·RDB/인증을 확인한 뒤 비권한 brew services stop redis 1회 실행. 최종 저장·정상종료·기존 job/PID/agent파일 부재·빈6379 확인. 사용자 직접 sudo bootstrap 대기 중이며 Redis는 현재 중지 상태. | 04:13:08~10 KST 직접 결과, DB saved04:13:09.609 / clean exit04:13:09.611, 최종RDB 별도0600 보존. |
| exec-014 | 2026-11-18 04:18 | Redis runtime / existing key auth PASS | codex → codex / codex_scoped | 사용자 sudo bootstrap 뒤 Redis system PID63710/UID501/PPID1·단일6379·v4/v6 PONG·RDB로드와최종종료해시일치를확인. 기존API키200/무키401·deep세항목true. 독립읽기전용QA PASS. 다음OpenClaw조사; daily기동시초안덮어쓰기발견으로실행시점사용자선택질문. | 04:18:21 메인직접실측과Tester04:19~20독립실측. 무GUI재부팅/전체task미완료. |
| exec-015 | 2026-11-18 04:38 | user scope change | codex → codex / codex_scoped | 사용자: OpenClaw 삭제예정이므로별도설정불필요. gateway/daily의LaunchDaemon이전모두제외,관련준비즉시중단·미실행산출물철회보관. 삭제/중지지시로확대하지않음. Qdrant Q2·14일보존조건은유지하고다음으로진행. | 사용자비동기질문답변원문. OpenClaw설치/기동방식수정없음. |
| exec-016 | 2026-11-18 05:08 | Qdrant native / online snapshot prepared | codex → codex / codex_scoped | 공식동일1.12.4Macarm64 binary·온라인fullsnapshot250267136bytes를M4private로보존. 기존서비스유지. 동일snapshot Linux/native 전체논리해시/검색동등검증도구의정적·격리QA수정완료,독립최종검토뒤실복원시험예정. | M4binary/archive/version·snapshot직접확인,현재deep세항목true. 원본VM/container중지·root설치·전환미실행. |
| exec-017 | 2026-11-18 05:23 | Qdrant snapshot compatibility PASS / production stage | codex → codex / codex_scoped | 첫실복원nofile256실패를보존하고기존운영과같은자식/컨테이너nofile65536으로보완. 재시험13collections13983points전체논리해시·검색동등·정상종료/정리PASS. 검토된운영plist/configM4staging완료,사용자rootinstall대기. | 05:17:13~05:18:14실행결과+05:20:43staging. productionC·root기동·무GUI미실행. |
| exec-018 | 2026-11-18 06:08 | Qdrant root installation verified / finalize preparation | codex → codex / codex_scoped | 사용자설치완료/최종전환지시수신. 05:53rootplist/config/nofile/UserName동일·새job없음·기존정상확인. entrypoint신호전달을검토해실제child정상종료+원restart정책보존방법으로C도구작성/검토준비. 아직원본서비스중지없음. | root파일직접검증,sourceimageentrypoint/proc읽기및Redis제한메타13개정합0불일치실측. |
| exec-019 | 2026-11-18 06:39 | Qdrant final frozen restore PASS / user bootstrap pending | codex → codex / codex_scoped | 수정config실복원재시험후새원본정지/final snapshot으로재전환. 13collections14109points전체논리해시/검색동등·Redis관측일치·원본보존재확인·정상owncleanup·VMstop/oldGUI보존완료. 사용자sudo bootstrap대기,현재KB중지. | 06:35:08~06:37:25 C024060...실행exit0,06:39:01독립pre-bootstrap Redis/ports/rootconfig재확인. |

| exec-020 | 2026-11-18 06:53 | Qdrant production/auth/search PASS / headless reboot preparation | codex → codex / codex_scoped | 사용자bootstrap 뒤Qdrant 단일native 운영·기존키/실제uncached검색PASS. 새native수동백업13/0/0PASS, 자동스케줄미등록. 원본최소보존12/02 06:43:44까지+삭제별도승인. TTS MPS/실제WAV 기준시험PASS. 무GUI시험남음, 기존node_exporter root실행/사용자소유실행파일정정여부질문중. | 06:41~44메인기능/독립QA·06:43백업·06:44FileVault지원·06:53TTS/권한직접관측. sudo는사용자직접유지. |

| exec-021 | 2026-11-18 06:59 | node_exporter ownership correction approved | codex → codex / codex_scoped | 기존실행파일만root:wheel로정정하기로사용자결정. 재시작/실행파일내용변경없음,사용자직접sudo입력과실행후소유권·동일SHA검증대기. 이후기승인무GUI재부팅시험진행. | 사용자답변 "이번에 파일 소유권을 root:wheel로 정정". 아직chown/authrestart실행영수증없음. |

| exec-022 | 2026-11-18 07:08 | headless reboot/function/independent QA PASS / complete | codex → codex / codex_scoped | 사용자직접node파일rootwheel정정·authrestart후boot07:02:11. GUI없는관측구간에새3daemon·기존키·실KB/임베딩/생성/Metal/TTS/MPS·node권한/SHA/metricsPASS. 독립QA/문서검토PASS,요청범위완료. | 메인07:03~06직접결과/Tester07:04별도QA/Reviewer정적검토. 미관측시점로그인전체부재·정전·장기운용미검증,자동백업cron0유지. |
| exec-023 | 2026-11-18 08:06 | scoped commit/push authorized | codex → codex / codex_scoped | 사용자 요청으로 task-010~012 관련 변경만 최신 원격 main 기준에 선별 공개한다. 기능 완료 상태는 보존. 별도 역할/정책/훅·로컬 미푸시 타 작업 커밋 제외. | 사용자 최신 commit/push 요청. 원격 기준 ddeb9427, 원본 로컬 HEAD fe35c4b는 그대로 보존. |

## 목표 (Leader 작성)

- 사용자 요청에 따라 [M4 서비스 이전 인계서](/Volumes/homes/brownjeon/project/TheSecondBrain/docs/phase0/handoff-m4-service-migration.md)를 근거로 M4 공용 서비스의 LaunchDaemon 이전을 준비한다.
- **전체 목표는 서비스 이전이며 최초 순서는 5절 1단계의 읽기 전용 조사였다.** 이 첫 단계 지시를 후속 단계의 영구적인 조회 전용 제한으로 확대하지 않는다. 7절의 선택 사항과 관리자 유지 결정은 아래 최신 사용자 응답대로 확정됐다.
- 현재 Ollama는 사용자 직접 sudo 설치·bootstrap과 Codex의 기존 서버 종료·검증으로 단일 system LaunchDaemon 전환을 마쳤다. 후속 Redis·OpenClaw·Qdrant는 대상·명령·영향·되돌림을 사전 고지하고 한 서비스씩 진행한다. `sudo`는 계속 brownjeon에서 사용자가 직접 입력한다.
- 사용자 최신 명시 지시에 따라 이번 task는 Codex가 실제 구현·검증·운영 단계를 직접 이어간다. Claude 인계 조건을 유지하지 않는다. 기존 이력의 Claude 인계 대기 문구는 당시 상태이며 현재 지시가 대체한다.

## 승인·접근 경계

| 구분 | 현재 범위 |
|---|---|
| 허용 | 전체 서비스 이전 진행 요청에 따른 조사·결정 반영·한 서비스씩의 실행/되돌림 준비. 최초 읽기 전용 조사는 완료. 실제 전환은 현재 담당 도구의 절차와 구체 명령 사전 고지·사용자 확인·직접 sudo 조건을 따른다 |
| 현재 단계 | 7절 선택은 확정. Ollama 단일 daemon 전환·기능 확인 완료. Redis 읽기 전용 조사와 백업·설치 명령 준비 중. Claude 인계 대기는 해제 |
| 운영 변경 절차 | 대상·명령·예상 중단/영향·되돌림 사전 고지 → 사용자 승인 → 사용자 직접 `sudo` 입력 → 승인된 한 서비스씩 실행 |
| 변경 전 보호 | 기존 수정·미추적 파일, 사용자 데이터, 기존 서비스 가용성과 소비 프로젝트 영향을 보존한다. 다른 작업자의 변경을 되돌리지 않는다. |
| 비밀 | 토큰·키·자격증명·환경변수 전체를 출력하거나 기록하지 않는다. plist·프로세스·설정 관찰에서도 비밀 값을 마스킹한다. |
| 권한 | 새 daemon은 `UserName=brownjeon`; plist 소유·권한은 `root:wheel`, `644`를 기준으로 하고 OpenClaw 토큰 포함 plist는 `600`. root로 사용자 쓰기 가능 바이너리를 실행하지 않는다. |
| 배포 | 이 저장소의 push는 M4 공유 운영서버 자동배포다. 이번 읽기 전용 조사/문서작성은 커밋·push·배포 승인이 아니다. |
| 접속 | 현재 접속 실패를 이유로 SSH 인증·설정이나 방화벽을 임의 변경하지 않는다. |

## 전체 이전의 검토 대상과 제외 범위

후속 운영 실행 범위는 사용자 결정과 단계별 승인을 전제로 다음 대상을 다룬다.

- Ollama, Redis, Qdrant/colima의 기동 방식과 해당 사용자 에이전트 비활성화. **OpenClaw gateway/daily는2026-11-18 사용자최신결정으로제외**한다. 삭제예정이라는설명은이task의삭제실행승인이아니다.
- `authrestart`를 이용한 무GUI 상태 시험과 home-m4-api 운영문서 정정.
- 한 서비스씩 이전하며, 데이터 보존·소비 서비스 영향·되돌림을 단계별로 확인한다.

다음 대상은 이 task의 변경 범위에서 제외한다.

- TheSecondBrain 파일 수정.
- 키서버와 `/opt/sbkms*`, `_sbkms`·`m4admin` 설정.
- `sshd`·`pf`·포트 `8210`/`8211` 관련 변경.

## 관련 과거 이력 요약 (Leader 작성)

- [[task-001-deploy-automation-port-8000]] — 2026-08-19 API 실행을 NFS와 독립된 로컬 clone 및 cron/watchdog로 정리했다. 과거 launchd의 별도 포트 이중 기동은 사용자가 제거했다. 이번 인계서의 이전 대상과 API의 현재 기동 구조를 혼동하지 않으며, 과거 결론을 근거로 launchd를 일괄 복원하지 않는다.
- [[task-004-llm-slow-model-thrash]] — 2026-09-04 모델 스래싱과 CPU 경합 후보를 다룬 과거 이력이다. 현재 Ollama 중복의 정체나 현재 성능 문제 원인으로 확정하지 않는다.
- `ACTIVE.md`와 board의 기존 주요 상태는 8월 기록이다. 이후 task 이력이 있으므로 해당 요약만으로 현재 운영 상태나 미배포 범위를 확정하지 않는다. 이번 역할의 수정 대상은 새 task, board의 새 Doing 항목, 오늘 색인 한 줄뿐이다.
- 메인 세션이 교훈 CLI의 `related 운영 서비스 이전 프로세스 SSH`로 확인해 전달한 관련 교훈은 `LSN-0003`(일시 정리와 운영 반영 구분), `LSN-0008`(PM2의 실제 script/interpreter/instances 확인)이다. 이 서비스에 PM2 절차를 자동 적용하지 않으며, 관찰 결과·임시 조치·지속 설정 반영을 구분하는 참고로만 사용한다.
- 위 과거 이력·교훈 요약과 인계서 내용은 메인 세션이 전달한 근거다. 이 문서작성 역할이 M4 운영 상태를 직접 측정한 결과가 아니다.

## 현재 근거와 미확인

> 아래 표의 PID·미실행 표현은 당시 조사/결정 이력이다. 현재 실행·완료 상태는 exec-022 및 마지막 최종 요약을 따른다.

| 항목 | 상태와 근거 |
|---|---|
| 인계서 열람 | 메인 세션이 인계서 전체를 읽었다고 전달했다. 본 역할은 그 전달 범위로 초기 task를 작성한다. |
| 운영 실측 | 접수 시점에는 새 운영 실측 결과가 없었으나, 21:18 KST 메인 세션이 기존 `home_ubuntu` 경유 M4 SSH로 읽기 전용 관찰에 성공했다. 아래 Leader 기록에 별도 기재하며 인계서의 과거 관찰과 구분한다. |
| SSH 접속 | 직접 `BatchMode` 방식 `brownjeon@192.168.219.100` 접속은 publickey/password 거절로 실패했다. 이후 기존 `home_ubuntu`에서 M4로 접속해 읽기 전용 조사를 수행했으며 인증·config 변경은 없었다고 메인 세션이 전달했다. |
| 운영 변경 | 사용자 직접 sudo 설치·bootstrap 완료. Codex가 기존 Ollama 서버를 종료하고 GUI launcher를 disabled·bootout했다. 현재 system PID28497 단독리슨. AI의 sudo 실행·재부팅·gateway push 배포는 없음. |
| 문서작성 기준 | 로컬 HEAD `fe35c4b7b0ef701ac777c19fec40e76525e0f395`; 기존 수정·미추적 파일을 보존한다. |

## 5절 1단계 — Ollama 중복 정체 확인 계획

메인 세션이 읽기 전용 조사와 사용자 결정을 담당한다. 아래는 관찰할 사실을 정리한 것이며, 운영 변경 명령의 실행 지시가 아니다.

1. 가능한 접속 경로를 현재 인증·설정 변경 없이 확인한다. 접속이 되지 않으면 시도 방식·실패 근거와 그로 인해 미확인인 항목을 남긴다.
2. Ollama 관련 프로세스별 PID·PPID·실행 사용자·실행 경로·역할과 포트 리스너를 대조한다. 비밀이 포함될 수 있는 인수·환경변수는 출력하지 않는다.
3. 관찰된 프로세스가 앱·brew·launchd·모델 runner 중 무엇인지 근거로 구분한다. 단순 프로세스 수만으로 중복 서버를 확정하지 않는다.
4. 인계서의 과거 관찰과 이번 관찰 시각(KST)을 나란히 기록하고, Ollama 앱/brew 및 LAN/loopback 선택에 필요한 영향만 정리한다.
5. 첫 단계에서 프로세스를 종료하거나 기동 방식을 바꾸지 않는다. 7절 결정과 운영 변경 승인이 필요한 지점을 사용자에게 제시한다.

현재 범위의 산출물은 읽기 전용 조사 결과 또는 접속 불가의 구체적 근거, 다섯 결정의 질문·영향, 승인받을 수 있는 단계별 명령·되돌림 계획이다. 미확인 항목을 임의로 새 필수 설정이나 변경 목표로 승격하지 않는다.

## 7절 — 사용자 결정과 최신 확정 상태

> 아래 표의 PID·미실행 표현은 당시 조사/결정 이력이다. 현재 실행·완료 상태는 exec-022 및 마지막 최종 요약을 따른다.

| 항목 | 사용자에게 제시할 선택과 필요한 근거 | 현재 상태 |
|---|---|---|
| Ollama 실행 주체 | 두 서버 모두 기존 앱 내장 0.40.6. Homebrew는 현재 미설치 | **기존 앱 내장 0.40.6 유지** — 사용자 응답 |
| `OLLAMA_HOST` | LAN 접근 유지 또는 loopback | **이번에는 LAN 접근 유지** — 사용자 응답. daemon 설정안은 `0.0.0.0:11434`로 준비하며 운영 적용은 미실행 |
| Qdrant | Q1 colima 데몬화 / Q2 네이티브, 기존 자산 보존 | **Q2 네이티브 이전 + 기존 VM·데이터 14일 이상 보존, 삭제 별도 승인** — 사용자 응답. 설치·복원 미실행 |
| 작업 시간·중단 | 서비스별 수 초~수 분 중단을 고지 | **읽기 전용 결과와 변경 명령을 확인한 뒤 지금 진행** — 사용자 응답. 구체 명령 확인 이전에 운영 변경하지 않음 |
| 관리자 계정·sudo 주체 | 현재 사용자 지시가 앞선 m4admin 선택을 대체 | **관리자 계정 분리 취소. brownjeon을 관리자·서비스 운영 계정으로 유지하고 모든 관리 작업은 brownjeon에서 진행**. 새 실측에서 이미 admin=yes여서 재부여 변경 없음. sudo는 사용자 직접 입력 |

사용자가 아직 내리지 않은 결정을 권고안으로 자동 확정하지 않는다. 결정 ID·승인 원문·범위·시각은 메인 세션이 실제 응답을 받은 뒤 append한다.

## Leader 지시사항 (역할별)

- **Leader/메인 세션**: 최신 명시 지시에 따라 Codex가 서비스 이전의 준비·단계별 실제 실행·검증을 직접 조율한다. 현재 담당을 Claude로 바꾸거나 인계를 새 선행 조건으로 만들지 않는다. 운영 sudo는 사용자 직접 입력하며 실제로 수행한 단계와 다음 단계를 구분한다.
- **이번 문서작성 역할**: 새 task 작성과 board Doing 항목 추가, 오늘 색인에 실제 초기 준비 완료만 기록한다. 타 작업·기존 역할 기록·코드·운영 설정은 변경하지 않는다.
- **Developer**: 지정 개인 프로젝트 endpoint 조사는 완료했다. 후속 구현이 배정되면 명시한 파일·범위만 담당하고 현재 Codex 직접 수행 지시를 따른다. Claude 인수를 구현의 조건으로 요구하지 않는다. 비밀·회사 경로·다른 프로젝트 기동을 범위에 추가하지 않는다.
- **Reviewer (후속, 미실행)**: 실행계획의 권한·비밀·root 실행 경계, 서비스 중복과 기동 책임, 데이터 보존·되돌림·소비 프로젝트 영향을 독립 검토한다. 파일 존재만으로 실제 실행을 인정하지 않는다.
- **Tester (후속, 미실행)**: 승인된 단계의 기능과 재기동·무GUI 시험을 실제 실행한 범위만 기록한다. 수정이 생기면 Reviewer부터 재순환한다. 이번 task 접수는 테스트 PASS가 아니다.
- **Deployer (후속, 미실행)**: QA PASS와 해당 사용자 승인이 확보된 운영 반영만 수행한다. push 자동배포와 launchd/cron/brew의 운영 장비 변경 승인을 구분하고, 실패 시 무승인 재배포하지 않는다.

## Leader 기록

- [2026-11-17 21:17 KST][codex] 메인 세션의 지정 범위로 신규 후속 task를 접수했다. 최초 시작 도구는 이 task의 Codex이며, TheSecondBrain 원 작업의 도구를 추정하지 않았다. 현재 상태는 `doing / waiting:user_decision`이다. 관련 이력과 관찰의 시점, 읽기 전용 조사 범위, 운영 변경 사전 고지·사용자 직접 sudo·Claude 주 작업 인수 경계를 문서화했다.
- [2026-11-17 21:17 KST][codex] 이번 역할은 운영 접속·변경·코드 수정·테스트·커밋·push를 수행하지 않았다. Developer·Reviewer·Tester·Deployer는 후속 역할이며 이 문서의 기재로 실제 수행을 대신하지 않는다. 전체 이전 완료나 최종 요약은 기록하지 않는다.
- [2026-11-17 21:18 KST][codex/메인 관찰 전달] 기존 `home_ubuntu` 경유 M4 SSH 읽기 전용 실측에 성공했다. PID `3735`는 `/Applications/Ollama.app/Contents/Resources/ollama serve`, PPID `1`, TTY `??`, IPv6 `*:11434` LISTEN이었다. PID `7431`은 `ollama serve`, PPID `4128`(`-zsh`), TTY `ttys001`, IPv4 `127.0.0.1:11434` LISTEN이었다. 부모 계보는 `4128 → login 4127 → Terminal 1264 → launchd 1`로, 메인이 PID 7431의 수동 터미널 서버 기동 정체를 직접 확인했다. Python PID `34741`의 `127.0.0.1:11434` ESTABLISHED 연결 상대는 PID `7431`이었다. 이 프로세스·소켓 관찰을 근거로 앱 서버와 수동 터미널 서버를 구분하며, 실행 파일의 실제 경로·버전·API 설정은 추가 확인 대기다.
- [2026-11-17 21:18 KST][codex/메인 관찰 전달] `/opt/homebrew/bin/ollama`·`/opt/homebrew/opt/ollama/bin/ollama` 및 `Cellar/ollama`가 없음을 관찰했다. `brownjeon`은 uid `501`, `admin` 그룹 멤버이고 GUI console 사용자도 `brownjeon`이었다. 이 결과는 지정 경로·관찰 시점의 사실이며, 기동 방식 선택·서비스 변경·권한 사용에 대한 사용자 승인을 뜻하지 않는다. 인증설정 변경·운영 변경 없이 수행한 관찰이며, 이 문서작성 역할의 직접 실측으로 표시하지 않는다.


## 메인 세션 조사 기록

- [21:32][codex] 인계서 5절 1단계의 읽기 전용 프로세스·소켓·바이너리·버전·endpoint 조사와 지정 개인 프로젝트의 소스·설정 조사를 마쳤다. 전체 서비스 이전은 미완료이며 `doing / waiting:user_decision`을 유지한다. 상세 실측·보안상 출력 범위·공식 자료·한계는 [단계 1 증거](../../../docs/verification/task-010/step-1-ollama-20261117.md)에 기록했다.
- [21:32][codex] 두 serve는 같은 앱 내장 0.40.6 바이너리이며 Homebrew 설치는 관찰되지 않았다. API 8000의 PID 34741은 수동 터미널 서버 PID 7431의 loopback으로 연결한다. `/health/deep`에서 Ollama·Redis·Qdrant 모두 true, 조회 시 `/api/ps` 모델 목록은 비어 있었다. 중복 서버와 모델 이중 상주를 구분한다. 생성·임베딩·Metal·무GUI 재부팅 기능 검증은 미실행이다.
- [21:32][codex] 앱 서버는 `OLLAMA_CONTEXT_LENGTH=16384`, 현재 API가 연결한 터미널 서버는 조회한 allowlist에서 이 키가 없었다. 단일 서버의 설정안을 제시할 때 이 차이를 표시하고 앱의 환경을 현재 API의 환경으로 오인하지 않는다. 로그인 항목 `com.ollama.ollama`는 smd가 제출한 enabled 작업이며 현재 not running이다. 이름에 ollama가 든 사용자 plist는 발견되지 않아 파일 이동만으로 비활성화한다고 가정하지 않는다.
- [21:32][codex] 사용자 선택: 기존 앱 내장 Ollama 0.40.6 유지; Qdrant Q2 네이티브 및 기존 VM·데이터 14일 이상 보존, 삭제 별도 승인; 읽기 전용 결과와 구체 변경 명령 확인 뒤 지금 진행. `OLLAMA_HOST` 범위는 답변 대기다. 사용자 응답의 '권한 회수 완료/m4admin sudo'와 이후 실측의 `brownjeon admin=yes`, `m4admin no such user` 차이를 고지하고 질문했다. 계정 작업은 이 task의 제외 범위이며 brownjeon sudo로 임의 대체하지 않는다.
- [21:32][codex] 다음은 두 답변을 반영한 Ollama 한 서비스의 구체적인 변경 명령·영향·되돌림안 확정이다. 구현·최종 검증·배포는 현재 적용되는 프로젝트의 `codex_scoped` 규약에 따른 Claude 실제 주 작업 인계 대상이다. 이번에는 Claude 호출·수신·인수, plist 설치, 프로세스 종료/시작, 계정 변경, sudo, commit/push를 수행하지 않았다.

## 실행 준비 결과 (메인 세션)

- [22:19][codex] **관리자 분리 취소와 brownjeon 관리자·서비스 운영 계정 유지**를 반영했다. 22:16:38 KST 보고 직전 새 SSH에서도 `dseditgroup` admin 멤버십은 yes였다. 이미 요청 상태여서 관리자 권한 재부여·계정 생성·제거 명령을 실행하지 않았다. 같은 시각 `/health/deep`는 ollama·redis·qdrant 모두 true였다.
- [22:19][codex] [Ollama 한 서비스의 전환 명령·되돌림안](../../../docs/plans/task-010-ollama-launchdaemon.md)을 준비했다. 실행 계정 brownjeon, 기존 앱 0.40.6, LAN 유지, 현재 API context 환경 기준을 반영했다. 22:04 KST M2와 Ubuntu에서 직접 GET한 LAN `/api/version`은 각각 0.40.6, 22:07 KST 앱 bundle과 CLI 참고 조회도 0.40.6이었다. 모든 새 운영 조회는 읽기 전용이었다.
- [22:19][codex/검토 수신] 내부 Reviewer는 지정한 task·전환안·단계 1 증거만 검토했다. 실패 중단·bootout 뒤 원표적 부분집합·LAN 복구·외부 LAN 확인·버전 및 상태 표기·변경 전 상태 보존 등의 지적을 보완한 최종 문서와 전환 전 deep 기준값 추가를 재확인해 **설계 문서 검토 PASS**를 회신했다. 작성자는 Bash 12개 블록의 구문과 plist 파싱을 확인했다고 보고했고, 메인도 계획 XML 구문·UserName/HOST 및 로컬 근거 링크를 확인했다. 이는 실제 명령 실행·기능·Metal·무GUI 재부팅·최종 QA·Claude 외부 검토의 PASS가 아니다.
- [22:19][codex] [Claude 실행 인계문](../../../docs/handovers/task-010-launchdaemon-claude-handoff.md)을 준비했다. 현재 담당은 여전히 Codex다. 인계문 작성과 Claude 실제 호출·수신·주 작업 인수는 구분하며 실제 인수 시에만 메타데이터를 전환한다. 설계안은 미커밋·운영 미적용 검토안이다. Claude 외부 검토 wrapper의 Git 선택 파일 조건은 충족하지 않으며 외부 검토를 실행한 것으로 기록하지 않는다. 이를 위해 임의 커밋·push를 하지 않는다.
- [22:19][codex] 현재 `doing / waiting:user_decision`은 구체 전환 명령 확인과 서비스별 sudo 실행 단계 대기를 뜻한다. 계정·실행 파일·LAN·Qdrant 방식 선택은 다시 질문하지 않는다. 운영 변경·배포·계정 수정은 없으며 전체 이전 완료나 최종 요약을 선언하지 않는다. TheSecondBrain 문서는 변경하지 않았고 그쪽의 과거 계정 분리 계획보다 이번 사용자 지시를 우선하는 인계 근거를 남겼다.

## 현재 준비 파일과 다음 사용자 직접 sudo

- [2026-11-18 00:03][codex] 사용자 고정 Bash-c 입력 뒤 이전 arm은600초 만료였으므로 저장된 operator를 즉시 다시 실행했다. 실제 waiter25996/부모25972·경과35초와두원표적을검증해 GUI를disabled하고 PID3735에만TERM을보냈다. 그뒤 operator chain 검사가불통과해추가TERM없이STOP했다. 00:00:12 직접조회에서는helper/부모가여전히있고7431만loopback리슨, systemjob미등록이었다. 실패검사의정확한원인은미확정이며 정적/격리QA PASS를실환경성공으로해석하지않는다. 별도단계의수동guard도실패하여7431에는signal을보내지않았다. 사용자helper는180회대기후자체종료했고00:03:48 arm프로세스0개·gateway deep세항목true·7431리스너를확인했다. **현재 API는정상이며LAN 직접11434는앱서버종료로중단 상태다.**
- [2026-11-18 00:03][codex] 타이머/대기조정은중단하고단순한수동sudo bootstrap으로전환한다. root plist는기존검토본그대로(KeepAlive=true/UserNamebrown)다. 사용자가systemjob을등록하면먼저실제등록·설정·상태를검증하고, 현재API를유지중인7431을직전재검증후종료한다. 이미등록된launchd가포트해제후기동/재시도하므로새로운사용자타이머나추가입력시간에의존하지않는다. sudo는계속사용자가직접입력한다. 이전helper/arm은더실행하지않는다.

- [23:49][codex] 첫 대기 PID19359는 23:26에 경과27초로 확인됐으나 메인이 일회성 실행 코드를 준비하는 사이90초 기준을 넘어 operator가 NO CHANGE로 중단했다. 23:27:58에도 두 기존 listener가 유지됐고, 이후 대기는180초로 만료됐다. 사용자에게 메인 처리 지연과 무변경 상태를 알렸다. GUI disable·TERM·system bootstrap은 아직 실행하지 않았다.
- [23:49][codex] 시간 지연을 없애기 위해 `/tmp/task010-ollama-cutover.py`와 SSH 스트림 driver `/tmp/task010-cutover-driver.py`를 미리 준비했다. 별도 내부 Reviewer의 지적(후속 sudo 체인 물증, GUI 복구 경합, helper 실파일 해시, TERM 직전 전체 listener 재조회)을 보완했고 최종 코드 정적 검토 PASS, Tester의 OS mock 격리19개 사례 사전 QA PASS를 받았다. 사용자 명령은 정확한 전체 Bash-c 체인으로 변경하며, helper뿐 아니라 부모 UID·동일 TTY·실제 bin/bash·정확한 전체 후속 명령·시작 시각도 검증한다. staged helper 해시와 GUI not-running/disable-only→old TERM→새daemon/old종료확인후GUIbootout 순서를 적용한다. 검사와 signal이 원자적이라고 주장하지 않는다.
- [23:49][codex] **진행 중 operator**: 23:46:31 KST M4에서 uid501 PID23112(PPID23111), 시작시각 `Tue Nov 17 23:46:31 2026`, 명령은 Apple Python `- --arm`이다. 기존 home_ubuntu 경유 SSH로 메인이 직접 시작했고 600초 감시한다. 도구 session_id=29522, PID/시작 기록은 로컬 `/tmp/task010-armed-operator.json`에 보존했다. fresh한 정확한 사용자 Bash-c 체인이 나타나기 전에는 서비스를 변경하지 않는다. 23:48~49 조회에서 아직 새로운 입력/전환은 없었다. 사용자 재입력 후 자동 전환 출력을 해당 세션에서 확인하고 실제 기능 검증을 이어간다. 취소 요청 시에는 이 기록의 UID·명령·시작 시각을 재확인한 메인 소유 PID만 종료한다.

- [23:23][codex] 사용자에게 sudo-v → 검증된 비권한 대기 helper → sudo-bootstrap 명령을 제시했다. 실제 대기 프로세스를 조회했으나 아직 해당 경로의 프로세스는 없었다. 설치는 완료된 상태이며 중복 서버 종료·GUI launcher 변경·bootstrap은 아직 수행하지 않았다. 실제 대기 시작을 확인해야 종료와 기동을 짧은 간격으로 조정할 수 있으므로 사용자 직접 입력 상태를 기다린다. 추가 진행 승인을 요구하는 단계가 아니다.

- [23:20][codex] 비권한 포트 대기 helper 코드 검토 PASS를 수신했고 Tester는 격리된 14개 실패/성공 조건 사전 QA PASS를 기록했다. 메인은 실제 M4에서 helper의 2초 읽기 전용 대기를 실행해 예상 exit2와 기존 두 리스너 유지를 확인했다. 사전 고지 후 동일 helper를 M4 준비 폴더에 uid501/0600으로 추가했고 SHA 71a04159249260f703786b229df7bf5760aa6f67ed553cd1ac2a79a53013cc1d와 Bash 문법 통과를 확인했다. 사용자 sudo-v → 비권한 helper → 사용자 sudo-bootstrap 연쇄가 대기 상태임을 확인한 뒤 전환한다. 각 GUI/TERM 직전 실제 대기 프로세스의 유일성·정체·90초 미만 경과를 확인하며, GUI bootout만으로 새 daemon이 뜬 경우 새 PID를 종료하지 않는 Reviewer 지적을 실행안에 반영했다. 아직 사용자 실제 대기·bootstrap·기능 검증은 없다.

- [23:14][codex] 설치 완료를 재검증했다. `/Library/LaunchDaemons/com.miraclepenguin.ollama.plist`의 SHA f1019d26eda3960285104a677cf757757827084d279e29f476ae9b40140946a7, root:wheel644, UserNamebrown, 앱 내장serve·LANhost·모델경로가 정확했다. 사용자 직접 sudo bootstrap을 기다리며 LLM을 장시간 중단하지 않도록, 비권한/무변경 `wait-for-ollama-port.sh`를 추가했다. 이 helper는 root 실행을 거부하고 host/uid/설치해시를 확인하며, 리스너가 사라진 경우만 exit0, 오류나 기본180초 타임아웃이면 비zero를 반환한다. sudo·kill·설정변경을 포함하지 않는다. 사용자가 sudo-v와 sudo-bootstrap을 양쪽에 직접 입력하고 helper 대기를 알린 뒤, Codex가 실제 대기프로세스와 남은 시간을 확인해 중복 서버를 종료하는 조정 방식이다. 현재는 코드 검토 중이며 사용자 터미널 대기·기동은 아직 없다.

- [22:59][codex] 사용자의 Ollama 단일화·LaunchDaemon 계속 진행 승인을 수신했다. 22:57:57 현재 PID3735/7431과 준비 파일 SHA f1019d26eda3960285104a677cf757757827084d279e29f476ae9b40140946a7이 유지됐고, system plist는 없고 system job도 미등록이었다. 다음 사용자 동작은 brownjeon 터미널에서 검증된 파일을 root:wheel644로 설치하는 sudo 한 건이다. 이 동작을 기다리는 동안 기존 서버를 먼저 종료하지 않는다. 설치 뒤 파일 검증·서비스 전환·기능 확인을 Codex가 직접 이어가며 기동에 필요한 sudo도 해당 시점에 사용자에게 제시한다. 추가 계정/방식 선택을 다시 묻지 않는다.

- [22:51][codex] 사용자가 정확한 시작 시각·중복 생성 상황을 요청해 읽기 전용 기동 이력을 대조했다. PID3735는 2026-10-19 17:39:05, PID7431은 17:55:04 시작(15분59초 차이). 앱 로그에서 17:39 업데이트 후 새 서버 시작과 listen을 확인했고, 두 번째 서버는 17:41:08 생성된 Terminal→login→zsh4128의 자식이며 표준 입출력이 ttys001이었다. 중복 생성 경로는 기존 앱 서버 리슨 상태에서 별도 터미널 serve가 추가된 것으로 확인했다. 당시 앱의 연동 설정 실패 기록은 있으나 추가 serve의 입력 주체·동기는 시각 없는 히스토리로 확정할 수 없다. 현재 셸 시작 설정의 Ollama 자동실행도 발견하지 못했지만 과거 설정과 같다고 단정하지 않았다. [기동 이력 증거](../../../docs/verification/task-010/ollama-duplicate-startup-20261019.md)에 범위·근거·한계를 기록했다. ps의 TIME은 누적 CPU 시간으로 구분했다. 이번 조사 중 서비스·설정·sudo 변경은 없었다.

- [22:41][codex] 사용자 중복 구동·부하 질문에 따라 읽기 전용 재확인: 기존 PID3735/7431 리스너는 유지됐다. 조회 시 두 프로세스 CPU는 각각 0.0%, RSS는 16,240/30,768 KiB였고 양쪽 `/api/ps` 모델 목록은 비어 있었다. RSS는 프로세스별 집계이며 실제 물리 메모리 사용량을 단순 합산하지 않는다. 현재 모델 이중 상주는 관측되지 않았고, 두 서버를 새로 기동한 작업은 없다. 다음 전환의 목적은 기존 앱·터미널 중복을 단일 brownjeon daemon으로 정리하는 것이다. 서비스 종료·기동·sudo는 아직 수행하지 않았다.

- [22:33][codex] `search-first`를 적용해 기존 scripts·공용 도구 README·adoption 색인을 확인했다. 기존 API watchdog은 패턴 종료·SIGKILL을 사용하므로 Ollama 전환에 그대로 재사용하지 않았다. 이미 독립 검토한 전환 문서의 읽기 전용 블록과 XML을 재사용하며 새 자동화 실행기·의존성은 추가하지 않았다.
- [22:33][codex] 로컬 산출물: `scripts/launchd/com.miraclepenguin.ollama.plist`. 검토 문서의 XML과 동일함을 비교했고 UserName=brownjeon, 앱 내장 바이너리·LAN11434·기존 모델 경로를 유지한다. 사전 점검은 현재 app 0.40.6·GUI enabled·두 원표적·deep 세 항목 true로 실제 통과했다.
- [22:33][codex] M4 준비 경로: `/Users/brownjeon/services/home-m4-api/migration-task-010/com.miraclepenguin.ollama.plist` (uid501, 0600, 부모0700, 일반 파일). 기존 파일을 덮어쓰지 않고 O_EXCL/NOFOLLOW 및 동일 바이트 검증을 적용했다. 동일 SHA-256과 M4 plutil OK를 확인했다. system 대상은 아직 없다.
- [22:33][codex] 다음은 사용자가 brownjeon 터미널에서 이 파일을 `/Library/LaunchDaemons/com.miraclepenguin.ollama.plist`로 root:wheel644 설치하는 sudo 단계다. 이 설치 자체는 실행 중인 두 서버를 중지하거나 새 daemon을 bootstrap하지 않는다. 설치 뒤 Codex가 실제 파일·내용·권한을 확인하고 별도의 서비스 전환을 이어간다. 비밀번호는 받거나 기록하지 않는다.

## Ollama 실제 전환 완료·후속 Redis 준비 (메인 세션)

- [2026-11-18 00:19][codex] 사용자 단순 sudo bootstrap을 실제 확인했다. system job PID28497, uid501/PPID1, 앱 내장0.40.6, runs1/never exited. 00:12:03 기존 CLI7431의 UID·serve 인수·실제 바이너리·시작시각과 리스너 집합을 재검증한 후 SIGTERM으로 종료했다. 이미 종료한 앱3735와 함께 두 원표적은 사라졌고 단일28497만11434를 리슨한다. disabled GUI job bootout도 성공했다. 타이머 helper/arm은 폐기했고 다시 사용하지 않는다.
- [2026-11-18 00:19][codex] gateway 실제 인증을 사용한 임베딩 bge-m3는 HTTP200·1024차원·cached=false(0.134초), 생성 llama3.1:8b는 HTTP200·응답3자·eval_count3·총135ms(요청0.163초)였다. 첫 시도 출력이 도구 컨텍스트에서 유실되어 구조 검증을 재실행했고 현재 값은 모델 상주 뒤의 warm 측정이다. 키·입력 텍스트·벡터·생성 본문은 기록하지 않았다. /api/ps 두 모델의 size_vram>0와 새 daemon 로그 Metal 초기화·33/33 GPU offload를 확인했다. 이는 현 GUI 세션에서의 system daemon 검증이며 무GUI 재부팅 뒤의 Metal 확인을 대신하지 않는다.
- [2026-11-18 00:19][codex] M2 LAN과 M4 loopback/LAN 버전0.40.6, /health/deep ollama/redis/qdrant=true. Tester 독립 읽기 전용 QA가 job·단일listener·GUI비활성화·root파일SHA/권한·LAN/deep를 PASS로 확인했다. [실제 증거](../../../docs/verification/task-010/ollama-launchdaemon-20261118.md)를 정본으로 남긴다. 전체 task는 doing이다.
- [2026-11-18 00:19][codex] 다음 Redis는 기존 user agent PID1577, Redis8.6.2·loopback6379·RDB활성/AOFoff·기존config/데이터경로를 읽기 전용 확인했다. 해당 실행파일·설정·데이터·포트는 유지하고 brownjeon system daemon으로 옮기는 계획을 준비한다. 아직 Redis 운영 변경·sudo·기동중지는 없다.

- [2026-11-18 00:25][codex] Redis 사전 고지 뒤 BGSAVE 완료와 로컬 보호 백업(RDB/config/기존agent)을 직접 확인했다. snapshot00:20:57, 폴더0700/파일0600·원본일치, 기존서비스 PONG 유지. 기존키의 비모델 /v1/kb/collections는00:23:41 키없음401/키있음200이었다. [Redis 사전 증거](../../../docs/verification/task-010/redis-preflight-20261118.md)에 비밀 없이 기록했다. Redis 설치·중지·기동은 아직 없으며 현재 계획의 내부 독립 검토와 사전 QA를 진행 중이다.

- [2026-11-18 00:27][codex] 사전 고지 후 Redis plist를 M4 `/Users/brownjeon/services/home-m4-api/migration-task-010/com.miraclepenguin.redis.plist`에 신규0600 일반파일로 staging했다. SHA b91ced861f7b23cb97537934bd497cbd439b1573e6dd2fff0a3908960bb75d59·uid501·plutil통과와 기존Redis PONG을확인했다. 사용자 root설치 전에는중지/기동하지않는다. 자동stop→bootstrap연쇄는폐기하고, 사용자설치검증→메인fresh표적검증/비권한중지→실제정상저장/종료검증→사용자단순sudo bootstrap의분리절차를적용한다. sudo입력대기중중단수분영향을고지했다.

## Developer 기록

- [21:27][codex] task-010 클라이언트 설정 읽기전용 조사 완료(전체 이전 미완료). 지정된 개인 프로젝트 12개에서 `rg -l`로 endpoint 후보를 좁히고 관련 소스·설정만 확인했다. 회사 Odinue*·원본 회사 경로, 제외 디렉터리 본문은 조사 대상에서 제외했다. .env는 endpoint 키 allowlist만 파싱하고 scheme/host/port·userinfo credential 존재 bool만 출력했다. 키·토큰·URL query/userinfo 값은 출력하지 않았다.
- [21:27][codex] StockInvest: `src/lib/llm/provider.ts:49-51`은 DB `home_m4_api_base` → env `AI_API_BASE` → `http://192.168.219.100:8000` 순서다. `.env:61`도 해당 gateway 주소이며 `src/lib/rag/m4-kb.ts:173`도 같은 기본 주소다. `src`에서 테스트를 제외한 `probeOllamaPs|ollamaBaseFromApiBase|11434|/api/ps` 검색은 0건이었다. 이는 동일 VRAM 직접 probe 미발견이지 현재 직접 소비자 없음의 증명이 아니다.
- [21:27][codex] TradingInvest: `src/app/api/settings/llm-health/route.ts:24,32-34,72`는 gateway base의 포트를 `11434`로 치환해 전달하고 `src/lib/llm/health-probe.ts:116-122,180-181`에서 `/api/ps`를 직접 fetch한다. 로컬 `.env:61`의 gateway host가 그대로 쓰이면 `http://192.168.219.100:11434` 직접 진단이 가능하다. chat·KB는 gateway 경유다. 메인이 전달한 비활성 상태를 존중하며 기능 회복/변경을 새 목표로 삼지 않는다. 실제 호출·DB override·운영 배포본은 미조회다.
- [21:27][codex] TheCareerMng `.env:16` M4_API_URL / VoiceVault `.env:23` AI_API_BASE / bjj-trainning `.env:10` AI_API_BASE / TheMeal `.env:23` AI_API_BASE / TheKaiwa `.env:28` AI_API_BASE는 모두 `http://192.168.219.100:8000`이며 URL userinfo credential은 없다. 관련 코드 근거는 TheCareerMng `src/lib/m4-client.ts:3`, VoiceVault `src/lib/ai/llmClient.ts:118-119`, bjj-trainning `backend/src/services/classVideoService.js:24,90`, TheMeal `src/lib/ai/llmClient.ts:196-197`, TheKaiwa `src/modules/engine/adapters/llm/homeM4.ts:198-244` 및 `homeM4.provider.ts:17,56`이다. 로컬 설정 확인과 실제 운영 실행 여부는 구분한다.
- [21:27][codex] StockInvest `.env.example:128`와 TradingInvest `.env.example:55`의 `OLLAMA_BASE_URL=http://localhost:11434`는 example 설정이며, 확인한 runtime 호출 경로에서 해당 변수를 사용하는 fallback은 찾지 못했다. TheThinker·TheSecondBrain·TheTimer·TheRoute는 지정 검색어의 현재 소스 후보에서 직접 Ollama 소비 경로를 확인하지 못했다. TheAdmin의 Ollama 문자열은 수집/표시 후보였고 직접 소비 경로는 확인하지 못했다. 모든 문서·모든 언어·동적 주소·DB·운영 환경의 전수 검증은 아니다.
- [21:27][codex] home-m4-api `app/config.py:42`의 기본 Ollama base는 `http://localhost:11434`, `app/ollama_client.py:108`은 그 설정을 사용한다. `docs/local-llm.md` §3도 gateway → localhost Ollama 흐름이다. M4 운영 loopback 연결은 메인 실측 전달과 구분하며 본 역할은 원격 관측하지 않았다. 코드/설정/운영 수정·인증 변경·외부 전송·LLM 호출·테스트·모델 다운로드·서브에이전트 생성·커밋·push는 수행하지 않았다.

- [00:24][codex] Redis 부분 설계 완료: `scripts/launchd/com.miraclepenguin.redis.plist`와 `docs/plans/task-010-redis-launchdaemon.md` 초안을 작성했다. 작성 당시 plist에 `plutil -lint`를 실행해 OK를 확인하고 Python plistlib로 지정 필드 전체와 전달받은 실행 인자·작업 경로·로그·HOME·UserName의 일치를 비교해 PASS를 확인했다. Redis 실행 사용자가 root가 아닌 brownjeon으로 지정됐음을 정적으로 확인했다. 이는 운영 Redis 기동·인증·데이터 보존 검증이 아니다. SSH·운영 설치/변경·키 열람·LLM 호출·커밋·push는 수행하지 않았다. 이후 메인이 Reviewer 의견을 반영한 계획 파일은 재수정·재검증하지 않았다. 전체 task 완료는 아니다.

- [04:28][codex] OpenClaw gateway 부분 준비 완료: `scripts/launchd/stage-openclaw-gateway.py`와 `docs/plans/task-010-openclaw-launchdaemon.md`를 작성했다. Python compile/AST 검사 및 import-only 검증으로 고정 부모 경로·label·9개 환경 키 집합을 확인했다(PASS). import-only 검증에서 `main`은 실행하지 않았다. 도구의 실제 M4 실행·토큰 포함 원본 열람·운영 SSH·설치/서비스 제어·RPC/HTTP 검증·커밋·push는 수행하지 않았다. 따라서 운영 준비물 생성 성공이나 gateway 전환 완료를 의미하지 않는다. Reviewer 검토 중인 코드/계획은 이 기록 시 재수정하지 않았다.

- [04:53][codex] Qdrant online snapshot 격리 검증 도구 `scripts/launchd/verify-qdrant-snapshot.py` 작성 부분완료. Python3.9 grammar 검사와 static compile PASS, 최종 SHA256 `ea788ed79acec26620ecb3c5bdb0b507c669dae90456d15e16d5137f9e14b9c3`. 고정 바이너리/snapshot 해시·M4/uid/보호경로, reference 컨테이너의 고정 image/격리/자기 mount, native 새 경로와 loopback 포트, schema/count/aliases/전체 point digest/exact 검색 비교 및 자기 PID·생성 container ID 한정 정리와 private 상태 보존을 구현했다. 도구 import/main·운영/SSH·외부 네트워크·실제 복원·검색·cleanup 실행·commit/push는 수행하지 않았다. 실제 CLI/HTTP/스키마·검색 호환성과 데이터 보존은 실행 미검증이며 전체 이전 완료가 아니다. 기존 OpenClaw 보관 산출물은 수정하지 않았다.

- [05:01][codex] Qdrant verifier 검토 지적 수정 부분완료. Docker colima context/고정 socket, green/payload_schema, 응답32MiB·전체1GiB·collection5000points/64pages/batch256·전체30분/readiness120초 상한, cursor/ID 중복·빈페이지 거부, point SHA256 XOR+sum(mod2^256)+count 최종 hash와 3개 vector sample, bounded Popen capture, nonce 소유권과 create 불명상태 복구, log-driver none, 강제/비정상 종료 구분 및 자기 소유 cleanup을 반영했다. Python3.9 grammar/static compile PASS. SHA256 `c8d54a044b623617a7309dd44a38c09dc558dc321bd1bffa248933600fb04c64`. 도구 import/main·운영/SSH·실제복원·검색·cleanup·외부네트워크·commit/push 미실행이며 계획 파일 미수정. Reviewer/Tester 재검토 대상이고 전체 이전 완료가 아니다.

- [05:05][codex] Qdrant verifier 잔여 2건 수정: create 결과 불명 시 빈 이름조회만으로 cleanup 성공 처리하지 않고 소유 nonce/메타 검증된 ID의 실제 정리 성공 때만 unresolved를 해소한다. native readiness 후 자기 Popen PID의 LISTEN 주소가 정확히 127.0.0.1:16333/16334이고 각 포트 전체 listener PID 집합도 자기 PID뿐인지 확인하는 검사를 추가했다. Python3.9 grammar/static compile PASS, SHA256 `c4d85977704092b936c749da9daeb729b1133f3c1fad471b4b42c0e52aef6c1f`. main/운영 미실행, cursor 순서·HTTPConnection·계획 변경 없음. 재검토 대기인 부분완료다.

- [05:15][codex] 메인이 전달한 격리 실행 errno24/exit101 결과에 따라 verifier의 격리 자원 한도와 진단만 보완했다. reference nofile65536:65536 및 inspect 확인, native child preexec_fn의 RLIMIT_NOFILE65536, reference docker start -a 자기 Popen/0600 private log와 즉시 종료 감지, container 정리 후 attach client 별도 wait/terminate/kill·강제 종료 기록과 로그 FD 정리를 추가했다. Python3.9 grammar/static compile PASS, SHA256 `91215b1eb9d04635060af581cb9f061823734f9feee68dc82d1db4ca7dea8939`. 본 역할은 main/운영·SSH·재시험을 실행하지 않았고 시스템 전역/부모 프로세스 한도 변경이나 기존 서비스 조작은 없다. Reviewer/Tester 재검토 대기인 부분완료다.

- [05:18][codex] `scripts/backup_qdrant.sh` native 이전 준비 부분완료: loopback URL/native snapshots·logs/umask077, Bash3.2 while-read 배열과 JSON 실패 중단, native 복원 file URI 주석을 반영했다. purge는 native root 내부 정규화·symlink 거부·old storage/migration 보호경로 overlap 거부 후 dir_fd/fwalk로 제한하고 기존 14일 mtime 정책을 유지한다. /bin/bash 3.2.57 확인 및 -n 구문 PASS. SHA256 `6d7a99ff0c78c7dbd32d33482aef71575a06a88eef3d2265e0e4e617f084470b`. main/운영·기존 데이터 정리·mock 테스트·cron/LaunchAgent 설치·권한 변경은 실행하지 않았고 verifier는 수정하지 않았다. 실제 백업/정리보호 검증과 Reviewer 검토는 메인 후속 대상이다.

- [06:11][codex] `scripts/launchd/finalize-qdrant-native.py` C 최종 전환 도구 초기 구현 부분완료(829줄). 무인자 변경없음/read-only preflight/명시 execute 구분, 고정 SHA library 재사용, 원본 fullID·정책·image·mount와 child 정체 재확인/직접 정상 TERM, coldcopy·snapshot·native 논리 동등비교/Redis 다중 관측/자기자원 정리 후 VM stop·GUI 보존/사용자 sudo 대기 receipt를 구현했다. Python3.9 grammar/static compile PASS, SHA256 `fb17a8b337f703f9f770ba44a41eb45a018ebbe2d652a105ae723f8233af9d78`. import/main/preflight·운영·SSH·원본데이터본문·sudo·commit/push 미실행이다. 실제 명령/설정 형식·library 호환·실패 중간 상태·coldcopy 경쟁/cleanup 재진입은 독립 검토 대상이며 native/data 부모 사전 검증 보강 필요 가능성을 메인에 전달했다. 원본 중단/최종 이전 완료가 아니며 검토를 위해 코드 수정을 멈췄다.

- [06:16][codex] C 도구 검토 필수 보완 부분완료: override의 enabled/disabled 및 정확 경계·중복/미파싱 거부, native/data 부모·보호영역 경계, source scan/copy의 /부터 anchored dir_fd·fwalk onerror raise·file nofollow/nonblock/fstat 사전사후 identity 검증과 destination exclusive fd 쓰기를 반영했다. coldcopy는 exporter 작업 사본으로 명시하고 exporter 종료 후 원본 SOURCE의 최초 identity/SHA 재확인을 추가했다. Python3.9 grammar/static compile PASS, SHA256 `b8674197eecae83e437539350d10995bc1743bc7929a13c8acb9a558ed664cd9`. import/main/운영·실데이터본문 열람은 미실행이며 경합/권한 오류 회귀는 Tester 재검토 대상이다.

## QA 기록

- [23:19][tester/codex] wait-for-ollama-port.sh 사전 QA **PASS**. 원본 Bash 문법, plist 파싱·SHA·UserName·프로그램·LAN host를 확인했다. 절대 명령을 /tmp의 가짜 명령으로 치환한 격리 복사본에서 14개 케이스를 실행했다: 빈 포트만 exit 0·모의 bootstrap 실행; 점유 타임아웃 exit 2; lsof 오류·경고·비정상 빈 성공, 기존 job·job 조회 오류, 해시·권한·UID·호스트 불일치, 인자 0·181·abc는 exit 1이며 모의 bootstrap 미실행. 임시 파일은 삭제했다. 모의 sleep을 사용하여 실제 180초 경과와 운영 경합은 검증하지 않았다. 실제 M4·sudo·launchctl·Ollama·Redis·운영 서비스에는 접근하지 않았다. 메인의 2초 M4 확인은 본 역할 실측에 포함하지 않는다. 이는 helper 사전 QA에 한정되며 운영 전환·기능·Metal·재부팅·최종 QA PASS가 아니다.

- [23:46][tester/codex] `/tmp/task010-ollama-cutover.py` operator 사전 격리 QA **PASS**. 원본을 import만 하고 config·프로세스·리스너·launchctl·시그널·시간을 모두 mock으로 대체한 19건을 실행했다. 정확한 대기 helper/부모 Bash 체인만 인정하고 UID·TTY·실행 파일·인수·경과 시간 불일치를 거부했다. 설정 불일치/중복·오래된 대기자에서 TERM 없음, 정상 경로는 기존 두 PID에만 TERM, GUI disable 실패·timeout에서 이전 enabled 상태 원복과 TERM 없음, 미지 리스너 등장 시 추가 TERM 중단, 기존 프로세스 종료 및 새 daemon 단독 리슨 뒤에만 GUI bootout, bootout 실패 시 daemon 유지·미완료 표시, 기존 프로세스 잔존 시 완료 미판정을 확인했다. 실제 M4·sudo·launchctl·ps/lsof·kill·Ollama에는 접근하지 않았다. 메인의 M4 ps 형식 프로브는 본 역할 실측에 포함하지 않는다. 실제 프로세스 경합·daemon 기동·모델·Metal·재부팅·운영 QA는 미검증이다.

- [2026-11-18 00:18][tester/codex] Ollama 전환 후 독립 읽기 전용 QA **PASS**(직접 관찰 00:17:49 KST). system/com.miraclepenguin.ollama는 running PID28497·UserNamebrownjeon, ps UID501/PPID1이며 11434 리스너는 이 PID 하나였다. 이전 PID3735/7431은 ps에 없었다. gui/501/com.ollama.ollama는 disabled이고 job은 미등록이었다. system plist는 일반 파일 root:wheel 0644, SHA f1019d26eda3960285104a677cf757757827084d279e29f476ae9b40140946a7 및 UserNamebrownjeon을 확인했다. M4 loopback·M4 LAN·M2에서 LAN `/api/version`은 HTTP200 0.40.6, M4 `/health/deep`은 HTTP200 ollama/redis/qdrant 모두 true였다. sudo·종료/기동·설정 변경·실제 LLM 호출·키 열람은 하지 않았다. 생성·임베딩·Metal·화면 로그인 없는 재부팅 및 다른 서비스 전체 이전은 이 QA 범위 밖이고 검증하지 않았다.

- [2026-11-18 00:28][tester/codex] Redis 전환안 **정적 QA PASS**(독립 Reviewer 최종 재감사 별도). 검토한 plist SHA b91ced861f7b23cb97537934bd497cbd439b1573e6dd2fff0a3908960bb75d59: Label, UserNamebrownjeon, redis-server·redis.conf 인자, WorkingDirectory, HOME, stdout/stderr, RunAtLoad, KeepAlive 9개를 문서의 메인 실측 기준과 대조했다. 수정 전 PID 파이프라인에 대해 Redis 역할의 가짜 명령이 PID 출력 후 exit42할 때 원래 Bash pipeline이 exit0으로 오류를 가리는 것을 로컬에서 재현해 메인·Reviewer에게 보고했다. 수정안(plan SHA 9e9352d96256ddd3f4eb795fbd8fe9e4d1b017c8fa34d227481d699d436aa1c4)은 자동 stop→bootstrap 연쇄와 해당 파이프라인을 없애고, Redis 중지 후 GUI/PID/포트 부재와 최종 RDB 저장·정상 종료를 각각 확인한 다음 사용자 sudo bootstrap을 별도 제시한다. 코드 블록 5개는 bash -n만으로 구문 검사했다. 이는 수동 절차의 문서상 순서 검토이며 실제 검사·오류 분기가 실행됐다는 뜻이 아니다. 본 역할은 M4 SSH·Redis·sudo·서비스 변경·데이터/키 접근·실제 LLM·재부팅을 수행하지 않았으며 운영 Redis 기동·RDB 보존·API 인증·무GUI 동작은 검증하지 않았다.

## Redis 사용자 설치 대기 (메인 세션)

- [2026-11-18 00:33][codex/검토 수신] Redis 분리형 전환 계획·plist 및 Ollama 현재 운영문서에 내부 Reviewer 정적 검토 PASS, Tester plist 정합성/Bash구문5블록/실패중단흐름 사전정적 QA PASS를 수신했다. 이전 자동PID파이프라인/stop→bootstrap연쇄는 제거했다. 실제Redis전환은아직수행하지않았고파일staging/보호백업만완료다.
- [2026-11-18 00:33][codex] 다음은 사용자가M4터미널에서staged Redis plist를 root:wheel0644로설치하는명령한건이다. 설치뒤메인이원본SHA·UserName·실제설치물·경로/권한을검증한다. Redis중지는설치확인응답뒤사전중단고지및fresh표적검증을거친다. 정상저장·종료가확인된경우에만사용자단순sudo bootstrap을제시하며응답지연시기동직전표적/빈포트를재확인한다. Redis와다른서비스이전·무GUI재부팅은미완료이며task doing유지. README와local-llm의Ollama복구안내는실제systemjob및사용자직접sudo기준으로정정했고git diff --check를통과했다. commit/push없음.

## Redis 정상 종료·사용자 기동 대기 (메인 세션)

- [2026-11-18 04:13][codex] 사용자 설치완료 응답 뒤 system Redis plist를 root:wheel0644·일반파일·SHA b91ced861f7b23cb97537934bd497cbd439b1573e6dd2fff0a3908960bb75d59·UserNamebrownjeon·기존인자/로그/작업경로/HOME·plutil통과로 검증했다. 새 system job/override 미등록을 확인했다. 기존키 비모델인증 HTTP200, GUI/INFO PID1577 일치·UID501·실제8.6.2바이너리·설정SHA·단일6379·save정책·RDB정상과로그inode/offset을 확인했다.
- [2026-11-18 04:13][codex] 사전중단고지후 비권한 brew services stop redis를1회실행(exit0). 기존PID1577이 04:13:09.609 DB saved on disk, 04:13:09.611 clean exit를남긴뒤종료했다. 기존GUI job·PID·6379listener·원래agent파일부재를확인했다. 최종RDB37846bytes/SHA a8326b0f1d6e31dc35dbc6fde8a4e068fee1d8777da1ac7f599a069f75618581를 기존보호백업폴더의 dump-final-shutdown.rdb로0600 별도보존했다. 원본/이전스냅샷 덮어쓰기없음. 상태JSON은M4 migration-task-010/redis-stop-state-20261118.json.
- [2026-11-18 04:13][codex] **현재 Redis는중지상태이며 API인증·rate limit·usage·KB메타요청이실패할수있다.** 사용자 직접 sudo bootstrap을 즉시 제시한다. 아직Redis LaunchDaemon기동·재기동후데이터/인증·무GUI검증을완료로판정하지않는다. AI sudo·gitcommit/push없음.

## QA 기록 — Redis 실제 전환 후

- [2026-11-18 04:21][tester/codex] Redis 전환 후 독립 읽기 전용 QA **PASS**(04:19:57~04:20:50 KST 직접 확인). `system/com.miraclepenguin.redis` running PID63710·UID501/brownjeon·PPID1·runs1, Redis8.6.2 process_id63710. 6379 IPv4/IPv6 loopback 리스너 두 소켓은 같은 PID63710이며 이전 PID1577은 ps에 없었다. IPv4/IPv6 PING은 PONG, INFO persistence는 loading0·AOF0·BGSAVE 진행0·최근 결과ok였다. db0 요약은 그 시각 191 keys/163 expires이며 만료·쓰기 때문에 고정 일치를 요구하지 않았다. 기존 gui job은 미등록이고 기존 LaunchAgent 파일은 부재였으나, GUI override 자체는 **enabled**로 관찰됐다. 따라서 disabled라고 표시하지 않는다.
- [2026-11-18 04:21][tester/codex] system plist는 root:wheel 0644 일반 파일, SHA b91ced861f7b23cb97537934bd497cbd439b1573e6dd2fff0a3908960bb75d59·UserNamebrownjeon·지정 Redis 실행 파일/설정 인자·WorkingDirectory 일치. 현재 RDB는 일반 파일 37,846 bytes, SHA a8326b0f1d6e31dc35dbc6fde8a4e068fee1d8777da1ac7f599a069f75618581로 전달받은 최종 종료 백업 해시와 일치했고 해시 중 inode·크기·mtime이 유지됐다. 디스크 바이트 일치는 이후 쓰기·만료를 포함한 전체 데이터의 무손실 증명은 아니다. `/health/deep`은 HTTP200 및 ollama/redis/qdrant 모두 true였다. 최초 배정에서 명시 허용한 Ollama job 단순 상태도 running PID28497으로만 확인했다. 사용자키 인증401/200은 메인 수행으로 본 역할 실측이 아니다. sudo·서비스 변경·실제 LLM·Redis 키/값 열람은 수행하지 않았다. 전체 서비스 이전, 무GUI 재부팅, 장기 지속성 검증은 이 QA 범위 밖이다.

## Redis 전환 확인·OpenClaw 조사 (메인 세션)

- [2026-11-18 04:18][codex] Redis system job running PID63710/UID501/PPID1, runs1/never exited, start04:17:28. 기존PID1577·GUI job·기존agent파일은부재. GUI override자체는enabled이며파일부재로자동등록을막은상태다. Redis8.6.2·동일config/loopback v4/v6 PONG. loading0·최근BGSAVE statusok·AOFoff. 최종RDB37846bytes/SHA a8326b0f1d6e31dc35dbc6fde8a4e068fee1d8777da1ac7f599a069f75618581가종료백업과같고, 새PID로그는RDB로드191 keys/1 expired·0.001초·ready를확인했다. 만료와동시쓰기를숫자일치조건으로삼지않았다.
- [2026-11-18 04:18][codex] 기존StockInvest키 비모델인증은키없음401/기존키200, deep의ollama/redis/qdrant모두true. 새키발급·키값/응답본문출력없음. 기존서버종료04:13:09에서새ready04:17:28까지약4분19초의중단이있었다. Tester독립읽기전용QA의직접범위와API키검증메인범위를구분한다. Redis현세션전환은완료이고무GUI시험은남았다.
- [2026-11-18 04:19][codex] 다음OpenClaw를읽기전용조사: GUI gateway PID1573·node25.6.1·loopback18789/18791/18792, package2026.3.13과기존service환경의버전표시2026.2.15가다름을관측했다. 메타데이터만으로실제실행버전변경이라고단정하지않고구동gateway probe를추가확인한다. gateway토큰환경은키이름만출력했고비밀값은출력하지않았다.
- [2026-11-18 04:21][codex] daily기존RunAtLoad=true·매일23:00·최근exit0. 실제스크립트는정적메모초안을파일로쓰며등록/부팅때도오늘초안과최신초안을덮어쓴다. GUI/NFS/외부메시지의존은조회한스크립트에서발견하지않았다. 사용자에게23시예약만실행 vs백업후기존RunAtLoad유지의선택을비동기로질문했고응답전daily설정변경/기동을하지않는다. Gateway독립준비는계속한다.

## QA 기록 — OpenClaw gateway staging 사전 검증

- [2026-11-18 04:31][tester/codex] staging 유틸 격리 사전 QA **PASS** (SHA `624471def999ad98f77dea32f64435817e19a8dc5e766e53d1a4935ce8f20e71`, Python compile 성공; 독립 Reviewer 판정과 별도). 고유 임시 디렉터리에서 가짜 plist·비실제 토큰과 UID/eUID·호스트·launchctl 조회·고정 경로 mock을 사용했다. 9개 그룹: 정상 백업의 원본 바이트 일치·UserName만 추가·기존 전체 필드/환경 보존·생성 디렉터리 0700/파일 0600·캡처 출력 내 가짜 토큰 없음; 잘못된 UID·호스트·부모 권한·부모 symlink; 기존 root plist·등록된 job·조회 오류; 원본 소유자 오류·환경 누락/추가·빈 토큰; 기존 백업/스테이징 파일 덮어쓰기 거부; 중간 쓰기 실패와 재시도의 원본·기존 산출물 보존. 임시 산출물은 검사 후 삭제했다. 오류는 `main()` 예외로 확인했으며 최상위 CLI 예외 처리의 실행 출력은 별도 시험하지 않았다. 실제 M4·sudo·운영 launchctl/서비스·실제 토큰은 접근하지 않았고, 운영 전환·인증 기능·무GUI 재부팅·전체 이전은 검증 범위 밖이다.

## OpenClaw 제외·Qdrant Q2 착수 (메인 세션)

- [2026-11-18 04:38][codex] 사용자답변 “OpenClaw는 삭제할 계획이라서 별도의 설정은 하지 않아도 돼”를반영해gateway/daily모두이전범위에서제외했다. 관련Developer/Reviewer를중단했고삭제·중지·설정변경을실행하지않았다. M4스테이징유틸도미실행이다. 로컬미사용도구는실행경로에서철회보관하고계획을철회표시했다. 기존RunAtLoad/23시일정·초안파일은그대로다.
- [2026-11-18 04:38][codex] Qdrant읽기전용조사: 기존colima에서home-m4-qdrant 1개만실행, imagev1.12.4·단일노드·bind마운트~/services/qdrant_storage·loopback6333/6334. 13collections/합계13983points·모두green, aliases0. payload/벡터본문은출력하지않고컬렉션식별자는해시로만표시했다. colimaCLI최초minimalSSH PATH에서lima조회실패했으나child프로세스PATH에Homebrew를명시하자status정상(vz/aarch64/docker/virtiofs). 패키지/환경설정수정없음. 이미지에curl/wget은없고/bin/bash는있다.
- [2026-11-18 04:38][codex] 공식GitHub release API에서v1.12.4 macOSarm64아카이브22943654bytes를확인했다. SHA공식digest는미제공이다. 기존서비스를유지하며파일준비·snapshot/격리복원·검색대조를선행하고,최종전환에서는snapshot이후쓰기를잃지않게원본coldcopy와격리exporter방식을검토한다. 기존VM/container/data를최소14일보존하고삭제는별도승인원칙유지.

## QA 기록 — Qdrant snapshot verifier 사전 격리 검증

- [2026-11-18 04:56][tester/codex] 초기 verifier SHA `ea788ed79acec26620ecb3c5bdb0b507c669dae90456d15e16d5137f9e14b9c3` 격리 사전 QA **FAIL**. `inventory()`에 동일 `next_page_offset`을 계속 돌려주는 mock을 넣었을 때 거부 없이 여섯 번째 scroll을 요청했고 테스트가 강제 중단했다. 운영에서는 무한 요청·메모리 증가 위험이 있으므로 재검토·수정 후 재시험이 필요하다. 실제 운영 verifier는 실행하지 않았다.
- [2026-11-18 04:56][tester/codex] 같은 버전에서 Python 3.9 구문 파싱 및 현재 interpreter compile, 가짜 HTTP의 chunked/Content-Length 잘림·비200·오류 JSON 거부, digest의 입력 순서 불변·payload/vector 손실·count 부족 검출, 명명·sparse query 구성과 검색 점수/경계 tie 비교는 통과. mock main의 preflight 실패·기존 이름 충돌·create 실패에서 Popen 또는 기존 컨테이너 정리가 없었고, 성공·비교 중 예외 흐름은 생성한 가짜 ID와 자기 mock Popen만 정리했다. 격리 경로·snapshot readonly·network none 인자, 단계/status 증거와 stdout의 가짜 기밀/collection명 비노출을 확인했다. 임시 자료는 삭제했다. Python 3.9 실제 interpreter 실행, 실제 Docker/HTTP, M4, 실데이터·운영 서비스는 검증하지 않았다.

## QA 기록 — Qdrant verifier 수정본 격리 재검증

- [2026-11-18 05:07][tester/codex] 최종 SHA `c4d85977704092b936c749da9daeb729b1133f3c1fad471b4b42c0e52aef6c1f` **사전 격리 QA PASS**(독립 Reviewer 판정 별도). create timeout 후 조회 공백·nonce 불일치·rm 실패는 cleanup 불명·실패로 기록하고 미식별 대상은 삭제하지 않았으며 nonce·정확 메타 일치 및 stop/rm 성공에서만 해소했다. 자기 mock native PID의 두 loopback listener는 허용하고 타 PID 중복·wildcard·다른 PID·누락·lsof 오류는 거부했다. 반복 cursor·중복 ID·count 부족/초과·논리 digest 순서/손실·payload_schema·red 거부와 readiness interrupt, Python 3.9 구문 파싱 및 현재 interpreter compile을 회귀 확인했다. socketpair(AF_UNIX IPC)와 실제 stdlib HTTPConnection으로 Connection: close Content-Length/chunked 정상 응답 및 Content-Length 잘림 거부를 시험했다.
- [2026-11-18 05:07][tester/codex] 직전 SHA `c8d54a044b623617a7309dd44a38c09dc558dc321bd1bffa248933600fb04c64`에서 별도로 고정 Docker context 인자·endpoint 불일치 중단, green/개수 상한·chunked 잘림/크기 제한, named sparse 쿼리 구성, 자기 Popen/생성 ID cleanup, SIGKILL·reference exit137 실패, log-driver none/network none·snapshot readonly·격리 경로·출력 비노출을 mock 시험했다. 테스트 중 이전 SHA는 교체되었으며 해당 세부 항목을 최종 SHA에서 전부 재실행했다고 주장하지 않는다. cursor 역행 자체는 고유한 전체 집합과 count·digest가 일치하면 독립적인 실패 조건으로 취급하지 않았다. 실제 Python 3.9 실행·Docker·M4·실데이터·운영 서비스·snapshot 복원·무GUI 재부팅은 미검증이다. 임시 테스트 파일은 삭제했다.

## Qdrant 온라인 보존·격리 호환성 검증 준비 (메인 세션)

- [2026-11-18 05:08][codex] 사전고지후공식v1.12.4macOSarm64archive22943654bytes를M4qdrant-native0700폴더에준비했다. localarchiveSHA0ef254473a46500f1d49eb1a212575d820b331d9afcfda1bd9ad20b5e030a3c7, binarySHA9c35aa93e2bc44260e991e1b220cd59e3eed82e7ac12133ae33dabfdd6a8f9b9, Mach-Oarm64/--version1.12.4. 공식digest미제공이라서명검증으로주장하지않는다.
- [2026-11-18 05:08][codex] 기존서비스유지상태로04:46~47fullsnapshot생성/다운로드250267136bytes/SHA8bc0795b9bb6160a0b3fca9892770a220af53b28f38716936f2b4ccce3d201ba. private qdrant-online-backup-20261118폴더0700에snapshot/inventory/manifest0600으로보존했다. 현재원본은그뒤추가쓰기를계속받을수있어최종전환용data로무조건승격하지않는다.
- [2026-11-18 05:08][codex] 05:07새deep조회도ollama/redis/qdrant=true. M4여유223.69GiB/VMoverlay약18GiB·테스트16333/4빈포트. backup관련cron/LaunchAgent등록없음을현재실측했다. 기존backupscript는Bash3.2미지원mapfile을쓰며native전환후보완예정이나새cron등록은하지않는다.
- [2026-11-18 05:08][codex] verifier첫격리QA에서반복cursor결함을검출해운영실행전보완했다. 최종c4d859...f6c1f는고정context/endpoint·반복/개수상한·streaming전체논리해시·HTTP/시간/바이트제한·자기소유cleanup불확실성표시·실제loopback/PID검사를포함한다. Tester재시험PASS를수신했고Reviewer최종판정뒤실격리실행한다. 관찰된기존서비스장애가아닌사전코드결함이다.

## Reviewer 기록 — Qdrant 사전 정적 검토

- [05:10] Codex: verifier SHA c4d85977704092b936c749da9daeb729b1133f3c1fad471b4b42c0e52aef6c1f 및 이전 계획 정적 검토 PASS. 미확정 컨테이너 정리 실패 처리, 시험 포트 소유 확인, 검색 오차와 미검증 범위를 확인. 실제 격리 복원·운영 전환·기능 QA는 본인이 실행하지 않음.

## QA 기록 — Qdrant FD 한도 수정 격리 검증

- [2026-11-18 05:16][tester/codex] verifier SHA `91215b1eb9d04635060af581cb9f061823734f9feee68dc82d1db4ca7dea8939`의 FD 한도·참조 attach 변경 관련 사전 격리 QA **PASS**(Reviewer 검토 별도). Python 3.9 구문 파싱·현재 interpreter compile 및 6개 mock 그룹: child limit callback이 RLIMIT_NOFILE soft/hard 65536을 지정하며 실제 부모의 조회 한도는 변하지 않음; 정상 create의 Docker nofile 65536:65536·log-driver none, 고정 context의 소유 ID `start -a`, private reference.log 0600, native 자식 preexec callback 연결; reference 조기 종료 실패; reference Popen 오류 시 생성 소유 ID만 stop/rm; attach client terminate 후 kill이 필요한 경우 별도 forced 기록 및 실패; inspect nofile 불일치 거부. 실제 `resource.setrlimit`·M4·Docker·네트워크·운영 서비스는 실행하지 않았다. 실제 FD 상한 적용, Qdrant 복원·데이터 비교 및 재부팅은 이 검증의 보장 범위 밖이다. 임시 자료 삭제.

## Qdrant A 통과·B root 설치 대기 (메인 세션)

- [2026-11-18 05:23][codex] 첫실격리시험은nativefile한도256에서errno24/exit101로실패해증거보존/임시자원정리했다. 기존Dockernofile65536/65536과Mackernelmaxperproc92160을직접확인하고테스트child/reference개별한도를65536으로설정했다. 시스템전역/기존VM한도변경없음.
- [2026-11-18 05:23][codex] codeSHA91215b1eb9d04635060af581cb9f061823734f9feee68dc82d1db4ca7dea8939의Reviewer정적/Tester관련격리QA PASS후05:17~18실행했다. 같은snapshot두복원본의13collections13983points전체논리pointID/vector/payloaddigest·schema/count/aliases·1e-5검색동등검증PASS. native/reference/client모두exit0·normaltrue·cleanuptrue·forcedfalse. private로그/상태/데이터원문은M4에만보존. [실행증거](../../../docs/verification/task-010/qdrant-snapshot-compatibility-20261118.md).
- [2026-11-18 05:23][codex] 운영static3파일의ReviewerPASS수신후M4에config0600·stagedplist0600을준비했다. UserNamebrownjeon/NoSnapshotFlag/soft+hard65536·고정localbinary·loopback/동일freshproductionstore설정. root대상/job/override부재를재확인했고아직root설치/기존Qdrant중지/Colima정지없다. 사용자rootinstall한건을기다리고설치검증뒤최종coldcopy/finalsnapshot단계로진행한다. 기존원본14일보존조건유지.
- [2026-11-18 05:23][codex] 백업script의native경로/Bash3.2/보존정리안전보완을별도검토·격리회귀중이다. 실제cron/backupagent등록0이며새등록/실데이터script기동없다. 백업PASS나자동백업운영완료로아직표시하지않는다. 앱코드release/gitpush없음.

## QA 기록 — Qdrant native 백업 스크립트 격리 검증

- [2026-11-18 05:25][tester/codex] 최종 SHA `f60d218baee21be5ac9597db21ddf0ee29ab1681aac06d8d408d9aac4c7619c3` 사전 격리 QA **PASS**(Reviewer 판정 별도). 실제 Bash 3.2·가짜 curl·표준 Python·고유 temp HOME으로 collection 0개, 목록 JSON 오류, snapshot HTTP 실패/잘못된 JSON·status·name의 exit2 및 purge 생략, 한 collection 성공·다른 하나 실패 시 purge 생략, 복수 정상 snapshot, native의 16일 전 가짜 snapshot 삭제·최근 파일 보존, 기본 log dir 0700/log 0600을 확인했다. 기존 qdrant_storage, migration-task-010과 하위 및 상위 선택은 purge를 생략했고, selected symlink와 내부 파일·디렉터리 symlink의 가짜 보호 대상은 보존됐다.
- [2026-11-18 05:25][tester/codex] 이전 SHA `6d7a99ff0c78c7dbd32d33482aef71575a06a88eef3d2265e0e4e617f084470b`는 잘못된 POST JSON을 성공 처리하고, 경로 검사 후 중간 snapshots 디렉터리를 보호 경로 symlink로 교체 시 가짜 보호 snapshot을 삭제하는 결함을 재현했다. 최종 SHA의 순차 dirfd+NOFOLLOW 검증에서 해당 중간 요소 개방 전·후 교체와 파일 stat 후 symlink 교체를 mock했을 때 가짜 보호 대상은 세 경우 모두 보존됐다. temp 자료 삭제; 실제 M4·Qdrant·네트워크·cron·사용자 데이터는 건드리지 않았다. 실백업 생성·자동 실행 성공은 검증하지 않았다.

## 운영 설치 대기·백업 준비 확인 (메인 세션)

- [2026-11-18 05:27][codex] backupscript 최종SHAf60d218baee21be5ac9597db21ddf0ee29ab1681aac06d8d408d9aac4c7619c3에Reviewer정적재검토PASS·TesterBash3.2/fakeHTTP/보존경로·중간path교체회귀PASS를수신했다. 실제운영script수행/삭제/스케줄등록은없다. 05:26:01M4native/backup_qdrant.sh에새0700파일로준비하고동일SHA·M4Bash-n통과만확인했다. 기존M4두legacybackupscript는변경하지않았다. 새기본snapshot정리범위는native루트내이며원본old/migration자료는보존한다.
- [2026-11-18 05:27][codex] 이제사용자에게Qdrant의stagedplist root:wheel0644설치만제시한다. 이는서비스기동/중지가아니다. 기존Qdrant/VM은계속실행되며root설치확인뒤C최종스냅샷/쓰기보존전환을준비한다. 기존root파일부재가드를포함해다른파일을덮어쓰지않고, AI sudo/gitpush는하지않는다. 전체task는doing이며무GUI재부팅은남았다.

## Qdrant root 설치 확인·최종 실행 준비 (메인 세션)

- [2026-11-18 06:08][codex] 사용자최종전환진행지시에따라05:53:51 root설치물9f981...6310/root:wheel0644/UserNamebrown/nofile65536/인자·설정SHA를검증했다. 새systemjob/override없음·productiondata미생성·기존deep모두true·원본containerup,GUIcolimajobnotrunning을확인했다.
- [2026-11-18 06:08][codex] 실제oldentrypoint의PID1bash TERMtrap/wait중단위험을읽고검토했다. 첫dockerstop대신원restart정책private보존→restartNo→fresh qdrantchild직접TERM→정상exit/stopped확인으로안전한동결을준비한다. 원본fullID63d56c63618880bcb2847931ce43aa69e8380d59ddd891fdea1880d9b43fc4c7,child7/startticks628·exe/qdrant/qdrant실측,실제TERM직전재검증한다. 아직policy변경/신호/중지없음.
- [2026-11-18 06:08][codex] EVAL_RO로kbindex/kbcoll의model/dim만메모리로읽어13개와Qdrantnames의missing/extra0을확인했다. 원본storage메타walk31215entries/symlink0/special0. Colima원agentSHAa1589dcef34b4b50ade4fa81dfa03bbd19f90817d89d9f74656c3686d68093d8;DNS는limactl1731 TCP53만(UDP53없음),qdrantportssh1799. 원본중단전최종도구검토/격리QA를완료한다.

## QA 기록 — Qdrant 최종 전환 도구 초기 격리 검증

- [2026-11-18 06:14][tester/codex] C 도구 초기 SHA `fb17a8b337f703f9f770ba44a41eb45a018ebbe2d652a105ae723f8233af9d78` 사전 격리 QA **FAIL**. fake source 사전 scan 후 파일을 외부 fake 개인파일 symlink로 바꾸면 후속 scan 오류로 실패하지만 이전에 외부 내용이 frozen-storage로 복사됐다. 또한 `scan_tree` 하위 scandir의 mock PermissionError가 무시되어 빈 dict로 성공했다. 원본 실제 데이터·M4 접근 없이 고유 임시 디렉터리에서 재현했고 메인/Reviewer에 보고했다.
- [2026-11-18 06:14][tester/codex] 동 SHA의 부분 통과 범위: 무인자/잘못된 인자·preflight 실패에서 transition 없음, 정상 mock 제어 순서와 각 중간 실패의 후속 VM retire/receipt 차단, fake /proc + shell mock으로 exe/start tick 불일치 시 신호 방지, restart=no 뒤 guard 실패, 정체 불명 exporter 미삭제·자체 mock PID/ID 정리, 원본 상태 미확정시 cold copy 금지 및 stdout 내 fake 기밀 비노출. 실제 운영 명령·SSH·Docker·네트워크·실데이터·생성/전환은 미실행이며 이 부분 통과는 전체 PASS가 아니다. 임시 자료 삭제.

## QA 기록 — Qdrant 최종 전환 도구 수정본 격리 재검증

- [2026-11-18 06:18][tester/codex] C 도구 SHA `b8674197eecae83e437539350d10995bc1743bc7929a13c8acb9a558ed664cd9` 사전 격리 QA **PASS**(독립 Reviewer 판정 별도). 이전의 source symlink 교체 재현을 os.open 직전 수행했을 때 거부하고 외부 fake 개인파일 내용이 목적지에 쓰이지 않았으며, 하위 scandir PermissionError도 전파됐다. 정상 anchored copy의 논리 내용/hash 비교, native data 상위의 uid/mode/symlink·source 중첩 거부, launchd override의 true/false/enabled/disabled·미파싱/중복 거부, 원본 tree 변경이 VM stop을 차단하는지 확인했다.
- [2026-11-18 06:18][tester/codex] 같은 SHA에서 무인자·잘못된 인자·preflight 실패 시 transition 미호출, mock 성공 시 freeze→export→compare→자체 cleanup→VM retire→receipt 순서, 각 freeze/export/compare 실패의 후속 단계 차단, 정체 불명 exporter 미삭제, fake 비밀 stdout 미노출과 Python 3.9 구문 파싱/현 interpreter compile을 확인했다. 직전 QA의 fake /proc 신호 guard 시험은 초기 SHA에서만 수행했다. 고유 임시 자료 삭제; 실제 M4·SSH·Docker·네트워크·실데이터·최종 전환·사용자 sudo bootstrap은 실행하지 않았다. 운영 동작이나 전체 데이터 보존을 보증하는 검증은 아니다.

## Qdrant 최종 전환 실행 중 (메인 세션)

- [2026-11-18 06:21][codex] C수정본SHA b8674197eecae83e437539350d10995bc1743bc7929a13c8acb9a558ed664cd9의Reviewer정적/Tester격리QA PASS 뒤M4에0600으로준비했다. 06:18:22~24 --preflight 실제PASS(read-only/service_changes=false):13collections/source7597files/1659396671logicalbytes. 이값은전체파일+디렉터리entries31215와구분한다.
- [2026-11-18 06:21][codex] 사용자기승인범위와사전중단고지뒤06:20:06 --execute를시작했다. 실제출력에서GUIdisable-only,원본restartNo,실제Qdrant child정상종료를확인했다. **현재KB는중단중이고C의원본coldcopy/final snapshot검증중이다.** 새sudo기동은아직하지않았다. 원형SOURCE/oldcontainer/VM은보존한다.
- [2026-11-18 06:21][codex] Reviewer가요청한공개직전Redis제한메타별도재조회는READY후사용자bootstrap명령을제시하기직전에메인이수행한다. 이는코드내3관측과구분되며늦은pipeline부재/두DB원자성/사용자입력시점원자성을보장한다고주장하지않는다.

## QA 기록 — Qdrant C 수정 조건 격리 재검증

- [2026-11-18 06:30][tester/codex] C 도구 SHA `0240608260f7b83a9d2e0c6f4ff38864a9c94f95c26c0d155c0553e81a87c0e9` 변경 조건 사전 격리 QA **PASS**(Reviewer 별도). Python 3.9 구문 파싱·현재 Python compile, root plist SHA `9f98175d35f94510d205e00c4977b148143df91b2165c2c976dc191320c86310` 유지와 production `f80c84a10cfdcc1479c26ceb74615fbe58de64c27077a6d416c09765c3fa2ef0`/verify `00e730f4590adba0861f6a555746948b82cecb94a3f62c8aa48bdbd027a5e244`가 각 expected hash 검증에 전달되는지 mock 확인했다. 실제 preflight 로직은 GUI override 부재·false·enabled만 통과, true·disabled·중복·파싱 불가는 거부했고 mocked 검사 중 서비스 변경은 없었다. YAML 실파일 해시·내용과 restore, FD 적용 및 운영 동작은 이 역할이 확인하지 않았으며 이전 전체 구조 QA는 별도 SHA로 기록돼 있다. M4/SSH/Docker/네트워크/실데이터 미접근.

## C 초기 복원 실패·원본 복구·수정본 재전환 (메인 세션)

- [2026-11-18 06:36][codex] 첫C는06:20원본정상종료/7597파일1659396671logicalbytes복사검증·finalsnapshot1663627264bytes(SHA176f8273afada6aba441eea7a8d26b2f4d71fd6e36717927ff78b7569e782bdc)까지완료했다. native는운영용configured tmp/config.json unpack오류/exit101로실패,새production포트는공개되지않았다. selfnative/exporter정리를확인하고원본정상exit0/noOOM을근거로06:24:42원restartunless-stopped복구/oldstart/GUIenable을실행해06:24:44deep3true·13collections로복구했다. KB중단약4분40초. original자료·최종snapshot보존.
- [2026-11-18 06:36][codex] 앞실복원A설정에없던공용temp_path를prod/finalverify에추가한차이를놓쳤다. v1.12.4src/snapshots.rs는configured temp_dir를outerfull/innercollection공통추출디렉터리로사용함을확인하고,해당줄만제거해기본분리경로와맞췄다. 새prodSHAf80c84a10cfdcc1479c26ceb74615fbe58de64c27077a6d416c09765c3fa2ef0/finalverifySHA00e730f4590adba0861f6a555746948b82cecb94a3f62c8aa48bdbd027a5e244;rootplist9f변경없음. 이전config·failedCwork·partialDATA/tmp는삭제없이보호폴더로보존이동했다.
- [2026-11-18 06:36][codex] 원본서비스유지상태에서같은1.66GB최종snapshot/실제수정finalverify로06:32:12~54 native-only실복원재시험PASS:13collections14109points/green/exit0/production未공개. 테스트DATA도보호이동해새DATA경로부재확인. 실제서비스는그동안새쓰기를받았을수있으므로이snapshot은재C의공개용으로승격하지않는다.
- [2026-11-18 06:36][codex] C수정본SHA0240608260f7b83a9d2e0c6f4ff38864a9c94f95c26c0d155c0553e81a87c0e9는새configSHA두개+GUINone/False허용조건만변경했고Reviewer정적/Tester관련격리PASS.06:34:41~43실제readonlypreflightPASS:13collections7592files1659109368bytes. 사전고지후06:35:08재C --execute시작,원본중단/새snapshot/최종데이터검증진행중. sudo기동은아직없다.

## Qdrant 최종 데이터 검증 완료·기동 대기 (메인 세션)

- [2026-11-18 06:39][codex] 재C(06:35:08~06:37:25) exit0/READY. 새finalsnapshot1663626240bytes/SHA06e69e0074e07fc2056aeefdfc62f625fe52a9c6854b15db1812984aab2ac295. 13collections14109points의전체ID/vector/payload논리digest/schema/count/aliases·1e-5검색동등PASS,자기native/exporter/client정상종료·자기container정리. 원형SOURCE의identity/hash사후재확인PASS. Colima정지/옛GUIbootout·disabledplist보호보존·6333/4/16333/4/53해제확인. 원본container는정지/restartNo,원policyunless-stopped는receipt보존. 기존VM/data삭제없음.
- [2026-11-18 06:39][codex] 사용자기동명령제시직전06:39:01 EVAL_RO model/dim을frozen baseline과별도대조해13개동일. root9f/두수정config SHA/빈포트/새systemjob부재확인. productionDATAowner501·dir0700으로보호했다. 아직productionStarted=false,현재KB중지·사용자직접sudo bootstrap대기다. 늦은pipeline부재나입력시점원자성은보장하지않는다.
- [2026-11-18 06:39][codex] 실제운영공개시각은미정이므로14일보존시작/최소종료시각은사용자기동후수정한다. 삭제는기간후에도별도승인. root/publication/final QA/authrestart는아직완료아님. 앱버전/계정/SSH/pf/OpenClaw수정·gitpush없음.

## QA 기록 — Qdrant 실제 전환 후

- [2026-11-18 06:44][tester/codex] Qdrant 전환 뒤 독립 읽기 전용 QA **PASS**(06:44:06~15 KST, 기존 home_ubuntu 경유 M4 SSH). `system/com.miraclepenguin.qdrant` running PID91936, UID501·PPID1·06:40:46 시작·runs1/never exited. 6333/6334 모두 127.0.0.1이며 같은 PID 하나, HTTP version 1.12.4/commit `5b578c4f34188f0474f901e49d4726213596433d`. 조회 시 13개 collection 모두 green·exact count 합계 14,109, `/health/deep` HTTP200 ollama/redis/qdrant 모두 true. key·payload/vector·모델 호출은 확인하지 않았다.
- [2026-11-18 06:44][tester/codex] root plist 일반 파일 root:wheel 0644 SHA `9f98175d35f94510d205e00c4977b148143df91b2165c2c976dc191320c86310`·UserName brownjeon·native 실행 파일/production config 인자·soft/hard nofile65536을 직접 확인. 옛 GUI job 미등록·override disabled·원 agent 부재, 보호 보존 agent UID501/0600 SHA `a1589dcef34b4b50ade4fa81dfa03bbd19f90817d89d9f74656c3686d68093d8`. Homebrew PATH를 명시한 Colima status는 not running, old VM 및 data 디렉터리는 존재했다. private 전환 receipt에는 원 container full ID `63d56c63618880bcb2847931ce43aa69e8380d59ddd891fdea1880d9b43fc4c7`, 원 restart unless-stopped와 retired no가 기록돼 있으나, VM 정지 상태라 Docker 직접 재조회는 하지 않았다. receipt의 `production_started=false`는 기동 전 작성된 과거 상태로서 현재 job 관측과 구분한다. 사용자키 인증·실제 KB 검색은 메인 별도 실측이며 tester 실측이 아니다. sudo·서비스 변경·VM 기동은 하지 않았고 무GUI 재부팅·장기 운용과 삭제 가능 여부는 검증하지 않았다.

## Qdrant 운영 공개 확인·재부팅 준비 (메인 세션)

- [2026-11-18 06:53][codex] 사용자bootstrap 뒤06:41:39 system/com.miraclepenguin.qdrant running PID91936/UID501/PPID1·06:40:46시작·runs1/neverExited·loopback6333/4동일PID·1.12.4를확인했다. 13collections14109points/green·deep3true·무키401/기존StockInvest키200·실제KB검색200/hits3/cachedfalse/score필드PASS. 키/컬렉션명/검색본문/벡터출력없음. 상세는 docs/verification/task-010/qdrant-production-20261118.md.
- [2026-11-18 06:53][codex] publication-retention-receipt.json(0600)을새로기록해공개전ready와구분했다. 실제시작06:40:46/확인앵커06:43:44.719536기준으로oldVM/container/data최소보존은2026-12-02 06:43:44.719536KST까지,이후에도삭제별도승인. 원본container는정지/restartNo,VM정지/GUI비활성화이며직접재조회용VM재기동은하지않았다.
- [2026-11-18 06:53][codex] native백업스크립트SHAf60d...일치·14일초과native파일없음확인후06:43:44~51수동실행exit0/ok13 fail0 purged0,13snapshot1663616512bytes·로그0600. 자동cron/agent등록은여전히0,추가등록없음.
- [2026-11-18 06:53][codex] FileVaultOn/supportsauthrestart=true·현재consolebrownjeon·bootOct19를확인했다. AI/TTScron은유지,실제TTS기준시험health/detail200 statusOK/warmedUp/device=mps/authConfigured=true,voices3·합성200/정상WAV44100Hz/mono36864frames. 내부인증값은메모리에서만사용/출력없음. 사용자sudo authrestart와무GUI기능/Metal재시험은아직미실행.
- [2026-11-18 06:53][codex] /Library/LaunchDaemons의4개파일에서새3개는UserNamebrownjeon/rootplist0644기준PASS. 기존node_exporter는UserName없음(root),/usr/local/bin/node_exporter가UID501/0755라기준FAIL. 상위/usr/local/bin은root:wheel0755/추가ACL없음,실행파일regular SHA6fb6678b0ab1cc726b0ca7b9e9b68c696b1e21cfd0969ec84a5c161aa196c47a. 파일소유권만root:wheel로정정(서비스재시작없음)할지현상유지후속이슈로남길지사용자에게질문했고아직변경하지않았다.

- [2026-11-18 06:55][codex] 운영문서의native경로/수동13개백업과자동0구분/원본보존/공개후쓰기복구한계/무GUI미실행을Leader가정정했고Reviewer정적PASS. 검토자는지정섹션검색중README관련언급일부와compose서비스정의일부도열람했다고보고했으며범위밖수정·외부검토전송은없었다. task범위diff --check PASS,저장소전체검사의기존.claude/settings.json·.codex/hooks.json공백오류는타변경으로분리/수정없음. docs/verification/task-010/headless-reboot-20261118.md에사용자직접authrestart와후속실측안을준비했다. 현재무GUI시험과node_exporter결정은미완료.

- [2026-11-18 06:59][codex] 사용자node_exporter소유권정정승인수신. 대상은regular /usr/local/bin/node_exporter 단일파일이며root보호상위경로/원SHA/0755를이미확인했다. 사용자직접 `/usr/bin/sudo /usr/sbin/chown root:wheel /usr/local/bin/node_exporter`와stat확인후기승인authrestart명령을안내한다. 정상서비스재시작없음,파일내용/SHA불변기대. 아직실제소유권변경·재부팅완료로처리하지않는다.

## QA 기록 — authrestart 후 독립 읽기 전용 검증

- [2026-11-18 07:04][tester/codex] 사용자 직접 authrestart 이후 **관측 시점 무GUI 서비스 상태 QA PASS**. 기존 home_ubuntu→M4 SSH(양쪽 BatchMode·StrictHostKeyChecking=yes)로 07:04:03~16 KST 직접 확인. boot 07:02:11, 관측 시 `/dev/console` UID/GID 0, `gui/501` 도메인 조회 rc125/부재, `who`의 console 세션 0개였다. 새 system Ollama/Redis/Qdrant는 각각 PID305/304/303·UID501·PPID1·시작 07:02:18·runs1·never exited/running. 관측 이전의 전체 시간 동안 GUI 로그인이 없었다는 사실은 이 확인만으로 소급 증명하지 않는다.
- [2026-11-18 07:04][tester/codex] Ollama :11434 단일 PID305 wildcard LAN·loopback version 0.40.6, Redis :6379 PID304 loopback IPv4/IPv6 PONG·version 8.6.2, Qdrant :6333/:6334 PID303 loopback·version 1.12.4/commit `5b578c4f34188f0474f901e49d4726213596433d`·13개 모두 green·exact point 합 14,109, `/health/deep` HTTP200 ollama/redis/qdrant 모두 true. 새 3개 plist는 root:wheel 0644, UserName brownjeon이었다. 기존 node-exporter system PID306 UID0/PPID1 running/runs1, 9100 metrics HTTP200/build info 존재, plist root:wheel0644·UserName 없음·실행파일 `/usr/local/bin/node_exporter` root:wheel0755 SHA `6fb6678b0ab1cc726b0ca7b9e9b68c696b1e21cfd0969ec84a5c161aa196c47a` 일치.
- [2026-11-18 07:04][tester/codex] Colima/limactl/docker/dockerd/containerd 해당 이름 프로세스 관측 0개이며 기존 VM 및 qdrant_storage 디렉터리는 존재. 이전 GUI job 세 개와 override는 gui/501 도메인 자체가 없어 조회 rc125였으므로 이 시점에 별도 disabled 값을 확인했다고 기록하지 않는다. 실제 키 인증·임베딩·생성·검색·TTS/Metal은 이 역할 미실행, 메인 별도 실측만 해당한다. sudo·서비스 변경·VM 기동은 하지 않았고 장기 유지·소급 로그인 이력은 검증하지 않았다.

## Reviewer 기록 — 무GUI 재부팅 결과 문서

- [07:07] Codex: headless-reboot-20261118.md 정적 검토 PASS. 관측 시간·과거 준비 기록·실제 기능과 독립 QA의 범위·미검증 한계를 확인. 실제 SSH·재부팅·기능 시험은 수행하지 않음.

## 무GUI 재부팅 완료 (메인 세션)

- [2026-11-18 07:08][codex] 사용자출력으로node_exporter chown/stat root:wheel755와authrestart/ShutdownNOW를수신했다. 기존Ubuntu경유SSH첫복귀07:03:04,boot07:02:11·consoleUID0/gui501없음·who console0을관측했다. 새3job은07:02:18부터ollama305/redis304/qdrant303·UID501/PPID1/runs1/neverExit. API409/TTS445도기존cron으로복귀. 첫관측전전체로그인이력을소급증명하지않는다.
- [2026-11-18 07:08][codex] 07:04:36기능receipt:무키401/기존StockInvest키200,KB실검색200/hits3/cachedfalse·임베딩200/dim1024/cachedfalse·생성200/response_chars2,두모델size_vram양수·boot이후Metal/33layersGPU로그확인. TTS내부인증health200/deviceMPS·실합성200/정상WAV77868bytes/44100Hz/mono38912frames. 종료deep3true/consoleUID0,07:05:58재조회consoleUID0·AI/TTSwatchdog각1·backupcron0. secret/검색본문/벡터/음성출력없음.
- [2026-11-18 07:08][codex] node_exporter systemroot/PID306·metrics200·실행파일rootwheel755/기존SHA동일을메인/독립Tester가확인해관측4개LaunchDaemon권한기준PASS. 옛VM/data존재·Colima/limactl/docker0·GUI도메인없음과옛파일부재를확인했다. 새GUIoverride가disabled임을이번재조회에서증명했다고는쓰지않는다.
- [2026-11-18 07:08][codex] Tester07:04독립readonlyQA PASS와Reviewer무GUI결과문서정적PASS를각자의기록으로받았다. 운영문서는Leader가최신관측범위에맞췄다. 실제근거/한계는 docs/verification/task-010/headless-reboot-20261118.md. 사용자승인범위모두완료해statusdone/대기없음으로정리한다. 앱버전변경/계정변경/SSH/pf/키서버/OpenClaw변경·gitcommit/push없음.

## 최종 요약 (사용자용 — Leader)

### [task-010] 화면 로그인 없이 M4 AI 서비스를 복구하도록 이전

- **상태**: ✅ 완료 — 사용자 승인 범위의 이전·계획 재부팅 1회·실제 기능 확인 완료.
- **무엇이 바뀌었나**: 중복 Ollama를 단일 서버로 정리하고 Ollama·Redis·Qdrant를 brownjeon 시스템 LaunchDaemon으로 운영한다. Qdrant는Colima밖동일버전native로이전했다. brownjeon관리자/기존키/모델/LAN접근유지,OpenClaw는이전제외·삭제없음.
- **배포**: ✅ M4 인프라 직접 운영 반영 — 사용자직접sudo설치/기동·소유권정정·2026-11-18 07:02:11 authrestart부팅후검증PASS. 앱소스/버전은변경하지않았고gitcommit/push·webhook배포없음. 같은 반영에 함께 실린 다른 작업: 없음.
- **AI 가 검증한 것**: GUI없는관측구간의3개daemon·단일리스너·deep,기존키401/200,KB실검색,임베딩/생성·OllamaMetal,TTS실음성/MPS,node_exporter권한/SHA/metrics,13컬렉션14109포인트·논리데이터대조·수동백업13개. 독립운영QA와문서정적검토PASS. 검증 못 한 것: 최초관측전전체로그인부재·장기운용·정전/비계획부팅의FileVault해제.
- **👉 사용자가 확인할 것**: 없음.
- **👉 사용자가 결정할 것**: 없음.
- **남은 일**: 이번 승인 범위 없음.
- **이슈·위험**: 자동Qdrant백업cron은미등록(수동백업검증만완료). 원본VM/container/data는최소2026-12-02 06:43:44KST까지보존하고이후에도삭제별도승인. 공개후새쓰기를버리는옛원본단순복귀금지. 정전등비계획부팅은FileVault직접해제필요. 소스/문서는미커밋·미push상태이며다른기존수정은보존했다.

## 후속 공개 범위 — 2026-11-18 08:06 KST

- 사용자가 task-010~012 변경만 commit/push하도록 명시했다. 원격 main 기준 `ddeb9427`의 별도 관리 worktree에서 관련37개 파일을 선별한다. 기존 로컬 미푸시 `fe35c4b`(ISS-0002)와 별도 정책·역할·훅 변경은 포함하지 않는다.
- 공용 CLAUDE.md는 인프라 표3행만 선택한다. 새 AGENTS.md는 기존 별도 정책 본문과 섞인 미추적 파일이어서 공개 대상에서 제외하고 동일 인프라 정정은 CLAUDE.md에 포함한다. 원본 작업 트리와 index는 보존한다.
- 위 최종 요약의 미커밋·미push는 기능 검증 종료 당시 이력이다. 이번 공개는 사용자 승인 범위에서 QA 후 수행하며, 실제 원격 SHA·webhook·운영 기능 결과는 M4 private `/Users/brownjeon/services/home-m4-api/publication-task-010-012-20261118.json` 영수증에 별도로 남긴다.
- 애플리케이션 코드·의존성·표시 버전은 기존 릴리스 그대로다. push의 자동배포로 API가 재기동될 수 있으며 실패 시 기존 배포 스크립트의 자동 롤백 경로를 따른다. 수동 재기동·sudo·기존 VM/data 정리는 수행하지 않는다.
