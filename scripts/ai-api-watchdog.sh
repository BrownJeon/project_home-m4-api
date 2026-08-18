#!/usr/bin/env bash
# FastAPI 게이트웨이 헬스체크 → 다운 시 재기동하는 cron 워치독.
#
# ⚠️ 기준선(baseline) 버전입니다. 2026-08-09~10 다운타임 복구(agent-vault T-014) 때
# M4 위에 직접 작성돼 지금까지 git으로 관리되지 않던 실제 운영 스크립트(~/ai-api-watchdog.sh)를
# 이 세션은 네트워크 제약으로 원문을 확보하지 못해, T-014 로그에 남은 검증된 재기동 커맨드를
# 기준으로 재구성했습니다. M4 SSH 접근 가능한 세션에서 실제 ~/ai-api-watchdog.sh 와 대조해
# 차이가 있으면(특히 재기동 커맨드 자체) 반드시 이 파일 쪽을 실측값에 맞춰 고치고,
# 이 경고 주석을 지워주세요.
#
# 동작: 매분(cron) /health 확인 → 실패 시 uvicorn 재기동.
# deploy-home-m4-api.sh(webhook-deploy)와 같은 락 파일(.deploy.lock)을 non-blocking으로 잡아
# 배포 진행 중에는 이번 tick을 건너뛴다(60초 주기라 한 번 건너뛰어도 무해).
#
# 대상: ~/home-m4-api-run (NFS 소스와 독립된 로컬 git clone — README.md §6 참조)
#
# crontab 등록:
#   * * * * * /Users/<user>/home-m4-api-run/scripts/ai-api-watchdog.sh >> /Users/<user>/home-m4-api-run/logs/watchdog.log 2>&1

set -euo pipefail

DIR="$HOME/home-m4-api-run"
LOCK="$DIR/.deploy.lock"
PORT=8000

log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*"; }

if curl -fsS "http://localhost:$PORT/health" -o /dev/null 2>/dev/null; then
  exit 0
fi

log "health check failed on :$PORT — attempting restart"

stop_matching() {
  # SIGTERM then wait for actual exit (up to 10s) before SIGKILL — must match
  # deploy-home-m4-api.sh exactly, see its comment (found via local dry-run
  # testing 2026-08-18: blind pkill+sleep raced the app's lifespan shutdown).
  local pattern="$1" pids still
  pids=$(pgrep -f "$pattern" || true)
  [ -z "$pids" ] && return 0
  kill $pids 2>/dev/null || true
  for i in $(seq 1 20); do
    still=$(pgrep -f "$pattern" || true)
    [ -z "$still" ] && return 0
    sleep 0.5
  done
  still=$(pgrep -f "$pattern" || true)
  [ -n "$still" ] && kill -9 $still 2>/dev/null || true
}

restart() {
  cd "$DIR"
  stop_matching "uvicorn app.main:app.*--port $PORT"
  # 200>&- : must not let the backgrounded server inherit the deploy lock's
  # fd, or it holds flock forever — see deploy-home-m4-api.sh comment.
  nohup "$DIR/.venv/bin/uvicorn" app.main:app --host 0.0.0.0 --port "$PORT" --workers 1 \
    >>"$DIR/logs/stdout.log" 2>>"$DIR/logs/stderr.log" 200>&- &
  disown
  sleep 4
  for i in 1 2 3 4 5; do
    curl -fsS "http://localhost:$PORT/health" -o /dev/null && return 0
    sleep 2
  done
  return 1
}

if command -v flock >/dev/null 2>&1; then
  exec 200>"$LOCK"
  if ! flock -n 200; then
    log "deploy in progress (lock held) — skipping this tick"
    exit 0
  fi
else
  if ! mkdir "$LOCK.d" 2>/dev/null; then
    log "deploy in progress (lock dir exists) — skipping this tick"
    exit 0
  fi
  trap 'rmdir "$LOCK.d" 2>/dev/null' EXIT
fi

if restart; then
  log "restart OK"
else
  log "restart FAILED"
  exit 1
fi
