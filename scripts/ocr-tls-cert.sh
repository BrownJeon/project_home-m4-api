#!/usr/bin/env bash
# OCR 전용 TLS 서버 키·인증서 생성/교체 — task-013 (운영 변경 6: 실행은 사용자 승인 뒤, M4 brownjeon 에서).
#
# - OCR 전용 자체 서명 인증서다. 키 서버(_sbkms) CA·인증서를 재사용하지 않는다(계약 §3-1). mTLS 없음.
# - EC P-256, SAN = IP:192.168.219.100,IP:127.0.0.1(OCR_TLS_SAN 으로 바꿀 수 있음), 유효 825일.
# - 위치: ${OCR_TLS_DIR:-~/.config/home-m4-api-ocr-tls}/ (디렉터리 0700, 키 0600, 인증서 0644)
#   저장소·배포의 git clean 범위 밖. 키는 이 장비 밖으로 내보내지 않는다 — 앱(TheSecondBrain)에는
#   공개 인증서(ocr-server.crt)만 고정값으로 전달한다.
# - 이미 있으면 덮어쓰지 않는다. --rotate 일 때만 교체한다. 교체 순서(C2 Codex 지적 4 채택):
#   ① 같은 디렉터리의 임시 경로(0600)에 새 키·인증서 생성 → ② openssl 로 검증(키-인증서 쌍 일치·SAN·만료 여유)
#   → ③ 구본을 날짜를 붙여 복사 보관 → ④ 새 것을 이름 바꿔 승격. 어느 단계든 실패하면 구본은 그대로 남는다
#   (④ 도중 실패하면 보관본으로 되돌린다).
#   교체 뒤: bash scripts/ocr-service.sh restart → 앱 쪽 고정 인증서도 같은 시점에 바꾼다.
# - 마지막에 만료일과 SHA-256 지문을 출력한다(앱 고정값 대조용). 키 내용은 출력하지 않는다.
#
# 사용: bash scripts/ocr-tls-cert.sh [--rotate]
set -euo pipefail

OPENSSL="${OPENSSL:-/opt/homebrew/bin/openssl}"
TLS_DIR="${OCR_TLS_DIR:-$HOME/.config/home-m4-api-ocr-tls}"
SAN="${OCR_TLS_SAN:-IP:192.168.219.100,IP:127.0.0.1}"
DAYS="${OCR_TLS_DAYS:-825}"
CERT="$TLS_DIR/ocr-server.crt"
KEY="$TLS_DIR/ocr-server.key"

ROTATE=0
for arg in "$@"; do
  case "$arg" in
    --rotate) ROTATE=1 ;;
    *) echo "usage: $0 [--rotate]" >&2; exit 2 ;;
  esac
done

log() { echo "[ocr-tls-cert] $*" >&2; }
die() { log "ERROR: $*"; exit 1; }

[ -x "$OPENSSL" ] || die "openssl not found: $OPENSSL (Homebrew openssl@3 필요 — 시스템 /usr/bin/openssl 은 LibreSSL)"
case "$("$OPENSSL" version)" in
  "OpenSSL 3."*) ;;
  *) die "OpenSSL 3.x required: $("$OPENSSL" version)" ;;
esac

show() {
  "$OPENSSL" x509 -in "$CERT" -noout -subject -enddate -fingerprint -sha256 -ext subjectAltName
}

umask 077
mkdir -p "$TLS_DIR"
chmod 700 "$TLS_DIR"

EXISTING=0
if [ -e "$CERT" ] || [ -e "$KEY" ]; then
  if [ "$ROTATE" != 1 ]; then
    log "already exists — not overwriting (use --rotate to replace): $TLS_DIR"
    [ -f "$CERT" ] && show
    exit 3
  fi
  EXISTING=1
fi

TMP_KEY="$TLS_DIR/.ocr-server.key.tmp.$$"
TMP_CERT="$TLS_DIR/.ocr-server.crt.tmp.$$"
trap 'rm -f "$TMP_KEY" "$TMP_CERT"' EXIT

# ① 임시 경로에 생성. 설정 파일 기본 확장(v3_ca 의 CA:TRUE 등)이 섞이지 않게 확장을 이 자리에서 모두 지정한다.
"$OPENSSL" req -x509 -new -sha256 -nodes \
  -newkey ec -pkeyopt ec_paramgen_curve:P-256 \
  -keyout "$TMP_KEY" -out "$TMP_CERT" -days "$DAYS" \
  -subj "/CN=home-m4-api-ocr" \
  -extensions ocr_ext \
  -config <(printf '%s\n' \
    '[req]' 'distinguished_name = dn' '[dn]' \
    '[ocr_ext]' \
    "subjectAltName = $SAN" \
    'basicConstraints = critical, CA:FALSE' \
    'keyUsage = critical, digitalSignature' \
    'extendedKeyUsage = serverAuth' \
    'subjectKeyIdentifier = hash' \
    'authorityKeyIdentifier = keyid') \
  || die "certificate generation failed — existing files untouched"
chmod 600 "$TMP_KEY"
chmod 644 "$TMP_CERT"

# ② 검증 — 키와 인증서의 공개 키가 같은지, SAN 항목이 모두 들어갔는지, 만료까지 하루 이상 남았는지.
pub_cert="$("$OPENSSL" x509 -in "$TMP_CERT" -noout -pubkey 2>/dev/null)" || die "new certificate unreadable — existing files untouched"
pub_key="$("$OPENSSL" pkey -in "$TMP_KEY" -pubout 2>/dev/null)" || die "new key unreadable — existing files untouched"
[ -n "$pub_cert" ] && [ "$pub_cert" = "$pub_key" ] || die "new key and certificate do not match — existing files untouched"
san_text="$("$OPENSSL" x509 -in "$TMP_CERT" -noout -ext subjectAltName 2>/dev/null)" || die "new certificate has no SAN — existing files untouched"
IFS=',' read -r -a san_items <<< "$SAN"
for item in "${san_items[@]}"; do
  item="$(echo "$item" | tr -d '[:space:]')"
  case "$item" in
    IP:*) want="IP Address:${item#IP:}" ;;
    *) want="$item" ;;
  esac
  grep -qF "$want" <<< "$san_text" || die "SAN entry missing in new certificate ($item) — existing files untouched"
done
"$OPENSSL" x509 -in "$TMP_CERT" -noout -checkend 86400 >/dev/null \
  || die "new certificate expires within a day — existing files untouched"

# ③ 구본 보관(복사 — 승격 전까지 구본은 제자리에 그대로 있다)
if [ "$EXISTING" = 1 ]; then
  STAMP="$(date +%Y%m%d-%H%M%S)"
  [ -e "$KEY" ] && { cp -p "$KEY" "$KEY.$STAMP" || die "could not back up the old key — existing files untouched"; }
  [ -e "$CERT" ] && { cp -p "$CERT" "$CERT.$STAMP" || die "could not back up the old certificate — existing files untouched"; }
  log "previous cert/key kept as *.$STAMP"
fi

# ④ 승격(같은 파일 시스템 안 rename). 두 번째가 실패하면 보관본으로 되돌린다.
mv -f "$TMP_KEY" "$KEY" || die "could not install the new key — existing files untouched"
if ! mv -f "$TMP_CERT" "$CERT"; then
  if [ "$EXISTING" = 1 ] && [ -e "$KEY.$STAMP" ]; then
    cp -p "$KEY.$STAMP" "$KEY" && log "restored the previous key from *.$STAMP"
  fi
  die "could not install the new certificate"
fi
trap - EXIT

log "created: $CERT (key: $KEY, 0600)"
show
