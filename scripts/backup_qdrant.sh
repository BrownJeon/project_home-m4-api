#!/usr/bin/env bash
# Qdrant 컬렉션 자동 snapshot 백업.
#
# 동작:
#   1. 모든 컬렉션 목록 조회
#   2. 각 컬렉션의 snapshot 생성 (Qdrant /snapshots API)
#   3. KEEP_DAYS (기본 14일) 초과 snapshot 자동 삭제
#   4. 결과를 ~/services/qdrant-native/logs/qdrant-backup.log 에 누적
#
# 의존: curl, python3 (stdlib만), native Qdrant :6333 정상 동작.
# Snapshot 저장 위치: ~/services/qdrant-native/snapshots/<collection>/<name>.snapshot
#   → native Qdrant의 snapshots_path와 일치시켜야 한다.
#
# cron 등록 (M4):
#   crontab -e
#   0 4 * * * /Users/<user>/services/home-m4-api/scripts/backup_qdrant.sh
#
# 또는 launchd LaunchAgent (cron 비추천 시):
#   docs/local-llm.md §9.6 운영 절 참고.
#
# 복원:
#   curl -X PUT http://127.0.0.1:6333/collections/<name>/snapshots/recover \
#     -H "Content-Type: application/json" \
#     -d '{"location":"file:///Users/<user>/services/qdrant-native/snapshots/<name>/<file>.snapshot"}'
#   file URI는 native 프로세스에서 읽을 수 있는 실제 절대 경로다.

set -euo pipefail
umask 077

QDRANT="${QDRANT_URL:-http://127.0.0.1:6333}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
SNAPSHOT_DIR="${QDRANT_SNAPSHOT_DIR:-$HOME/services/qdrant-native/snapshots}"
LOG_DIR="$HOME/services/qdrant-native/logs"
LOG="$LOG_DIR/qdrant-backup.log"

mkdir -p "$LOG_DIR"
[ ! -L "$LOG_DIR" ] && [ ! -L "$LOG" ] || exit 1

log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*" >> "$LOG"; }

log "=== Qdrant snapshot backup 시작 (keep=${KEEP_DAYS}d) ==="

# 1. 컬렉션 목록 (Qdrant 응답: {"result":{"collections":[{"name":"..."}]},"status":"ok",...})
if ! collections_json=$(curl -sf "$QDRANT/collections"); then
  log "FATAL: collections 응답 없음 — Qdrant 서비스 확인 필요"
  exit 1
fi

if ! collection_names=$(printf '%s' "$collections_json" | python3 -c '
import sys, json
data = json.load(sys.stdin)
if data["status"] != "ok":
    raise ValueError()
collections = data["result"]["collections"]
if not isinstance(collections, list):
    raise ValueError()
names = [c["name"] for c in collections]
if not all(isinstance(n, str) and n and not any(ord(c) < 32 or ord(c) == 127 for c in n) for n in names):
    raise ValueError()
for name in names:
    print(name)
' 2>/dev/null); then
  log "FATAL: collections JSON 파싱/스키마 검증 실패"
  exit 1
fi

if [ -z "$collection_names" ]; then
  log "컬렉션 0개 — 백업 대상 없음"
  exit 0
fi
COLLECTIONS=()
while IFS= read -r collection; do
  COLLECTIONS[${#COLLECTIONS[@]}]="$collection"
done <<< "$collection_names"

log "컬렉션 ${#COLLECTIONS[@]}개 감지: ${COLLECTIONS[*]}"

# 2. 각 컬렉션 snapshot 생성
ok_count=0
fail_count=0
for c in "${COLLECTIONS[@]}"; do
  if resp=$(curl -sf -X POST "$QDRANT/collections/$c/snapshots"); then
    if name=$(printf '%s' "$resp" | python3 -c '
import sys, json
data = json.load(sys.stdin)
if not isinstance(data, dict) or data.get("status") != "ok" or not isinstance(data.get("result"), dict):
    raise ValueError()
name = data["result"].get("name")
if (not isinstance(name, str) or not name or not name.endswith(".snapshot")
        or "/" in name or "\\" in name or ".." in name
        or any(ord(c) < 32 or ord(c) == 127 for c in name)):
    raise ValueError()
print(name)
' 2>/dev/null); then
      log "OK $c → $name"
      ok_count=$((ok_count + 1))
    else
      log "FAIL $c (snapshot JSON 검증 실패)"
      fail_count=$((fail_count + 1))
    fi
  else
    log "FAIL $c (curl POST 실패)"
    fail_count=$((fail_count + 1))
  fi
done

if [ "$fail_count" -gt 0 ]; then
  log "=== 완료: ok=$ok_count fail=$fail_count purge skipped: snapshot 생성 실패 ==="
  exit 2
fi

# 3. 보관 정책 — KEEP_DAYS 초과 .snapshot 삭제
if ! purge_result=$(python3 - "$SNAPSHOT_DIR" "$KEEP_DAYS" "$HOME" 2>/dev/null <<'PY'
import os
from pathlib import Path
import stat
import sys
import time

try:
    selected = Path(os.path.abspath(sys.argv[1]))
    keep = int(sys.argv[2])
    if keep < 0:
        raise ValueError()
    home = Path(sys.argv[3])
    root = home / "services/qdrant-native/snapshots"
    # Reject aliases into legacy assets, including symlinked native ancestors.
    for path in (root, selected):
        if any(p.is_symlink() for p in (path, *path.parents)):
            raise ValueError()
    root = root.resolve()
    selected = selected.resolve()
    if os.path.commonpath([str(root), str(selected)]) != str(root):
        raise ValueError()
    for protected in (home / "services/qdrant_storage",
                      home / "services/home-m4-api/migration-task-010"):
        protected = protected.resolve()
        if os.path.commonpath([str(selected), str(protected)]) in (str(selected), str(protected)):
            raise ValueError()
    # O_NOFOLLOW applies to one component: anchor every ancestor before walking.
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for component in selected.parts[1:]:
            next_fd = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                              dir_fd=fd)
            os.close(fd)
            fd = next_fd
    except BaseException:
        os.close(fd)
        raise
except (OSError, ValueError):
    print("purge skipped: unverified native snapshot path or retention")
    sys.exit(0)

purged = 0
try:
    now = time.time()
    def walk_error(error):
        raise error
    for _, directories, files, directory_fd in os.fwalk(".", dir_fd=fd,
                                                       follow_symlinks=False, onerror=walk_error):
        for name in files:
            if not name.endswith(".snapshot"):
                continue
            info = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
            if stat.S_ISREG(info.st_mode) and int((now - info.st_mtime) // 86400) > keep:
                os.unlink(name, dir_fd=directory_fd)
                purged += 1
finally:
    os.close(fd)
print("purged=" + str(purged))
PY
); then
  log "FATAL: native snapshot 정리 실패"
  exit 1
fi
log "$purge_result"

log "=== 완료: ok=$ok_count fail=$fail_count $purge_result ==="

if [ "$fail_count" -gt 0 ]; then
  exit 2
fi
