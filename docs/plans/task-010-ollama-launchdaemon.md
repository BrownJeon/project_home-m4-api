> **최종 상태(2026-11-18 07:06 KST): 이전·무GUI 재부팅 검증 완료.** [실제 재부팅 결과](../verification/task-010/headless-reboot-20261118.md)를 따른다. 아래 준비·대기·미실행·이전 PID는 당시 이력이며 완료한 설치/전환 도구를 다시 실행하지 않는다.

# task-010 — Ollama 단일 LaunchDaemon 전환안

**Ollama 단일 LaunchDaemon 전환 완료(2026-11-18).** 사용자 직접 sudo bootstrap 뒤 Codex가 실제 system job을 검증하고 기존 CLI 서버를 SIGTERM으로 종료했다. 현재 서버는 PID28497, brownjeon(uid501), 앱 내장0.40.6이다. 모델·실행 파일은 기존 M4 경로를 유지했다. 자세한 증거는 [실제 전환·기능 확인](../verification/task-010/ollama-launchdaemon-20261118.md)을 따른다. 무GUI 재부팅은 전체 이전 뒤 별도 확인한다.
근거: [[task-010-m4-service-launchdaemon-migration]]와 [1단계 관찰](../verification/task-010/step-1-ollama-20261117.md). 메인의 21:58:56 KST 추가 관찰에서는 대상 plist가 없었고, 모델·로그 디렉터리는 로컬 실제 디렉터리 `brownjeon:staff 0755`, 앱 바이너리는 실제 파일 `brownjeon:admin 0755`였다. 메인은 22:04:17 KST에 M2와 Ubuntu 각각에서 LAN 직접 `/api/version` 조회로 `0.40.6`을 확인했다. 모두 전환 전 관찰이며 실행 직전에 다시 확인한다.

## 대상·영향·보존

- brownjeon의 기존 **앱 내장 Ollama 0.40.6**만 사용한다. 새 설치·업데이트·Homebrew·모델 변경을 하지 않는다.
- 현재 앱 서버와 터미널 서버 두 개를 멈추고 `com.miraclepenguin.ollama` 하나로 전환한다. 과거 PID `3735/7431`을 종료 명령에 사용하지 않는다.
- 새 서버는 현재 앱의 all-address 설정 `0.0.0.0`에 포트를 명시한 `0.0.0.0:11434`를 사용한다. 실제 IPv4/IPv6 소켓과 LAN·기존 API loopback 도달성은 전환 후 대조한다. lsof의 IPv4 TYPE 자체를 새 필수 조건으로 삼지 않는다.
- 공유 API의 LLM 기능과 직접 11434 소비자는 두 서버 중지부터 새 서버 확인까지 중단될 수 있다. 기존 연결은 끊긴다. 소요 시간은 실행 전 확정하며, 실패하면 아래 복구로 전환한다.
- 현재 API가 연결한 터미널 서버에는 관찰한 allowlist에서 `OLLAMA_CONTEXT_LENGTH`가 없었다. 앱 서버에만 `16384`가 있었다. 새 daemon과 기본 복구 서버에도 이 키를 강제 추가하지 않는다. 두 기존 서버 환경을 완전히 같았다고 간주하지 않는다.
- 모델 데이터 `/Users/brownjeon/.ollama/models`와 기존 로그 디렉터리 `/Users/brownjeon/.ollama/logs`를 사용한다. 데이터·모델·계정·다른 서비스·API 배포·cron/watchdog는 변경하지 않는다. brownjeon은 이미 admin이므로 계정 변경 명령이 없다.

## 1. 실행 직전 읽기 전용 확인

### 현재 상태와 폐기한 조정 방식

2026-11-18 00:12 KST 단일 서버 전환을 마쳤다. `system/com.miraclepenguin.ollama`가 실행 중이며 기존 GUI job은 disabled·미등록이다. 이후 검증에서 loopback/LAN 버전, gateway deep, 실제 임베딩·생성 및 Metal 동작을 확인했다.

