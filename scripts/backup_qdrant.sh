#!/usr/bin/env bash
# Qdrant 컬렉션 자동 snapshot 백업.
#
# 동작:
#   1. 모든 컬렉션 목록 조회
#   2. 각 컬렉션의 snapshot 생성 (Qdrant /snapshots API)
#   3. KEEP_DAYS (기본 14일) 초과 snapshot 자동 삭제
#   4. 결과를 ~/services/home-m4-api/logs/qdrant-backup.log 에 누적
#
# 의존: curl, python3 (stdlib만), Qdrant 컨테이너 :6333 정상 동작.
# Snapshot 저장 위치: ~/services/qdrant_storage/snapshots/<collection>/<name>.snapshot
#   → docker compose volume 안. Qdrant 가 직접 관리.
#
# cron 등록 (M4):
#   crontab -e
#   0 4 * * * /Users/<user>/services/home-m4-api/scripts/backup_qdrant.sh
#
# 또는 launchd LaunchAgent (cron 비추천 시):
#   docs/local-llm.md §9.6 운영 절 참고.
#
# 복원:
#   curl -X PUT http://localhost:6333/collections/<name>/snapshots/recover \
#     -H "Content-Type: application/json" \
#     -d '{"location":"file:///qdrant/storage/snapshots/<name>/<file>.snapshot"}'

set -euo pipefail

QDRANT="${QDRANT_URL:-http://localhost:6333}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
SNAPSHOT_DIR="${QDRANT_SNAPSHOT_DIR:-$HOME/services/qdrant_storage/snapshots}"
LOG_DIR="$HOME/services/home-m4-api/logs"
LOG="$LOG_DIR/qdrant-backup.log"

mkdir -p "$LOG_DIR"

log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*" >> "$LOG"; }

log "=== Qdrant snapshot backup 시작 (qdrant=$QDRANT, keep=${KEEP_DAYS}d) ==="

# 1. 컬렉션 목록 (Qdrant 응답: {"result":{"collections":[{"name":"..."}]},"status":"ok",...})
if ! collections_json=$(curl -sf "$QDRANT/collections"); then
  log "FATAL: $QDRANT/collections 응답 없음 — Qdrant 컨테이너 확인 필요"
  exit 1
fi

mapfile -t COLLECTIONS < <(
  echo "$collections_json" | python3 -c '
import sys, json
data = json.load(sys.stdin)
for c in data["result"]["collections"]:
    print(c["name"])
'
)

if [ ${#COLLECTIONS[@]} -eq 0 ]; then
  log "컬렉션 0개 — 백업 대상 없음"
  exit 0
fi

log "컬렉션 ${#COLLECTIONS[@]}개 감지: ${COLLECTIONS[*]}"

# 2. 각 컬렉션 snapshot 생성
ok_count=0
fail_count=0
for c in "${COLLECTIONS[@]}"; do
  if resp=$(curl -sf -X POST "$QDRANT/collections/$c/snapshots"); then
    name=$(echo "$resp" | python3 -c '
import sys, json
print(json.load(sys.stdin)["result"]["name"])
' 2>/dev/null) || name="?"
    log "OK $c → $name"
    ok_count=$((ok_count + 1))
  else
    log "FAIL $c (curl POST 실패)"
    fail_count=$((fail_count + 1))
  fi
done

# 3. 보관 정책 — KEEP_DAYS 초과 .snapshot 삭제
purged=0
if [ -d "$SNAPSHOT_DIR" ]; then
  while IFS= read -r f; do
    [ -z "$f" ] && continue
    rm -f "$f"
    log "purged $f"
    purged=$((purged + 1))
  done < <(find "$SNAPSHOT_DIR" -type f -name "*.snapshot" -mtime +"$KEEP_DAYS" 2>/dev/null)
fi

log "=== 완료: ok=$ok_count fail=$fail_count purged=$purged ==="

if [ "$fail_count" -gt 0 ]; then
  exit 2
fi
