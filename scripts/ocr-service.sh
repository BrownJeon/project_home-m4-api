#!/usr/bin/env bash
# OCR 전용 TLS 진입점(app.ocr_server, 기본 :8300) 기동·정지·확인 — task-013.
#
# 사용: bash scripts/ocr-service.sh start|stop|restart|check|ensure
#   start   : 이미 떠 있으면 아무것도 안 함. 포트를 다른 프로세스가 쥐고 있으면 정리하거나 실패(아래).
#             성공 = 새로 띄운 PID 가 살아 있고 · 그 PID 가 포트를 리슨하고 · /health 200.
#   stop    : PID 파일의 프로세스만 종료(종료 전 명령줄이 app.ocr_server 인지 확인)
#   restart : stop → start (배포가 부른다)
#   check   : 상태·헬스만 출력(변경 없음). 정상 0, 아니면 1
#   ensure  : 워치독용. 배포·:8000 재기동 중(.deploy.lock.d 존재)이면 건너뜀. "다운"(연결·TLS 실패·시간 초과)이
#             연속 2회이거나 프로세스가 없을 때만 restart. HTTP 응답이 오면 상태 코드와 무관하게 살아 있음
#             (uvicorn limit_concurrency 초과 503 = 포화, 다운 아님 — Reviewer M2). 전체 실행 시간 상한
#             OCR_ENSURE_MAX_SECONDS(기본 55초) — 넘으면 스스로 끝낸다(Reviewer M3).
#
# 잠금: OCR 수명 주기(start·stop·restart·ensure)는 OCR 전용 잠금($STATE_DIR/ocr-service.lock.d)으로 직렬화한다.
# :8000 의 배포 잠금(.deploy.lock.d)은 **잡지 않고 보기만 한다** — ensure 가 OCR 을 재기동하는 동안 :8000 워치독·
# 배포가 막히지 않게(Reviewer M3). 배포의 restart 는 OCR 잠금을 최대 OCR_LOCK_WAIT_SECONDS(기본 70초) 기다린다.
#
# 포트 선점(Reviewer M1): start 전에 포트 리슨 PID 를 확인한다. 그 PID 가 app.ocr_server 이고 작업 디렉터리가
# $DIR 이면(PID 파일만 사라진 우리 서버) PID 파일을 복구해 stop 경로로 정리한다. 아니면 아무것도 죽이지 않고 실패.
#
# 프로세스 종료는 PID 로만 한다(ISS-0002) — pkill -f·killall·이름/패턴 종료를 쓰지 않는다.
# 비밀이 아닌 운영 값만 환경 변수로 넘긴다. ADMIN_TOKEN·REDIS_URL 등은 앱이 $DIR/.env 에서 읽는다.
# OCR 기동 실패는 :8000 게이트웨이에 영향을 주지 않는다(이 스크립트는 :8000 을 건드리지 않는다).
set -euo pipefail

DIR="${HOME_M4_API_DIR:-$HOME/home-m4-api-run}"
PORT="${OCR_PORT:-8300}"
TLS_DIR="${OCR_TLS_DIR:-$HOME/.config/home-m4-api-ocr-tls}"
CERT="$TLS_DIR/ocr-server.crt"
KEY="$TLS_DIR/ocr-server.key"
HELPER_DIR="${OCR_HELPER_DIR:-$HOME/.local/share/home-m4-api/ocr-helper}"
# 127.0.0.1·::1 = M4 자신(워치독·자체 시험), 125.177.194.26 = Ubuntu 앱 서버의 M4 쪽 출발 주소(2026-11-20 실측)
ALLOWED_IPS="${OCR_ALLOWED_CLIENT_IPS:-127.0.0.1,::1,125.177.194.26}"
LOG_DIR="${OCR_LOG_DIR:-$HOME/ai-api-local-logs}"
STATE_DIR="${OCR_STATE_DIR:-$HOME/.local/state/home-m4-api}"
PID_FILE="$STATE_DIR/ocr-server.pid"
PY="${OCR_PYTHON:-$DIR/.venv/bin/python3.14}"
DEPLOY_LOCK_DIR="$DIR/.deploy.lock.d"
OCR_LOCK="$STATE_DIR/ocr-service.lock.d"
FAIL_FILE="$STATE_DIR/ocr-ensure.failures"
LOCK_WAIT="${OCR_LOCK_WAIT_SECONDS:-70}"
ENSURE_MAX="${OCR_ENSURE_MAX_SECONDS:-55}"
ENSURE_DOWN_THRESHOLD="${OCR_ENSURE_DOWN_THRESHOLD:-2}"
START_WAIT="${OCR_START_WAIT_SECONDS:-15}"
EMPTY_LOCK_MAX_AGE="${OCR_EMPTY_LOCK_MAX_AGE_SECONDS:-120}"
# cron 의 PATH(/usr/bin:/bin)에는 /usr/sbin 이 없다 — lsof 는 절대 경로로 찾는다.
LSOF="${OCR_LSOF:-}"
if [ -z "$LSOF" ]; then
  if [ -x /usr/sbin/lsof ]; then LSOF=/usr/sbin/lsof; else LSOF="$(command -v lsof || true)"; fi