**이전의 180초 `wait-for-ollama-port.sh`/Bash-c 연쇄와 `/tmp` arm operator는 사용을 종료했다. 다시 실행하지 않는다.** 실제 operator는 앱 서버만 종료한 뒤 체인 검사에서 중단됐고, 사용자의 단순 sudo bootstrap과 기존 CLI PID 직전 검증·TERM으로 마무리했다. 격리 QA PASS와 실환경 성공을 구분한다.

아래 일반 사전 확인과 §§2–5는 **전환 전 검토안·복구 참고 이력**이다. 설치 완료·job 등록 상태에서 처음부터 재실행할 지침이 아니다. 설치/기동을 중복 실행하거나 현재 서버를 과거 PID 목록으로 종료하지 않는다.

### 일반 사전 확인 명령

M4에서 brownjeon의 `/bin/bash` 세션으로 블록을 하나씩 검토·실행한다. 아래 `test`·배열·함수는 셸 문법이며, 외부 실행 파일과 sudo 뒤 실행 파일은 절대경로다. 자동 적용 프로그램이 아니다. `abort`는 해당 bash를 종료해 뒤 명령 실행을 막는다. 실패 후 다음 블록을 이어 붙이지 않으며, 운영 변경이 시작됐다면 독립된 5절 복구를 검토한다.

```bash
abort() { printf '%s\n' "$1" >&2; exit 1; }
set -o pipefail
test "$(/usr/bin/id -un)" = brownjeon && test "$(/usr/bin/id -u)" = 501 || abort '사용자 불일치'
/usr/sbin/dseditgroup -o checkmember -m brownjeon admin || abort 'admin 확인 실패'
/usr/bin/stat -f '%Su:%Sg %Lp %HT %N' /Library/LaunchDaemons /Applications/Ollama.app/Contents/Resources/ollama /Users/brownjeon/.ollama/models /Users/brownjeon/.ollama/logs || abort '경로 조회 실패'
test "$(/usr/bin/stat -f '%u:%g:%Lp' /Library/LaunchDaemons)" = 0:0:755 || abort 'LaunchDaemons 보호 확인 필요'
/bin/test ! -L /Library/LaunchDaemons || abort 'LaunchDaemons symlink'
/bin/test ! -L /Applications/Ollama.app/Contents/Resources/ollama || abort '바이너리 symlink'
/bin/test ! -L /Users/brownjeon/.ollama/models || abort '모델 경로 symlink'
/bin/test ! -L /Users/brownjeon/.ollama/logs || abort '로그 경로 symlink'
/bin/test ! -e /Library/LaunchDaemons/com.miraclepenguin.ollama.plist && /bin/test ! -L /Library/LaunchDaemons/com.miraclepenguin.ollama.plist || abort '대상 plist 이미 존재'
test "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' /Applications/Ollama.app/Contents/Info.plist)" = 0.40.6 || abort '선택한 앱 버전 불일치'
/Applications/Ollama.app/Contents/Resources/ollama --version || abort 'CLI 버전 참고 조회 실패'
# 미등록 print만 예상 실패로 인정한다. 다른 오류/문구는 보류한다.
absent_job() {
  local result
  if result=$(/bin/launchctl print "$1" 2>&1); then return 1; fi
  case "$result" in *"Could not find service \"$2\""*) return 0 ;; *) return 1 ;; esac
}
absent_job system/com.miraclepenguin.ollama com.miraclepenguin.ollama || abort '새 job 등록 또는 조회 오류'
disabled=$(/bin/launchctl print-disabled system) || abort 'system override 조회 실패'
case "$disabled" in *com.miraclepenguin.ollama*) abort '기존 system override 확인 필요' ;; esac
gui_info=$(/bin/launchctl print gui/501/com.ollama.ollama 2>&1) || abort '기존 GUI job 조회 실패'
printf '%s\n' "$gui_info" | /usr/bin/grep -E '^[[:space:]]*(state|pid|path|program) =' || abort 'GUI 상태 필드 확인 실패'
gui_original=$(/bin/launchctl print-disabled gui/501) || abort 'GUI override 조회 실패'
printf '%s\n' "$gui_original" | /usr/bin/grep -E '^[[:space:]]*"com[.]ollama[.]ollama"[[:space:]]*=>[[:space:]]*(false|enabled)[[:space:]]*;?[[:space:]]*$' || abort '원래 GUI enabled 상태 확인 불가: 변경 전 보류'
# lsof의 종료 1 + 출력 없음만 빈 포트로 분기한다. 다른 오류는 숨기지 않는다.
listener_pids() {
  local out rc
  out=$(/usr/sbin/lsof -nP -t -iTCP:11434 -sTCP:LISTEN 2>&1); rc=$?
  if test "$rc" -eq 0; then printf '%s\n' "$out" | /usr/bin/sort -un
  elif test "$rc" -eq 1 && test -z "$out"; then return 0
  else return 1; fi
}
if connections=$(/usr/sbin/lsof -nP -iTCP:11434 -sTCP:ESTABLISHED 2>&1); then printf '%s\n' "$connections"
else rc=$?; test "$rc" -eq 1 && test -z "$connections" || abort '연결 조회 실패'; fi
/usr/bin/curl --fail --silent --show-error --max-time 10 http://127.0.0.1:11434/api/version || abort 'loopback 버전 조회 실패'
/usr/bin/curl --fail --silent --show-error --max-time 10 http://192.168.219.100:11434/api/version || abort 'LAN 주소 버전 조회 실패'
/usr/bin/curl --fail --silent --show-error --max-time 10 http://127.0.0.1:11434/api/ps || abort 'loopback 모델 조회 실패'
/usr/bin/curl --fail --silent --show-error --max-time 10 http://192.168.219.100:11434/api/ps || abort 'LAN 주소 모델 조회 실패'
/usr/bin/curl --noproxy '*' --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/health/deep || abort '전환 전 deep 기준값 조회 실패'
```

