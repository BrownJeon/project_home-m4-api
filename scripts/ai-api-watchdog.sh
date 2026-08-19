#!/usr/bin/env bash
# FastAPI 게이트웨이 헬스체크 → 다운 시 재기동하는 cron 워치독.
#
# 2026-08-19 M4 SSH 접근 회복 후 실제 ~/ai-api-watchdog.sh(git 미관리, M4 로컬 전용) 원문과 대조 완료.
# 실측 차이 반영: uvicorn 실행은 `.venv/bin/python3.14 -m uvicorn`(직접 `.venv/bin/uvicorn` 아님),
# 로그는 `~/ai-api-local-logs/`(리포 안 `logs/`가 아님). 원본엔 없던 lock 조율·graceful stop은
# 신규 추가(원본은 기존 프로세스를 안 죽이고 무조건 새로 띄워, 실측 결과 죽지도 않은 프로세스
# 옆에 좀비 프로세스가 쌓이는 게 실제로 확인됨 — PID 재사용 없이 매번 새 프로세스만 쌓이는 구조).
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
  mkdir -p "$HOME/ai-api-local-logs"
  # 200>&- : must not let the backgrounded server inherit the deploy lock's
  # fd, or it holds flock forever — see deploy-home-m4-api.sh comment.
  nohup "$DIR/.venv/bin/python3.14" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1 \
    >>"$HOME/ai-api-local-logs/stdout.log" 2>>"$HOME/ai-api-local-logs/stderr.log" < /dev/null 200>&- &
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
