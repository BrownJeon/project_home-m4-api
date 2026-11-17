# task-010 — Ollama 중복 정체 확인 (읽기 전용)

- 관찰일: 2026-11-17, 21:18 KST 이후.
- 실행 도구: Codex 메인 세션. 기존 `home_ubuntu` SSH 접속과 Ubuntu의 기존 M4 SSH 인증을 사용했다. 이 Mac에서 M4 직접 접속은 인증 거절이었다.
- 범위: 인계서 5절 1단계. 서비스 중지·시작, 설치·업데이트, 설정·권한 변경, sudo, 모델 로드·생성·임베딩, 재부팅은 수행하지 않았다.
- 원문: [인계서](../../../../TheSecondBrain/docs/phase0/handoff-m4-service-migration.md). TheSecondBrain 파일은 변경하지 않았다.

## 직접 관찰한 사실

| 항목 | 앱 서버 | 터미널 서버 |
|---|---|---|
| PID | 3735 | 7431 |
| 명령 | `/Applications/Ollama.app/Contents/Resources/ollama serve` | `ollama serve` |
| 실제 실행 파일 (`lsof -d txt`) | `/Applications/Ollama.app/Contents/Resources/ollama` | 같은 앱 내장 파일 |
| PPID / TTY | `1` / `??` | `4128` / `ttys001` |
| 부모 계보 | launchd | `-zsh 4128 → login 4127 → Terminal 1264 → launchd 1` |
| 시작 시각 | 2026-10-19 17:39:05 | 2026-10-19 17:55:04 |
| 리슨 (`lsof -iTCP:11434`) | IPv6 `*:11434` | IPv4 `127.0.0.1:11434` |

- 두 프로세스 모두 `brownjeon`(uid 501) 계정이다. 터미널에서 실행한 별도 `serve`와 앱 경로의 서버이며, 모델 runner 두 개를 잘못 센 경우가 아니다.
- `/usr/local/bin/ollama`는 앱 내장 실행 파일을 가리키는 심볼릭 링크다. `/opt/homebrew/bin/ollama`, `/opt/homebrew/opt/ollama/bin/ollama`, `/opt/homebrew/Cellar/ollama`의 설치는 관찰되지 않았다.
- 앱 `Info.plist`의 `CFBundleShortVersionString`과 `CFBundleVersion`은 모두 `0.40.6`이다.
- M4에서 `127.0.0.1`, `localhost`, `[::1]`, `192.168.219.100`의 `/api/version`은 모두 HTTP 200, `0.40.6`이었다. 주소별 `/api/ps`는 모두 `models: []`였다. 현재 관찰로 모델이 두 서버에 이중 상주한다고 단정할 수 없다.
- M4의 Python PID 34741에서 `127.0.0.1:11434`로 연결된 ESTABLISHED 소켓의 서버는 PID 7431이었다. Python의 cwd는 `/Users/brownjeon/home-m4-api-run`이다.
- PID 34741은 `*:8000`의 리스너이기도 했다. `/health`는 HTTP 200 `status: ok`, `/health/deep`는 HTTP 200으로 `ollama`, `redis`, `qdrant` 모두 `true`였다. 이는 단계 1의 상태 조회이며 기능·재부팅 검증은 아니다.
- 운영 `.env`는 `/Users/brownjeon/services/home-m4-api/.env`를 가리킨다. 필요한 endpoint 키만 골라 출력해 `OLLAMA_BASE=http://127.0.0.1:11434`를 확인했다. 다른 키·토큰·인증 값은 출력하거나 문서에 저장하지 않았다. 실행 시점의 연결 관찰과 설정 파일 사실을 구분한다.
- `launchctl getenv`에서 `OLLAMA_HOST`, `OLLAMA_MODELS`, `OLLAMA_KEEP_ALIVE`, `OLLAMA_MAX_LOADED_MODELS`의 값은 비어 있었다. 이것만으로 실행 중인 각 프로세스의 전체 환경을 확정하지 않는다.
- 이후 프로세스 환경에서 허용한 키만 추출했다. PID 3735는 `HOME=/Users/brownjeon`, `OLLAMA_HOST=0.0.0.0`, `OLLAMA_MODELS=/Users/brownjeon/.ollama/models`, `OLLAMA_CONTEXT_LENGTH=16384`였다. PID 7431에는 같은 `HOME`이 있었으며 조회 allowlist의 다른 Ollama 키는 관찰되지 않았다. 다른 환경 값은 출력·저장하지 않았다. 단일 서버 설정안을 만들 때 현재 API가 사용하는 PID 7431의 기본 환경과 앱 서버의 context 설정 차이를 명시한다.
- `launchctl print gui/501/com.ollama.ollama`는 `path=(submitted by smd.345)`, `type=Submitted`, `state=not running`이었고, `print-disabled gui/501`에서 해당 항목은 enabled였다. 이름에 ollama가 든 사용자 LaunchAgent plist는 발견되지 않았다. 기존 로그인 항목을 일반 plist 파일 이동만으로 비활성화할 수 있다고 가정하지 않는다.
- brownjeon은 `admin` 그룹에 속했고, `/dev/console`의 사용자는 brownjeon이었다. sudo 실행 가능 여부를 시험하지 않았다.
- 21:22:43, 21:22:53, 21:23:03 KST 세 번의 소켓 관찰에서는 API PID 34741 → 터미널 서버 PID 7431의 loopback 연결만 관찰했다. Ubuntu의 `ss` 조회 시점에도 원격 `11434` 연결이 없었다. 짧은 관찰 구간의 결과이며 간헐적 LAN 호출이 없다는 뜻은 아니다.