위 마지막 응답의 관찰 시각과 `ollama`·`redis`·`qdrant` 값을 전환 직전 기준으로 기록하고 전환·복구 뒤 같은 JSON 필드와 대조한다. HTTP 200만으로 정상이라고 판정하지 않는다.

기대값은 brownjeon/501/admin=yes, root 관리 LaunchDaemons 디렉터리, 앞서 확인한 두 serve, version 0.40.6이다. 앱 plist의 선택 버전 검사와 CLI 참고 출력, 연결된 서버의 `/api/version`을 구분한다. CLI 출력만으로 실행 파일과 서버의 버전이 모두 같다고 판정하지 않는다. 모델 목록은 실행 시점의 관찰로 기록한다. 새 label 미등록과 빈 리스너의 예상 nonzero는 위 함수에서만 별도 처리한다. GUI override는 원래 관찰한 enabled 상태를 `false` 또는 `enabled`로 확인한다. system override는 해당 label의 기존 항목 존재 자체를 보류하므로 boolean 출력 형식을 가정하지 않는다.

위 문장의 실행 기준: 사용자·uid·권한·실제 경로가 관찰과 다르거나 새 label이 이미 등록/disabled 상태라면 보류한다. 대상 plist가 이미 있으면 덮어쓰지 않는다. 기존 파일의 정체·소유·권한·UserName을 확인한 뒤, 별도 검토한 경우에만 `/usr/bin/sudo /bin/cp -p <기존 절대경로> <존재하지 않는 root 관리 백업 절대경로>`로 보존하고 계획을 다시 정한다. 심볼릭 링크·사용자 쓰기 가능한 LaunchDaemons 디렉터리도 중단 조건이다.

모델 상주나 ESTABLISHED만으로 추론 실행 여부를 단정하지 않는다. 관찰한 모델·연결과 소유자를 기록하되 이미 승인된 단기 중단 범위를 유지한다. 실제 진행 중 요청이 확인되거나 고지 범위를 넘는 중단이 예상될 때 추가 판단을 받는다. 단순 미확인이나 모델 상주를 새 필수 설정·완료 목표로 승격하지 않으며, 다른 서비스나 소비 프로젝트를 임의 중지하지 않는다.

