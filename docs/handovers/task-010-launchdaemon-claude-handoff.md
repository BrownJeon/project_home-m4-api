# task-010 — M4 서비스 이전 실행 인계

현재 상태: **사용자의 최신 'Claude 인계 없이 Codex 직접 작업' 지시로 이 인계 계획은 철회됐다. 이 파일은 과거 인계 준비 기록으로 보존하며 실행 지시 정본으로 사용하지 않는다.** 현재 지시·담당·진행은 [task-010](../../agent-vault/10-Flow/tasks/task-010-m4-service-launchdaemon-migration.md)의 exec-007 이후를 따른다. 아래 본문은 당시 준비 상태다.

현재 Ollama 전환안은 내부 독립 **설계 문서 검토 PASS**와 최소 보완분 재확인을 받았다. 이는 운영 적용·기능 시험·Metal·무GUI 재부팅·최종 QA·Claude 외부 검토의 통과를 뜻하지 않는다. 22:16:38 KST 새 SSH에서도 brownjeon admin 멤버십 yes, `/health/deep` 세 항목 true를 확인했다. 인수·실행 시점의 상태를 다시 읽어 대조한다.

## 목표와 현재 담당

- 목표: Ollama 중복 정리 → Ollama·Redis·OpenClaw·Qdrant의 로그인 없는 서비스 기동 → 무GUI 재부팅 확인.
- 현재 정본: [task-010](../../agent-vault/10-Flow/tasks/task-010-m4-service-launchdaemon-migration.md).
- 현재 담당은 `codex / codex_scoped`다. 이 파일의 존재만으로 담당을 바꾸지 않는다. Claude가 실제 인수하면 task의 `origin_tool: codex`를 보존하고 `current_tool: claude`, `current_procedure: claude_standard`, 실제 인수 범위와 이력을 기록한다.
- 사용자 원문: “인수인계서를 읽고 M4 서비스 LaunchDaemon 이전 작업을 진행해줘. 먼저 5절 1단계(Ollama 중복 정체 확인, 읽기 전용)부터 하고, 7절의 결정이 필요한 것은 나에게 물어봐. 운영 장비 변경은 사전 고지 후 진행하고 sudo는 내가 직접 입력할게.”

## 확정된 사용자 선택

| 항목 | 선택 |
|---|---|
| Ollama 실행 파일 | 기존 앱 내장 `0.40.6` 유지. Homebrew 신규 설치·버전 변경 없음 |
| Ollama 접속 | 이번에는 LAN 접근 유지 |
| Qdrant | Q2 네이티브 `v1.12.4`. 기존 VM·컨테이너·데이터는 14일 이상 보존, 삭제는 별도 사용자 승인 |
| 작업 시간 | 읽기 전용 결과와 구체 변경 명령을 확인한 뒤 지금 진행. 서비스별 수 초~수 분 중단 가능성을 고지한 응답 |
| 관리자 계정 | **관리자 분리 취소. brownjeon에서 모두 진행하고 brownjeon을 관리자 계정으로 유지**. 앞선 m4admin 선택을 최신 사용자 지시가 대체 |
| sudo | 사용자가 직접 입력. 비밀번호를 AI·채팅·파일에 받거나 기록하지 않음 |

2026-11-17 21:56 KST 새 SSH 조회에서 `brownjeon`은 이미 admin 멤버였다(`dseditgroup` yes). 따라서 관리자 권한 재부여·계정 생성·권한 제거 명령은 실행하지 않았다. 이 선택은 관리 계정 분리에 관한 것이며, 다른 프로젝트 소관의 키 서버 전용 실행 계정·설치물·정책 변경까지 뜻하지 않는다.

## 읽기 전용 조사 결과

- 접속: 이 Mac에서 M4 직접 BatchMode SSH 인증은 거절됐고, 기존 `home_ubuntu`에서 기존 인증으로 M4에 SSH할 수 있었다. 인증·키·sshd를 바꾸지 않았다. 사용자 sudo는 brownjeon의 사용자 직접 터미널 세션에서 한다.
- 호스트: `m4-api-server`, `192.168.219.100`, macOS 26.3 arm64.
- Ollama 앱 서버 PID 3735: 앱 내장 바이너리의 `serve`, PPID 1, IPv6 `*:11434`.
- Ollama 수동 서버 PID 7431: 같은 앱 내장 바이너리의 `serve`, 부모는 Terminal의 zsh, IPv4 `127.0.0.1:11434`.
- `/usr/local/bin/ollama`도 앱 내장 바이너리의 symlink다. Homebrew Ollama는 지정 표준 경로에서 관찰되지 않았다.
- 운영 API PID 34741은 `*:8000`을 리슨하며 PID 7431에 연결했다. 운영 endpoint는 `OLLAMA_BASE=http://127.0.0.1:11434`였다.
- 조회 시 양쪽 Ollama 버전은 0.40.6, `/api/ps`는 빈 모델 목록이었다. API `/health/deep`는 Ollama·Redis·Qdrant 모두 true였다. 생성·임베딩·Metal·재부팅 시험은 하지 않았다.
- 앱 서버만 `OLLAMA_CONTEXT_LENGTH=16384`가 있었다. 현재 API가 사용하는 수동 서버는 조회 allowlist에서 이 키가 없었다. 실행 파일 선택과 환경 선택을 혼동하지 않는다.
- 로그인 항목 `gui/501/com.ollama.ollama`는 smd가 제출한 enabled 작업으로 현재 not running이다. 이름에 ollama가 든 사용자 plist는 발견되지 않았다. 파일 이동을 가정하지 말고 실제 로그인 항목과 disabled 상태를 확인한다.
- 21:58:56 KST 재조회에서도 두 리스너·버전·빈 모델 목록이 유지됐다. 모델·로그 폴더는 로컬 실제 디렉터리였다. 대상 `com.miraclepenguin.ollama.plist`는 없었다.
- **위 PID는 기록용이다. 종료 시점에 반드시 다시 조회·정체 확인한다.**