fi
MATCH="-m app.ocr_server"
LOCK_HELD=0

log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] [ocr-service] $*"; }

# 엄격한 헬스: /health 200 (start·check).
health() {
  curl -fsS --max-time 5 --cacert "$CERT" "https://127.0.0.1:$PORT/health" -o /dev/null 2>/dev/null
}

# 살아 있음: 고정 인증서로 TLS 연결이 되고 HTTP 응답이 왔으면(상태 코드 무관) 참. -f 없음 → 4xx/5xx 도 종료 0.
# 연결 거부(7)·TLS/인증서 실패(35·60 등)·시간 초과(28)만 "다운".
alive() {
  curl -sS --max-time 3 --cacert "$CERT" "https://127.0.0.1:$PORT/health" -o /dev/null 2>/dev/null
}

# 포트를 리슨 중인 PID 목록(한 줄에 하나). lsof 가 없으면 실패.
listen_pids() {
  [ -n "$LSOF" ] || { log "lsof not found — cannot verify port owner"; return 2; }
  "$LSOF" -nP -iTCP:"$PORT" -sTCP:LISTEN -t 2>/dev/null || true
}

proc_cmd() { ps -o command= -p "$1" 2>/dev/null || true; }

proc_cwd() {
  [ -n "$LSOF" ] || return 0
  "$LSOF" -a -p "$1" -d cwd -Fn 2>/dev/null | sed -n 's/^n//p' | head -n 1
}

# 잠금 디렉터리의 나이(초). 읽지 못하면 0(회수하지 않는 쪽).
lock_age() {
  local m
  m="$(stat -f %m "$OCR_LOCK" 2>/dev/null || stat -c %Y "$OCR_LOCK" 2>/dev/null || true)"
  [[ "$m" =~ ^[0-9]+$ ]] || { echo 0; return; }
  echo $(( $(date +%s) - m ))
}

# OCR 수명 주기 잠금. $1 = 기다릴 초(0 이면 한 번만 시도). 잡은 프로세스 PID 를 안에 적고,
# 그 PID 가 죽어 있으면(강제 종료로 남은 잠금) 회수한다.
acquire_ocr_lock() {
  local wait_s="$1" waited=0 holder
  mkdir -p "$STATE_DIR" && chmod 700 "$STATE_DIR"
  while ! mkdir "$OCR_LOCK" 2>/dev/null; do
    holder="$(tr -d '[:space:]' 2>/dev/null < "$OCR_LOCK/pid" || true)"
    if [[ "$holder" =~ ^[0-9]+$ ]] && ! kill -0 "$holder" 2>/dev/null; then
      log "removing stale ocr lock (holder pid=$holder gone)"
      rm -f "$OCR_LOCK/pid"; rmdir "$OCR_LOCK" 2>/dev/null || true
      continue
    fi
    # mkdir 직후·pid 기록 전에 강제 종료되면 pid 없는 잠금이 남는다 — 일정 시간보다 오래됐으면 회수(C2 Codex 지적 3).
    if [ -z "$holder" ] && [ "$(lock_age)" -ge "$EMPTY_LOCK_MAX_AGE" ]; then
      log "removing stale ocr lock (no holder pid, older than ${EMPTY_LOCK_MAX_AGE}s)"
      rm -f "$OCR_LOCK/pid"; rmdir "$OCR_LOCK" 2>/dev/null || true
      continue
    fi
    if [ "$waited" -ge "$wait_s" ]; then
      return 1
    fi
    sleep 1
    waited=$((waited + 1))
  done
  echo "$$" > "$OCR_LOCK/pid"
  LOCK_HELD=1
}

release_ocr_lock() {
  [ "$LOCK_HELD" = 1 ] || return 0
  rm -f "$OCR_LOCK/pid"
  rmdir "$OCR_LOCK" 2>/dev/null || true
  LOCK_HELD=0
}

# PID 파일의 프로세스가 살아 있고 명령줄이 app.ocr_server 일 때만 그 PID 를 출력한다.
our_pid() {
  [ -f "$PID_FILE" ] || return 1
  local pid cmd
  pid="$(tr -d '[:space:]' < "$PID_FILE")"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  cmd="$(ps -o command= -p "$pid" 2>/dev/null || true)"
  case "$cmd" in
    *"$MATCH"*) echo "$pid" ;;
    *) return 1 ;;
  esac
}