새 PID를 자동 수집하고 표적별 uid·serve 인수·실제 파일·시작 시각을 확인한다. 전체 환경을 출력하지 않는다.

```bash
OLLAMA_BIN=/Applications/Ollama.app/Contents/Resources/ollama
snapshot=$(listener_pids) || abort '리스너 조회 실패'
serve_pids=( $snapshot )
test "${#serve_pids[@]}" -eq 2 || { printf '예상한 두 리스너가 아님: 보류\n'; exit 1; }
assert_serve() {
  test "$(/bin/ps -p "$1" -o uid= | /usr/bin/tr -d ' ')" = 501 || return 1
  case "$(/bin/ps -p "$1" -o args= | /usr/bin/sed 's/[[:space:]]*$//')" in
    "$OLLAMA_BIN serve"|"ollama serve") ;; *) return 1 ;;
  esac
  /usr/sbin/lsof -a -p "$1" -d txt -Fn | /usr/bin/grep -Fxq "n$OLLAMA_BIN"
}
for i in "${!serve_pids[@]}"; do
  p=${serve_pids[$i]}
  assert_serve "$p" || { printf 'serve 정체 불일치: 보류\n'; exit 1; }
  starts[$i]=$(/bin/ps -p "$p" -o lstart=) && test -n "${starts[$i]}" || abort '시작 시각 조회 실패'
  /bin/ps -p "$p" -o pid=,ppid=,uid=,tty=,lstart=,comm= || abort '프로세스 조회 실패'
done
```

## 2. plist 준비 — 아직 bootstrap하지 않음

위 사전 조건과 사용자 승인을 확인한 후 실행한다. 사용자 쓰기 가능 파일을 root가 읽어 설치하지 않고, 아래 literal XML을 root 소유 경로에 직접 쓴다. `/Library/LaunchDaemons`의 보호와 대상 부재를 바로 다시 확인한다. root가 앱 바이너리를 실행하는 명령은 없다. 파일 작업용 시스템 도구와 launchctl만 sudo로 실행하며 job의 `UserName`은 brownjeon이다.

```bash
/bin/test ! -e /Library/LaunchDaemons/com.miraclepenguin.ollama.plist && /bin/test ! -L /Library/LaunchDaemons/com.miraclepenguin.ollama.plist || abort '대상 존재: 설치 중단'
/usr/bin/sudo -u brownjeon /bin/mkdir -p /Users/brownjeon/.ollama/logs || abort '로그 디렉터리 준비 실패'
/usr/bin/sudo /usr/bin/tee /Library/LaunchDaemons/com.miraclepenguin.ollama.plist >/dev/null <<'PLIST' || abort 'plist 쓰기 실패'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.miraclepenguin.ollama</string>
  <key>UserName</key><string>brownjeon</string>
  <key>ProgramArguments</key>
  <array><string>/Applications/Ollama.app/Contents/Resources/ollama</string><string>serve</string></array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>HOME</key><string>/Users/brownjeon</string>
    <key>OLLAMA_HOST</key><string>0.0.0.0:11434</string>
    <key>OLLAMA_MODELS</key><string>/Users/brownjeon/.ollama/models</string>
  </dict>
  <key>WorkingDirectory</key><string>/Users/brownjeon</string>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>/Users/brownjeon/.ollama/logs/launchdaemon.stdout.log</string>
  <key>StandardErrorPath</key><string>/Users/brownjeon/.ollama/logs/launchdaemon.stderr.log</string>
</dict>
</plist>
PLIST
/usr/bin/sudo /usr/sbin/chown root:wheel /Library/LaunchDaemons/com.miraclepenguin.ollama.plist || abort '소유권 설정 실패'
/usr/bin/sudo /bin/chmod 644 /Library/LaunchDaemons/com.miraclepenguin.ollama.plist || abort '권한 설정 실패'
/usr/bin/plutil -lint /Library/LaunchDaemons/com.miraclepenguin.ollama.plist || abort 'plist 문법 실패'
/bin/test -f /Library/LaunchDaemons/com.miraclepenguin.ollama.plist && /bin/test ! -L /Library/LaunchDaemons/com.miraclepenguin.ollama.plist || abort 'plist 실제 파일 아님'
test "$(/usr/bin/stat -f '%u:%g:%Lp' /Library/LaunchDaemons/com.miraclepenguin.ollama.plist)" = 0:0:644 || abort 'root:wheel 644 아님'
test "$(/usr/libexec/PlistBuddy -c 'Print :UserName' /Library/LaunchDaemons/com.miraclepenguin.ollama.plist)" = brownjeon || abort 'UserName 불일치'
```