## 판단과 한계

- 중복 서버는 확인했다. 기존 API의 loopback 연결을 유지하려면 이전 시 `127.0.0.1:11434`를 새 단일 서버가 받아야 한다.
- 앱 내장 파일과 Homebrew 파일 중 무엇을 남길지는 현재 설치된 서로 다른 버전 두 개 중 고르는 상황이 아니다. Homebrew 선택은 신규 설치·버전 변경 여부를 함께 검토해야 한다.
- LAN 주소에서 Ollama가 응답하는 것은 확인했지만, 짧은 소켓 관찰과 소스 검색만으로 간헐적·외부 장비의 직접 호출이 없다고 증명할 수 없다. `OLLAMA_HOST` 축소는 별도 사용자 결정이다.
- 무GUI LaunchDaemon에서의 Metal 가속·모델 기능과 재부팅 복구는 아직 시험하지 않았다. GET 상태 조회를 생성·임베딩 기능 검사로 표시하지 않는다.

## 선택 근거로 확인한 공식 자료 (설치·실행 없음)

- [Ollama macOS 문서](https://docs.ollama.com/macos): 앱 내장 CLI와 `/usr/local/bin` 링크 구조를 설명한다.
- [Homebrew Ollama formula](https://formulae.brew.sh/formula/ollama): 별도 formula가 존재하며 조회 시 stable은 `0.40.16`이었다. 이번 장비에서 설치한 값이 아니다.
- [Qdrant v1.12.4 공식 릴리스 자산](https://github.com/qdrant/qdrant/releases/expanded_assets/v1.12.4): `qdrant-aarch64-apple-darwin.tar.gz`가 존재한다. 네이티브 방식의 후보 확인이며 바이너리 다운로드·설치·스냅샷 복원은 수행하지 않았다.

## 다음 변경 전 사용자 결정

1. Ollama 앱 내장 0.40.6 유지 또는 Homebrew 신규 설치.
2. Ollama LAN 접속 유지 또는 loopback 제한.
3. Qdrant Q2 네이티브 또는 Q1 colima 데몬화, 기존 VM·데이터 보존기간.
4. 서비스별 전환 시간대와 허용 중단.
5. P0-5 단계 3(관리자 권한 회수) 전후의 실행 순서.

결정 후 해당 서비스의 정확한 명령·영향·되돌림을 먼저 제시한다. 운영 변경은 별도 승인 후, sudo는 사용자가 직접 입력한다.

## 이후 받은 사용자 결정

사용자 응답은 위 관찰 이후에 받았으며 앞선 `admin` 그룹 관찰로 사용자 결정을 덮어쓰지 않는다.

- P0-5 단계 3의 권한 회수 완료. 이후 sudo는 `m4admin` 사용.
- 읽기 전용 결과와 구체적인 변경 명령을 확인한 뒤 지금 진행.
- Ollama는 기존 앱 내장 `0.40.6` 유지.
- Qdrant는 Q2 네이티브 이전. 기존 VM·데이터는 14일 이상 보존하고 삭제는 별도 승인.
- 이후 사용자 응답으로 **이번에는 Ollama LAN 접근 유지**가 확정됐다. `0.0.0.0:11434`로 설정안을 준비하며 운영 적용은 미실행이다.

### 계정 응답과 이후 실측의 차이

사용자가 권한 회수 완료 및 `m4admin` 사용이라고 응답한 뒤에도 기존 SSH 경로에서 `id -Gn brownjeon`은 admin을 포함했고, `dseditgroup -o checkmember -m brownjeon admin`은 `yes`였다. `id -u m4admin`은 `no such user`, hostname은 `m4-api-server`였다. 이 Mac에서 `m4admin@192.168.219.100`의 비대화식 SSH 인증도 거절됐다. **접속 대상·동시 작업 여부 등 원인은 미확인**이다.

이 차이를 사용자에게 고지하고 사실관계를 질문했다. 계정 생성·권한 회수·sshd·SSH 키 변경은 이 task에서 수행하지 않는다. `m4admin` 선택을 brownjeon sudo 허용으로 임의 대체하지 않는다.

### 이후 사용자 정정 (2026-11-17 21:57 KST)

사용자가 관리자 분리를 취소하고 `brownjeon`에서 모두 진행하며 관리자 권한을 유지/재부여하도록 명시했다. 이 지시는 앞선 m4admin 선택을 대체한다. 새로운 SSH 조회에서 `brownjeon`은 이미 admin 멤버(`dseditgroup` yes)였으므로 권한 재부여 명령은 실행하지 않았다. sudo 담당은 brownjeon이며 사용자 직접 입력 원칙은 유지한다. 이 결정으로 TheSecondBrain의 계정 분리 설계와 차이가 생겼음을 사용자에게 고지했으며 해당 프로젝트 문서는 수정하지 않았다.

## 이후 실행 준비 중 읽기 전용 재확인

- 21:58:56 KST 모델·로그 폴더는 로컬 실제 디렉터리(brownjeon:staff 0755), 앱 바이너리는 brownjeon:admin 0755 실제 파일이며 새 system plist는 없었다. 두 리스너와 0.40.6·빈 모델 목록이 유지됐다.
- 22:04:17 KST M2와 Ubuntu에서 각각 M4 LAN의 `/api/version`을 직접 GET해 모두 0.40.6과 정상 종료를 확인했다. 이는 M4 자신의 LAN 주소로 보내는 조회와 구분한 외부 장비 기준이다.
- 22:07 KST 앱 bundle `CFBundleShortVersionString`은 0.40.6, CLI `--version` 참고 출력도 0.40.6이었다. 디스크 bundle·CLI 참고 출력과 기존 서버의 API 버전을 구분한다.
- 22:16:38 KST 새 SSH에서 brownjeon admin 멤버십 yes, API `/health/deep` ollama·redis·qdrant 모두 true였다. 관리자 권한 변경·sudo·서비스 전환은 수행하지 않았다.

## 클라이언트 조사 요약 (Developer, 21:27 KST)

- StockInvest, TheCareerMng, VoiceVault, bjj-trainning, TheMeal, TheKaiwa의 확인한 로컬 endpoint 설정은 gateway `192.168.219.100:8000`이었다.
- TradingInvest에는 gateway 주소의 포트를 `11434`로 바꿔 `/api/ps`를 직접 호출하는 진단 코드가 있었다. 이 프로젝트는 비활성이며, 현재 호출·DB override·배포본 일치는 미확인이다. 재기동이나 기능 회복을 새 목표로 삼지 않는다.
- StockInvest에서 같은 직접 VRAM probe는 발견되지 않았다. 그 밖의 지정 프로젝트도 동적 주소·DB·실제 운영 환경을 포함한 모든 직접 소비자의 부재를 증명한 것은 아니다.
- 상세 경로·검색 한계는 [task 이력서](../../../agent-vault/10-Flow/tasks/task-010-m4-service-launchdaemon-migration.md)의 Developer 기록에 있다.