helper_env() {
  local link target
  link="$HELPER_DIR/current"
  [ -L "$link" ] || { log "helper link missing: $link (run scripts/build-ocr-helper.sh)"; return 1; }
  target="$HELPER_DIR/$(readlink "$link")"
  [ -x "$target" ] && [ -f "$target.sha256" ] || { log "helper binary or .sha256 missing"; return 1; }
  HELPER_PATH="$target"
  HELPER_SHA="$(tr -d '[:space:]' < "$target.sha256")"
}

# 포트를 다른 프로세스가 쥐고 있으면: 우리 서버(app.ocr_server + 작업 디렉터리 $DIR)면 PID 파일을 복구해 stop,
# 그 밖이면 아무것도 죽이지 않고 실패. 포트가 비어 있으면 0.
reclaim_port() {
  local pids pid cmd cwd want_cwd rc=0
  pids="$(listen_pids)" || return 1
  [ -n "$pids" ] || return 0
  want_cwd="$(cd "$DIR" && pwd -P)"
  for pid in $pids; do
    cmd="$(proc_cmd "$pid")"
    cwd="$(proc_cwd "$pid")"
    case "$cmd" in
      *"$MATCH"*)
        if [ "$cwd" != "$want_cwd" ]; then
          log "port $PORT is held by app.ocr_server pid=$pid from another directory — refusing to start"
          rc=1; continue
        fi
        log "port $PORT is held by our app.ocr_server pid=$pid without a pid file — recovering pid file and stopping it"
        echo "$pid" > "$PID_FILE"
        stop
        ;;
      *)
        log "port $PORT is held by another process pid=$pid — refusing to start"
        rc=1
        ;;
    esac
  done
  [ "$rc" = 0 ] || return 1
  pids="$(listen_pids)" || return 1
  if [ -n "$pids" ]; then
    log "port $PORT is still in use after cleanup — refusing to start"
    return 1
  fi
}

start() {
  local pid
  if pid="$(our_pid)"; then
    log "already running pid=$pid"
    return 0
  fi
  [ -x "$PY" ] || { log "python not found: $PY"; return 1; }
  [ -r "$CERT" ] && [ -r "$KEY" ] || { log "TLS cert/key missing in $TLS_DIR (run scripts/ocr-tls-cert.sh)"; return 1; }
  mkdir -p "$LOG_DIR"
  mkdir -p "$STATE_DIR" && chmod 700 "$STATE_DIR"
  reclaim_port || return 1
  # 도우미가 없어도 기동한다 — /v1/ocr/image 는 503, /health/deep 이 상태를 보여 준다.
  HELPER_PATH="" HELPER_SHA=""
  helper_env || log "starting without a verified helper (OCR requests will return 503)"

  cd "$DIR"
  # 200>&- : 배포 스크립트가 잡은 락 fd 를 서버가 물려받지 않게(deploy-home-m4-api.sh·워치독과 같은 이유).
  env OCR_PORT="$PORT" \
      OCR_TLS_CERTFILE="$CERT" \
      OCR_TLS_KEYFILE="$KEY" \
      OCR_HELPER_PATH="$HELPER_PATH" \
      OCR_HELPER_SHA256="$HELPER_SHA" \
      OCR_ALLOWED_CLIENT_IPS="$ALLOWED_IPS" \
    nohup "$PY" -m app.ocr_server \
      >>"$LOG_DIR/ocr-stdout.log" 2>>"$LOG_DIR/ocr-stderr.log" < /dev/null 200>&- &
  pid=$!
  echo "$pid" > "$PID_FILE"
  disown 2>/dev/null || true

  # 성공 = ① 새 PID 가 살아 있고 ② 그 PID 가 포트를 리슨하고 ③ /health 200. ①②를 먼저 봐야 옛 서버의 헬스에
  # 속지 않는다(Reviewer M1).
  local i listeners
  for i in $(seq 1 "$START_WAIT"); do
    if ! kill -0 "$pid" 2>/dev/null; then
      log "process exited during startup pid=$pid (see $LOG_DIR/ocr-stderr.log)"
      rm -f "$PID_FILE"
      return 1
    fi
    listeners="$(listen_pids)" || listeners=""
    if printf '%s\n' "$listeners" | grep -qx "$pid" && health; then
      log "started pid=$pid port=$PORT"
      return 0
    fi
    sleep 1
  done
  log "startup check failed pid=$pid (not listening on :$PORT or /health not 200) — stopping it"
  stop
  return 1
}