**root:wheel 644 실제 일반 파일, UserName=brownjeon, literal XML과 동일함**을 확인한 후에만 다음 단계로 간다. 앱 바이너리가 사용자 쓰기 가능하므로 UserName 누락·root 실행이면 bootstrap하지 않는다. 이 검토안에는 토큰이 없어 plist 644를 사용한다. 다른 서비스의 토큰 plist 규칙을 혼용하지 않는다.

## 3. 로그인 항목 비활성화 → 두 serve 중지 → 전환

`gui/501/com.ollama.ollama`는 smd 제출 로그인 작업이며 당시 not running/enabled였다. 이름을 추정한 사용자 plist를 이동하지 않는다. 같은 사용자 GUI 세션에서 아래 service-target을 disable하고 bootout한다.

```bash
restore_gui_and_stop() {
  /bin/launchctl enable gui/501/com.ollama.ollama || abort 'GUI 원복 실패: kill/bootstrap 금지'
  local restored
  restored=$(/bin/launchctl print-disabled gui/501) || abort 'GUI 원복 상태 조회 실패: kill/bootstrap 금지'
  printf '%s\n' "$restored" | /usr/bin/grep -E '^[[:space:]]*"com[.]ollama[.]ollama"[[:space:]]*=>[[:space:]]*(false|enabled)[[:space:]]*;?[[:space:]]*$' || abort 'GUI enabled 원복 미확인: kill/bootstrap 금지'
  abort 'GUI disable 확인 불가: 원래 enabled로 복구 후 전환 중단'
}
/bin/launchctl disable gui/501/com.ollama.ollama || restore_gui_and_stop
disabled=$(/bin/launchctl print-disabled gui/501) || restore_gui_and_stop
printf '%s\n' "$disabled" | /usr/bin/grep -E '^[[:space:]]*"com[.]ollama[.]ollama"[[:space:]]*=>[[:space:]]*(true|disabled)[[:space:]]*;?[[:space:]]*$' || restore_gui_and_stop
if /bin/launchctl bootout gui/501/com.ollama.ollama; then :
else absent_job gui/501/com.ollama.ollama com.ollama.ollama || abort 'GUI bootout 실패'; fi
absent_job gui/501/com.ollama.ollama com.ollama.ollama || abort 'GUI job 잔존/재등록 또는 조회 오류'
```

disable 결과는 실제 출력의 정확한 label과 값 끝 경계를 기준으로 `true` 또는 `disabled`를 인정한다. 실제 적용 결과는 아직 미확인이며 어느 표기로 나올지 단정하지 않는다. 확인하지 못하면 원래 상태인 `false` 또는 `enabled`로 원복·재조회하고 전환을 중단한다. 이때 service kill·새 bootstrap은 하지 않는다. 이어지는 bootout은 이미 미등록인 경우만 `absent_job`으로 구분하며 권한 오류·다른 GUI 사용자·재등록은 보류한다. bootout이 원래 서버 일부 또는 전부를 종료할 수 있다. 이후 리스너 수가 0~2개인 것은 허용하지만, 사전에 확인한 PID·시작 시각·정체 집합의 부분집합이어야 한다. 새 PID·재사용 PID는 종료하지 않는다.

소켓·양쪽 `/api/ps`는 **GUI disable/bootout 직전** 다시 관찰하고 이미 승인된 중단 범위를 확인한다. 1절의 두 원표적 기록이 오래됐다면 그 시점에 다시 수집한다. bootout 뒤에는 두 개를 강제 기대하며 원표적을 다시 정의하지 않는다. 아래는 살아 있는 원표적만 검증해 TERM한다. 고정 PID, `pkill`, `killall`, 강제 SIGKILL은 사용하지 않는다.

