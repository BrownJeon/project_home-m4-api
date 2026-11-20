#!/usr/bin/env bash
# OCR 도우미(tools/ocr-helper/ocr-helper.swift) 컴파일 — task-013.
#
# 결과물은 저장소 밖(배포의 git clean 범위 밖)에 둔다:
#   ${OCR_HELPER_DIR:-~/.local/share/home-m4-api/ocr-helper}/
#     ocr-helper-<소스 sha256 앞 12자>          실행 파일(0700)
#     ocr-helper-<소스 sha256 앞 12자>.sha256   실행 파일의 sha256(app/ocr.py 가 실행 전 대조)
#     current -> ocr-helper-<…>                 scripts/ocr-service.sh 가 읽는 링크
# 같은 소스면 다시 컴파일하지 않는다(배포 시간 증가는 소스가 바뀐 배포에만).
#
# 사용: bash scripts/build-ocr-helper.sh [--self-test]
#   새 도우미의 --version 과 자체 시험(합성 글자 → Vision)을 **current 링크를 바꾸기 전에** 항상 실행하고,
#   하나라도 실패하면 current 를 그대로 두고 비정상 종료한다(C2 Codex 지적 5 채택).
#   --self-test : 예전 호출과의 호환용(이제 항상 실행하므로 효과 없음)
# 마지막 두 줄은 기계가 읽는 값이다: OCR_HELPER_PATH=… / OCR_HELPER_SHA256=…
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$REPO/tools/ocr-helper/ocr-helper.swift"
OUT_DIR="${OCR_HELPER_DIR:-$HOME/.local/share/home-m4-api/ocr-helper}"
SWIFTC="${SWIFTC:-swiftc}"
for arg in "$@"; do
  case "$arg" in
    --self-test) ;;  # 호환용 — 자체 시험은 항상 실행
    *) echo "usage: $0 [--self-test]" >&2; exit 2 ;;
  esac
done

log() { echo "[build-ocr-helper] $*" >&2; }
die() { log "ERROR: $*"; exit 1; }

sha256_of() {
  if command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    sha256sum "$1" | awk '{print $1}'
  fi
}

[ -f "$SRC" ] || die "source not found: $SRC"
command -v "$SWIFTC" >/dev/null 2>&1 || die "swiftc not found (macOS + Xcode Command Line Tools 필요)"

umask 077
mkdir -p "$OUT_DIR"
chmod 700 "$OUT_DIR"

SRC_SHA="$(sha256_of "$SRC")"
TAG="${SRC_SHA:0:12}"
NAME="ocr-helper-$TAG"
BIN="$OUT_DIR/$NAME"

if [ -x "$BIN" ] && [ -f "$BIN.sha256" ] && [ "$(sha256_of "$BIN")" = "$(tr -d '[:space:]' < "$BIN.sha256")" ]; then
  log "up to date: $NAME (compile skipped)"
else
  TMP="$OUT_DIR/.$NAME.tmp.$$"
  trap 'rm -f "$TMP" "$TMP.sha256"' EXIT
  log "compiling $NAME ..."
  started=$(date +%s)
  "$SWIFTC" -O -o "$TMP" "$SRC"
  chmod 700 "$TMP"
  sha256_of "$TMP" > "$TMP.sha256"
  # 실행 파일을 먼저, sha 파일을 나중에 옮긴다 — 둘이 어긋난 순간에 기동하면 sha 불일치로 503 이 날 뿐 다른 파일을 실행하지 않는다.
  mv -f "$TMP" "$BIN"
  mv -f "$TMP.sha256" "$BIN.sha256"
  trap - EXIT
  log "compiled in $(( $(date +%s) - started ))s"
fi

BIN_SHA="$(tr -d '[:space:]' < "$BIN.sha256")"
[ "$(sha256_of "$BIN")" = "$BIN_SHA" ] || die "sha256 mismatch after build: $NAME"

VERSION="$("$BIN" --version)" || die "helper --version failed (current link unchanged)"
log "version=$VERSION"

# 링크를 바꾸기 전에 새 도우미로 실제 인식을 한 번 해 본다 — 실패하면 current 는 이전 도우미를 계속 가리킨다.
if out="$("$BIN" --self-test)"; then
  log "self-test: $out"
else
  rc=$?
  die "self-test failed (exit $rc) — current link unchanged: $out"
fi

# 링크는 임시 이름으로 만든 뒤 rename — 바꾸는 순간에도 current 가 비지 않는다.
ln -sfn "$NAME" "$OUT_DIR/.current.tmp.$$"
mv -f "$OUT_DIR/.current.tmp.$$" "$OUT_DIR/current"
log "current -> $NAME"

echo "OCR_HELPER_PATH=$BIN"
echo "OCR_HELPER_SHA256=$BIN_SHA"