상세: [단계 1 증거](../verification/task-010/step-1-ollama-20261117.md). 개인 프로젝트 소비 소스 조사는 task의 Developer 기록에 있다. TradingInvest의 직접 `/api/ps` 진단 후보는 비활성 프로젝트의 코드 관찰이며 현재 호출 여부는 미확인이다. 이 프로젝트를 기동하거나 기능 회복 대상으로 추가하지 않는다.

## 다음 실행 단위

1. [Ollama 단계 2 명령·되돌림안](../plans/task-010-ollama-launchdaemon.md)을 인수 시점에 검토하고 현재 상태와 대조한다. 이 문서는 검토안이며 아직 서버에 적용하지 않았다.
2. 사용자에게 **한 서비스의 대상·정확한 명령·예상 중단·되돌림**을 먼저 알리고 해당 전환을 승인받는다. 계정·LAN·실행 파일 선택을 다시 질문하지 않는다.
3. sudo 명령은 사용자가 brownjeon에서 직접 입력한다. AI가 sudo 비밀번호를 입력·수집하지 않는다.
4. 리스너·실행 사용자·버전·기능·Metal을 확인한 뒤 다음 서비스로 간다. 단순 health를 기능 검사로 표시하지 않는다.
5. Redis → OpenClaw → Qdrant는 각각 현재 설정을 필요한 범위로 읽고 새 전환안을 제시한다. Ollama 승인으로 나머지 구체 변경까지 승인됐다고 확대하지 않는다.
6. Qdrant는 공식 동일 버전 macOS arm64 배포 파일이 확인된 상태다. 다운로드·설치·스냅샷 생성/복원·포인트/검색 대조는 모두 아직 미실행이다. 기존 저장소를 새 인스턴스에 동시에 연결하지 않는다.
7. 최종 무GUI `authrestart` 시험은 서비스별 전환을 마친 뒤 별도 재부팅 고지·승인과 사용자 sudo로 한다. FileVault의 정전/비계획 재부팅 해제 한계는 남는다.

## 보존·권한·범위

- 기존 수정·미추적 파일이 많다. 현재 작업 변경과 구분하고 타인 변경을 되돌리지 않는다. 사용자 데이터·모델·API 키·기존 배포 경로를 보존한다.
- LaunchDaemon에는 `UserName=brownjeon`을 명시한다. 사용자 쓰기 가능한 실행 파일을 root로 실행하지 않는다. plist는 root:wheel 644, OpenClaw 토큰을 포함하면 600. 비밀 값은 출력·로그·커밋 금지.
- 이 저장소의 push는 공유 M4 운영 자동배포다. 이번 조사·계정 선택은 push 승인이 아니다. 관련 배포가 필요하면 `docs/deploy-order.md`를 먼저 읽고 별도 범위를 확정한다.
- TheSecondBrain 파일·키 서버 `/opt/sbkms*`·`_sbkms`·sshd·pf·8210/8211은 변경 범위 밖이다. 관리자 분리 취소 결정은 사용자에게 결과로 전달하고 TheSecondBrain 세션이 그쪽 기록을 갱신하도록 한다.
- 운영 적용 전에는 기존 Reviewer → Tester 순환과 필요한 외부 검토 조건을 실제로 이행한다. 내부 Codex 역할을 Claude 실행·외부 검토로 표시하지 않는다. 실패·생략·미검증은 분리해 기록한다.

## 아직 수행하지 않은 것

운영 계정/권한 변경, 서비스 종료·기동, daemon 설치·등록, 로그인 항목 변경, sudo, 다운로드/업데이트, Qdrant 스냅샷·복원, 모델 생성·임베딩·Metal 시험, 재부팅, commit/push/배포, Claude 실제 주 작업 인수 및 최종 완료 판정.