```bash
snapshot=$(listener_pids) || abort 'bootout 후 리스너 조회 실패'
survivors=( $snapshot )
for p in "${survivors[@]}"; do
  index=-1
  for i in "${!serve_pids[@]}"; do test "$p" != "${serve_pids[$i]}" || index=$i; done
  test "$index" -ge 0 || abort '새 미확인 리스너: kill 금지'
  now=$(/bin/ps -p "$p" -o lstart=) || { test -z "$now" && continue; abort '프로세스 조회 오류'; }
  assert_serve "$p" && test "$now" = "${starts[$index]}" || abort 'PID 재사용/정체 변경: kill 금지'
done
for p in "${survivors[@]}"; do
  index=-1
  for i in "${!serve_pids[@]}"; do test "$p" != "${serve_pids[$i]}" || index=$i; done
  now=$(/bin/ps -p "$p" -o lstart=) || { test -z "$now" && continue; abort '프로세스 조회 오류'; }
  assert_serve "$p" && test "$now" = "${starts[$index]}" || abort '직전 정체 변경: kill 금지'
  if /bin/kill -TERM "$p"; then :
  elif /bin/ps -p "$p" -o pid= >/dev/null; then abort 'TERM 실패: 추가 kill 금지'; fi
done
```

살아남은 리스너가 0개면 TERM 없이 진행한다. 1개면 그 원표적만 종료하며, 이미 사라진 표적은 종료 대상으로 삼지 않는다. 필요하면 최대 30초 동안 읽기 전용 재관찰 후 아래 포트·원표적 종료 확인을 실행한다. 남아 있거나 새 PID가 보이면 bootstrap하지 않는다.

```bash
snapshot=$(listener_pids) || abort '포트 비움 조회 실패'
test -z "$snapshot" || abort '리스너 잔존: bootstrap 금지'
for p in "${serve_pids[@]}"; do
  if /bin/ps -p "$p" -o pid= >/dev/null; then abort '원표적 PID 잔존/재사용: 조사 후 진행'; fi
done
/usr/bin/sudo /bin/launchctl bootstrap system /Library/LaunchDaemons/com.miraclepenguin.ollama.plist || abort 'bootstrap 실패: 5절 복구 판단'
job_info=$(/bin/launchctl print system/com.miraclepenguin.ollama 2>&1) || abort 'job 조회 실패: 5절 복구 판단'
printf '%s\n' "$job_info" | /usr/bin/grep -E '^[[:space:]]*(state|pid|program|username) =' || abort 'job 상태 필드 확인 실패'
```

bootstrap 또는 초기 확인 실패 시 무작정 재시도·kickstart하지 않는다. KeepAlive 반복 실패도 성공으로 보지 않으며 5절로 복구한다.

## 4. 전환 직후 확인

```bash
snapshot=$(listener_pids) || abort '전환 후 리스너 조회 실패'
new_pids=( $snapshot )
test "${#new_pids[@]}" -eq 1 || { printf '단일 리스너 아님: 복구 판단\n'; exit 1; }
assert_serve "${new_pids[0]}" || abort '새 서버 정체 불일치'
/bin/ps -p "${new_pids[0]}" -o pid=,ppid=,uid=,lstart=,comm= || abort '새 서버 조회 실패'
/usr/sbin/lsof -nP -iTCP:11434 -sTCP:LISTEN || abort '새 서버 소켓 조회 실패'
/usr/bin/curl --fail --silent --show-error --max-time 10 http://127.0.0.1:11434/api/version || abort '전환 후 loopback 조회 실패'
/usr/bin/curl --fail --silent --show-error --max-time 10 http://192.168.219.100:11434/api/version || abort '전환 후 LAN 주소 조회 실패'
/usr/bin/curl --fail --silent --show-error --max-time 15 http://127.0.0.1:8000/health || abort 'gateway health 실패'
/usr/bin/curl --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/health/deep || abort 'gateway deep 조회 실패'
```

