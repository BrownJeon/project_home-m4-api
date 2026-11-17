#!/bin/bash
# Wait without changing services; the operator runs sudo bootstrap after success.
set -u

fail() { printf '%s\n' "$1" >&2; exit 1; }
max_wait=${1:-180}
[[ "$max_wait" =~ ^[1-9][0-9]{0,2}$ ]] && (( max_wait <= 180 )) || fail '대기 시간은 1~180초여야 합니다.'
test "$(/usr/bin/id -un)" = brownjeon && test "$(/usr/bin/id -u)" = 501 || fail 'brownjeon 일반 셸에서 실행하세요. 이 파일 자체를 sudo로 실행하지 마세요.'
test "$(/bin/hostname)" = m4-api-server || fail 'M4에서 실행하세요.'

plist=/Library/LaunchDaemons/com.miraclepenguin.ollama.plist
expected=f1019d26eda3960285104a677cf757757827084d279e29f476ae9b40140946a7
test -f "$plist" && test ! -L "$plist" || fail '설치된 plist가 실제 파일이 아닙니다.'
test "$(/usr/bin/stat -f '%u:%g:%Lp' "$plist")" = 0:0:644 || fail 'plist 소유권·권한이 다릅니다.'
digest=$(/usr/bin/shasum -a 256 "$plist") || fail 'plist 해시 조회 실패'
test "${digest%% *}" = "$expected" || fail '설치된 plist 내용이 검토본과 다릅니다.'

if job=$(/bin/launchctl print system/com.miraclepenguin.ollama 2>&1); then
  fail '이미 등록된 job입니다. 상태를 먼저 확인하세요.'
else
  case "$job" in
    *'Could not find service "com.miraclepenguin.ollama"'*) ;;
    *) fail 'system job 상태를 확인할 수 없습니다.' ;;
  esac
fi

printf '기동 대기 중 (%s초). 이 터미널을 열어 두고 채팅에 대기 중이라고 알려주세요.\n' "$max_wait"
for ((attempt=0; attempt<max_wait; attempt++)); do
  listeners=$(/usr/sbin/lsof -nP -t -iTCP:11434 -sTCP:LISTEN 2>&1)
  rc=$?
  if test "$rc" -eq 1 && test -z "$listeners"; then
    printf '11434 포트 비움 확인. 입력하신 sudo 기동 명령으로 진행합니다.\n'
    exit 0
  fi
  test "$rc" -eq 0 && test -n "$listeners" || fail '리스너 조회 오류: 기동을 보류합니다.'
  /bin/sleep 1 || fail '대기 중단'
done
printf '대기 시간이 끝났습니다. 이 대기 도구는 서비스를 변경하지 않았습니다.\n' >&2
exit 2