stop() {
  local pid i
  if ! pid="$(our_pid)"; then
    [ -f "$PID_FILE" ] && log "stale pid file removed (process gone or not app.ocr_server)"
    rm -f "$PID_FILE"
    return 0
  fi
  kill -TERM "$pid" 2>/dev/null || true
  # 처리 중 요청(최대 20초)을 끝내도록 기다린다 — 서버의 graceful 상한은 30초.
  for i in $(seq 1 70); do
    kill -0 "$pid" 2>/dev/null || break
    sleep 0.5
  done
  if kill -0 "$pid" 2>/dev/null; then
    # SIGKILL 직전에 같은 PID 가 여전히 우리 서버인지 다시 확인한다(PID 재사용 방지).
    case "$(ps -o command= -p "$pid" 2>/dev/null || true)" in
      *"$MATCH"*) kill -KILL "$pid" 2>/dev/null || true; log "forced stop pid=$pid" ;;
    esac
  fi
  rm -f "$PID_FILE"
  log "stopped pid=$pid"
}

check() {
  local pid
  if pid="$(our_pid)"; then
    if health; then
      log "running pid=$pid port=$PORT health=ok"
      return 0
    fi
    log "running pid=$pid port=$PORT health=FAILED"
    return 1
  fi
  log "not running"
  return 1
}

# ensure 자기 시한: OCR_ENSURE_MAX_SECONDS 뒤 이 스크립트에 TERM 을 보내는 타이머(이 스크립트가 띄운 PID 로만 종료).
ENSURE_TIMER_PID=""
start_ensure_timer() {
  local me=$$
  (
    trap 'kill "$s" 2>/dev/null; exit 0' TERM
    sleep "$ENSURE_MAX" & s=$!
    wait "$s" && kill -TERM "$me" 2>/dev/null
  ) &
  ENSURE_TIMER_PID=$!
}

stop_ensure_timer() {
  [ -n "$ENSURE_TIMER_PID" ] || return 0
  kill -TERM "$ENSURE_TIMER_PID" 2>/dev/null || true
  wait "$ENSURE_TIMER_PID" 2>/dev/null || true
  ENSURE_TIMER_PID=""
}

on_ensure_exit() {
  stop_ensure_timer
  release_ocr_lock
}

on_ensure_term() {
  log "ensure exceeded ${ENSURE_MAX}s — giving up this round"
  on_ensure_exit
  trap - EXIT
  exit 124
}

read_failures() {
  local n
  n="$(tr -d '[:space:]' 2>/dev/null < "$FAIL_FILE" || true)"
  [[ "$n" =~ ^[0-9]+$ ]] && echo "$n" || echo 0
}

ensure() {
  # 아직 인증서를 만들지 않은 장비(운영 변경 6 이전)에서는 매분 재기동을 시도하지 않는다.
  [ -r "$CERT" ] && [ -r "$KEY" ] || return 0
  if [ -d "$DEPLOY_LOCK_DIR" ]; then
    log "deploy or :8000 restart in progress (deploy lock dir exists) — skipping"
    return 0
  fi
  mkdir -p "$STATE_DIR" && chmod 700 "$STATE_DIR"
  trap on_ensure_exit EXIT
  trap on_ensure_term TERM INT HUP
  start_ensure_timer
  if ! acquire_ocr_lock 0; then
    log "another ocr-service operation is running — skipping"
    return 0
  fi

  if alive; then
    rm -f "$FAIL_FILE"
    return 0
  fi

  local failures reason
  if our_pid >/dev/null; then
    failures=$(( $(read_failures) + 1 ))
    echo "$failures" > "$FAIL_FILE"
    if [ "$failures" -lt "$ENSURE_DOWN_THRESHOLD" ]; then
      log "no response on :$PORT (failure $failures/$ENSURE_DOWN_THRESHOLD) — waiting for the next round"
      return 0
    fi
    reason="no response $failures times in a row"
  else
    reason="server process not running"
  fi
  log "$reason on :$PORT — restarting"
  rm -f "$FAIL_FILE"
  stop
  start
}

with_lock() {
  trap release_ocr_lock EXIT
  if ! acquire_ocr_lock "$LOCK_WAIT"; then
    log "could not get the ocr lock within ${LOCK_WAIT}s ($OCR_LOCK) — another operation is running"
    return 1
  fi
  "$@"
}

restart() { stop; start; }

case "${1:-}" in
  start) with_lock start ;;
  stop) with_lock stop ;;
  restart) with_lock restart ;;
  check) check ;;
  ensure) ensure ;;
  *) echo "usage: $0 start|stop|restart|check|ensure" >&2; exit 2 ;;
esac