별도로 **M4가 아닌 M2 또는 Ubuntu에서** 다음 명령을 실행해 전환 전 외부 LAN 기준값 `0.40.6`과 비교한다. M4에서 자기 LAN 주소를 curl한 결과만으로 외부 LAN 도달성을 확인했다고 기록하지 않는다.

```bash
# M2 또는 Ubuntu에서 실행
/usr/bin/curl --noproxy '*' --fail --silent --show-error --max-time 5 http://192.168.219.100:11434/api/version || { printf '외부 LAN 확인 실패: 다음 단계 금지\n'; exit 1; }
```

launchctl의 job PID와 유일한 리스너 PID가 같고 uid501/brownjeon, 실제 앱 바이너리, 실제 IPv4/IPv6 소켓, loopback과 다른 기기에서 version `0.40.6`임을 대조한다. gateway `/health/deep`는 HTTP 200만으로 정상 판정하지 않고 **JSON의 `ollama=true`, `redis=true`, `qdrant=true`가 전환 전 기준을 유지하는지 사람이 직접 확인한다.** 값이 다르면 진행하지 않고 복구를 판단하며 해당 타 서비스를 변경하지 않는다. 이 결과는 기동·GET 상태 확인이다. **생성·임베딩·Metal 성능·무GUI/authrestart·로그인 후 재기동 방지의 실제 검증은 후속 미실행**으로 남기고 최종 이전 완료를 선언하지 않는다.

## 5. 실패 시 단일 수동 서버로 복구

root가 사용자 바이너리를 실행하는 복구를 하지 않는다. 새 daemon의 자동 재기동을 차단한 뒤 등록된 경우에만 bootout한다. 실패로 앞의 bash가 종료됐다면 새 `/bin/bash` 세션에서 아래 독립된 복구 블록을 사용한다. 미등록 오류만 별도로 처리하며 권한·조회·종료 실패를 숨기지 않는다.

```bash
restore_abort() { printf '%s\n' "$1" >&2; exit 1; }
/usr/bin/sudo /bin/launchctl disable system/com.miraclepenguin.ollama || restore_abort '복구 disable 실패'
if state=$(/bin/launchctl print system/com.miraclepenguin.ollama 2>&1); then
  /usr/bin/sudo /bin/launchctl bootout system/com.miraclepenguin.ollama || restore_abort '복구 bootout 실패'
else
  case "$state" in *'Could not find service "com.miraclepenguin.ollama"'*) : ;; *) restore_abort '복구 job 조회 오류' ;; esac
fi
if state=$(/bin/launchctl print system/com.miraclepenguin.ollama 2>&1); then restore_abort 'daemon 잔존'
else case "$state" in *'Could not find service "com.miraclepenguin.ollama"'*) : ;; *) restore_abort 'job 미등록 확인 실패' ;; esac; fi
if sockets=$(/usr/sbin/lsof -nP -t -iTCP:11434 -sTCP:LISTEN 2>&1); then restore_abort '리스너 잔존: 수동 서버 기동 금지'
else rc=$?; test "$rc" -eq 1 && test -z "$sockets" || restore_abort '포트 비움 조회 오류'; fi
```

job 미등록과 **포트 비움**을 확인한다. 다른 PID가 남아 있으면 그 정체를 재조사하고 이 복구 명령으로 종료 범위를 확대하지 않는다. root 소유 새 plist는 증거로 보존하며 삭제하지 않는다. 로그인 작업도 일단 disabled로 유지한다.

아래는 사용자가 직접 sudo를 입력한 뒤 brownjeon 권한의 셸에서 단일 수동 서버를 분리 실행한다. 사용자 LAN 유지 결정에 따라 `0.0.0.0:11434`로 LAN과 기존 API의 IPv4 loopback을 함께 회복한다. HOME·모델 위치·context 미지정은 현재 API 기준을 유지하며, 기존 전체 프로세스 환경의 완전 복제는 아니다.

```bash
/usr/bin/sudo -u brownjeon /bin/sh <<'RESTORE' || restore_abort '복구용 사용자 셸 실행 실패'
cd /Users/brownjeon || exit 1
/usr/bin/nohup /usr/bin/env -i HOME=/Users/brownjeon USER=brownjeon LOGNAME=brownjeon PATH=/usr/bin:/bin:/usr/sbin:/sbin OLLAMA_HOST=0.0.0.0:11434 OLLAMA_MODELS=/Users/brownjeon/.ollama/models /Applications/Ollama.app/Contents/Resources/ollama serve >>/Users/brownjeon/.ollama/logs/manual-restore.log 2>&1 </dev/null &
RESTORE
```

위 사용자 셸 성공은 백그라운드 서버의 기동 성공을 뜻하지 않는다. 최대 30초의 기동 관찰 후 다음 확인을 한 번 수행하며 실패 시 다시 기동하지 않는다.

```bash
/usr/sbin/lsof -nP -iTCP:11434 -sTCP:LISTEN || restore_abort '수동 서버 리스너 미확인'
/usr/bin/curl --fail --silent --show-error --max-time 10 http://127.0.0.1:11434/api/version || restore_abort '복구 loopback 조회 실패'
/usr/bin/curl --fail --silent --show-error --max-time 10 http://192.168.219.100:11434/api/version || restore_abort '복구 LAN 주소 조회 실패'
/usr/bin/curl --fail --silent --show-error --max-time 30 http://127.0.0.1:8000/health/deep || restore_abort '복구 gateway deep 조회 실패'
```

수동 복구 후에도 **M4가 아닌 M2 또는 Ubuntu에서** 다음 명령을 다시 실행해 외부 LAN 경로가 전환 전과 같은 `0.40.6`으로 응답하는지 확인한다.

```bash
# M2 또는 Ubuntu에서 실행
/usr/bin/curl --noproxy '*' --fail --silent --show-error --max-time 5 http://192.168.219.100:11434/api/version || { printf '복구 외부 LAN 확인 실패\n'; exit 1; }
```

단일 brownjeon 리스너·loopback 및 다른 기기의 LAN 버전 `0.40.6`을 확인한다. `/health/deep`의 HTTP 200뿐 아니라 **JSON의 `ollama=true`, `redis=true`, `qdrant=true`가 전환 전 기준과 같은지 사람이 직접 확인한다.** 실패하면 연속 재기동하지 않고 현재 중단 상태와 필요한 오류만 보고한다. 로그 전체나 환경 전체는 출력하지 않는다.

로그인 항목 원복은 아래처럼 enable 뒤 `false` 또는 `enabled`를 재확인한다. **기본 수동 복구와 동시에 실행하지 않는다.** 앱 기동은 `OLLAMA_CONTEXT_LENGTH=16384` 등 환경 차이를 다시 만들고 두 서버 중복을 재현할 수 있다. 앱 방식으로 되돌리기로 별도 결정한 경우 수동 복구 서버를 같은 정체 재검증 방식으로 먼저 멈추고, system daemon이 비활성·미등록이며 포트가 비었음을 확인한 뒤 실행한다.

```bash
/bin/launchctl enable gui/501/com.ollama.ollama || { printf 'GUI enable 실패: 중단\n'; exit 1; }
restored=$(/bin/launchctl print-disabled gui/501) || { printf 'GUI 원복 상태 조회 실패\n'; exit 1; }
printf '%s\n' "$restored" | /usr/bin/grep -E '^[[:space:]]*"com[.]ollama[.]ollama"[[:space:]]*=>[[:space:]]*(false|enabled)[[:space:]]*;?[[:space:]]*$' || { printf 'GUI enabled 원복 미확인: 중단\n'; exit 1; }
```

smd 작업은 파일 기반이 아니므로 enable만으로 즉시 재등록/기동된다고 주장하지 않는다. 새 daemon을 다시 시도하려면 실패 원인 검토와 승인 후 system label의 enable 상태까지 포함해 새 실행안을 확인한다.
