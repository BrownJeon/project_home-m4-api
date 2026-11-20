# OCR 진입점 운영 반영 제안 패치 — 운영 변경 2·5 (task-013)

> **상태: 제안, 미적용.** 두 파일 모두 저장소 밖 운영 파일이다. 적용은 사용자 승인 뒤에만 한다.
> 작성 2026-11-20, task-013 Developer. 근거·판정은 `agent-vault/10-Flow/tasks/task-013-ocr-image-endpoint.md`
> (Reviewer M3·M4, Leader 결정).

**작성 근거와 한계**

- Ubuntu 배포 스크립트의 원격 부분은 `ssh "$MAC_HOST" bash -s <<'REMOTE'` — **따옴표 있는 here-doc** 이라 본문의 `$…` 는
  **M4 쪽에서** 확장된다(Leader 가 2026-11-20 실제 파일을 읽어 확인). 성공 표지는 `>>> OK sha=… port=8000`.
- M4 워치독 `~/ai-api-watchdog.sh` 는 git 미관리 복사본이다. 이 문서의 diff 는 **저장소 사본 `scripts/ai-api-watchdog.sh` 의 구조**를 기준으로
  썼고, 이력서 착수 실측(`:8000` 정상이면 바로 `exit 0`, M4 에 `flock` 없음 → `.deploy.lock.d` mkdir 잠금)과 맞춘 것이다.
- 이 문서를 쓴 Developer 는 두 운영 파일을 직접 열지 않았다. 그래서 각 절의 **"적용 전 원본 대조"** 를 통과해야만 diff 를 적용한다.
  대조에서 전제가 하나라도 다르면 적용하지 말고 Leader 에게 돌려보낸다.
- 적용 순서: **운영 변경 6(인증서 생성) → 2(배포) → 5(워치독)**. 인증서가 없는 상태에서 2 를 적용하면 매 배포가 `!!! OCR` 로 실패 표시된다
  (`ocr-service.sh start` 가 인증서 없음으로 거부). 5 는 인증서가 없으면 아무것도 하지 않는다.

---

## 운영 변경 2 — Ubuntu `~/.local/webhook-deploy/deploy-home-m4-api.sh`

### 적용 전 원본 대조 (Ubuntu, 읽기만)

```bash
F=~/.local/webhook-deploy/deploy-home-m4-api.sh
grep -n "bash -s <<'REMOTE'" "$F"     # ① 1줄 나와야 한다. 따옴표 없는 <<REMOTE 면 이 diff 를 쓰지 않는다(Ubuntu 에서 먼저 확장됨)
grep -n '^REMOTE$' "$F"               # ② here-doc 끝 줄
grep -n '>>> OK sha=' "$F"            # ③ 1줄, ①·② 사이, 롤백(else) 분기 밖의 성공 경로여야 한다
grep -n 'trap\|rmdir\|deploy.lock' "$F"   # ④ 원격 쪽 배포 잠금 해제가 trap(EXIT) 인지 — 아래 exit 1 에서도 잠금이 풀려야 한다
grep -n 'set -e' "$F"                 # ⑤ 원격 셸 옵션(아래 조각은 set -e 에서도 안전하게 썼다)
```

- **Leader 사전 대조(2026-11-20, 읽기만, Reviewer MINOR-A·B 대응)**: [확실] 원격 본문은 `set -eo pipefail` 이고, 배포 잠금은
  M4 에 `flock` 이 없어 `mkdir "$LOCK.d"` + `trap 'rmdir "$LOCK.d" 2>/dev/null' EXIT` 경로를 탄다 → 조각의 `exit 1` 에서도 잠금이 풀린다.
  `>>> OK sha=…` 는 `if restart_and_check; then … else (롤백) … fi` 의 성공 분기 마지막 줄이고, 그 `fi` 뒤에는 `REMOTE` 끝 줄뿐이라
  `exit 1` 이 건너뛰는 원격 명령은 없다. Ubuntu `~/.local/webhook-deploy/server.js` 는 배포 스크립트를 `spawn('bash', [scriptPath])` 로
  돌리며 시간 제한이 없다(grep 확인) → restart 최대 약 120초 + 컴파일이 webhook 에서 잘리지 않는다. 적용 직전 ①~⑤ 대조는 그래도 다시 한다.
- ④가 trap 이 아니라 `>>> OK` **뒤의** 명시적 `rmdir` 이면: 조각을 그 해제 줄 **뒤**로 옮긴다(이때 OCR 단계는 배포 잠금 밖에서 돌고,
  `ensure` 와는 OCR 전용 잠금으로 직렬화된다 — `restart` 가 최대 70초 기다린다).
- Ubuntu 쪽에서 ssh 종료 코드를 어떻게 다루는지(별도 롤백·재시도가 있는지) 확인한다. 아래 조각은 OCR 실패 때 원격 셸을 `exit 1` 로
  끝내므로, ssh 실패를 `:8000` 롤백으로 잇는 Ubuntu 쪽 코드가 있으면 적용하지 말고 돌려보낸다.

### 백업

```bash
cp -p "$F" "$F.bak-task013-$(date +%Y%m%d%H%M%S)"
```

### diff (`>>> OK sha=… port=8000` 줄 바로 뒤, 롤백 else 분기 밖)

```diff
       echo ">>> OK sha=… port=8000"          # ← 기존 줄(내용 그대로 둔다)
+      # --- task-013: OCR 전용 진입점(:8300). 실패해도 :8000 은 롤백하지 않는다(공유 게이트웨이 우선). ---
+      # 따옴표 here-doc 안이므로 아래 변수는 모두 M4 에서 확장된다.
+      OCR_RUN_DIR="$HOME/home-m4-api-run"
+      if [ -f "$OCR_RUN_DIR/scripts/ocr-service.sh" ]; then
+        OCR_SHA="$(git -C "$OCR_RUN_DIR" rev-parse HEAD 2>/dev/null || echo unknown)"
+        # </dev/null: here-doc 로 받은 원격 셸의 표준 입력(남은 스크립트 본문)을 자식이 먹지 않게 한다.
+        if bash "$OCR_RUN_DIR/scripts/build-ocr-helper.sh" </dev/null && bash "$OCR_RUN_DIR/scripts/ocr-service.sh" restart </dev/null; then
+          echo ">>> OCR OK sha=$OCR_SHA port=8300"
+        else
+          echo "!!! OCR FAILED sha=$OCR_SHA port=8300 (gateway :8000 kept, no rollback)"
+          exit 1
+        fi
+      fi
```

- `build-ocr-helper.sh`: 소스가 같으면 컴파일 생략. 새 도우미는 **자체 시험이 통과한 뒤에만** `current` 링크를 바꾼다(실패 → 링크 그대로, 비정상 종료 → `!!! OCR`).
- `ocr-service.sh restart`: OCR 전용 잠금을 최대 70초 기다린 뒤 stop(최대 35초) → start(최대 15초). 포트를 PID 파일 없는 옛 OCR 서버가 쥐고 있으면
  정리 후 기동하고, 다른 프로세스가 쥐고 있으면 실패한다. 성공 = 새 PID 생존 + 그 PID 리슨 + `/health` 200.
- `:8000` 롤백 경로(else 분기)에서는 OCR 단계를 부르지 않는다 — 롤백 대상 sha 에는 스크립트가 없을 수 있다.
- 배포 시간: 평소 +수 초(restart 의 graceful 대기), 도우미 소스가 바뀐 배포만 +컴파일(M2 실측 14초)·자체 시험(약 0.5초).

### 적용 후 확인

1. `bash -n "$F"` (문법), `diff "$F.bak-task013-…" "$F"` 로 추가 줄만 바뀌었는지.
2. 다음 push 의 webhook 로그에 `>>> OK sha=X port=8000` 다음 줄로 `>>> OCR OK sha=X port=8300`(같은 X).
3. M4: `bash ~/home-m4-api-run/scripts/ocr-service.sh check` → `health=ok`.

### 되돌리기

```bash
cp -p "$F.bak-task013-<시각>" "$F"            # Ubuntu
bash ~/home-m4-api-run/scripts/ocr-service.sh stop   # M4 — OCR 서버도 내리려면(PID 파일 기준)
```

---

## 운영 변경 5 — M4 `~/ai-api-watchdog.sh` (cron 매분)

### 적용 전 원본 대조 (M4, 읽기만)

```bash
W=~/ai-api-watchdog.sh
diff "$W" ~/home-m4-api-run/scripts/ai-api-watchdog.sh   # ① 저장소 사본과의 차이 — 아래 diff 는 저장소 사본 구조 기준
grep -n 'exit 0' "$W"                 # ② :8000 /health 성공 분기의 exit 0 (curl …/health 바로 뒤)
grep -n 'LOCK.d\|trap' "$W"           # ③ mkdir 잠금 분기와 trap 'rmdir "$LOCK.d"' EXIT
grep -n 'if restart' "$W"             # ④ 재기동 분기 끝(성공/실패 로그와 exit 1)
crontab -l | grep -n watchdog         # ⑤ 출력 리디렉션 위치(아래 조각은 별도 로그 파일로 보낸다)
```

①에서 ②~④의 구조(정상 즉시 `exit 0` · mkdir 잠금 + EXIT trap · 끝의 `if restart … exit 1`)가 다르면 적용하지 않는다.

### 백업

```bash
cp -p "$W" "$W.bak-task013-$(date +%Y%m%d%H%M%S)"
```

### diff (저장소 사본 구조 기준)

```diff
 log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $*"; }
+
+# task-013: OCR 전용 진입점(:8300) 감시. :8000 판정·복구가 **끝난 뒤에만** 부른다(Reviewer M3).
+# 백그라운드로 떼어 내므로 워치독의 종료 시간·종료 코드에 영향이 없다. ensure 는 스스로
+# OCR_ENSURE_MAX_SECONDS(기본 55초) 안에 끝난다 — GNU timeout 이 없는 M4 에서도 상한이 보장된다.
+ocr_ensure() {
+  local s="$DIR/scripts/ocr-service.sh"
+  [ -f "$s" ] || return 0
+  mkdir -p "$HOME/ai-api-local-logs"
+  nohup bash "$s" ensure >>"$HOME/ai-api-local-logs/ocr-ensure.log" 2>&1 </dev/null 200>&- &
+  return 0
+}

 if curl -fsS "http://localhost:$PORT/health" -o /dev/null 2>/dev/null; then
+  ocr_ensure
   exit 0
 fi
@@
 else
   if ! mkdir "$LOCK.d" 2>/dev/null; then
     log "deploy in progress (lock dir exists) — skipping this tick"
     exit 0
   fi
   trap 'rmdir "$LOCK.d" 2>/dev/null' EXIT
+  HELD_LOCK_DIR=1
 fi

-if restart; then
-  log "restart OK"
-else
-  log "restart FAILED"
-  exit 1
-fi
+rc=0
+if restart; then
+  log "restart OK"
+else
+  log "restart FAILED"
+  rc=1
+fi
+# :8000 잠금을 먼저 놓는다 — ensure 는 .deploy.lock.d 가 있으면 건너뛰기 때문(mkdir 경로일 때만, 남의 잠금은 건드리지 않음).
+if [ "${HELD_LOCK_DIR:-0}" = 1 ]; then rmdir "$LOCK.d" 2>/dev/null || true; trap - EXIT; fi
+ocr_ensure
+exit "$rc"
```

- 배포 중(`.deploy.lock.d` 있음)에 `:8000` 이 정상이면 `ocr_ensure` 가 불리지만, ensure 가 배포 잠금을 보고 바로 건너뛴다.
- 배포 중에 `:8000` 이 비정상이면 워치독은 기존대로 그 tick 을 건너뛰고(`exit 0`) OCR 도 보지 않는다.
- `ensure` 는 `:8000` 의 `.deploy.lock.d` 를 **잡지 않는다**(보기만) — OCR 재기동이 길어져도 `:8000` 감시·배포를 막지 않는다.
  OCR 끼리의 겹침(분이 넘어간 ensure 와 배포 restart)은 OCR 전용 잠금 `~/.local/state/home-m4-api/ocr-service.lock.d` 로 직렬화된다.
- `ensure` 판정: HTTP 응답이 오면(503 포화 포함) 살아 있음. 연결 거부·TLS 실패·3초 시간 초과가 **연속 2회**이거나 서버 프로세스가 없을 때만
  재기동. 정상이면 아무것도 쓰지 않으므로 `ocr-ensure.log` 는 사건이 있을 때만 자란다.
- `200>&-`: flock 경로의 잠금 fd 를 백그라운드 ensure 가 물려받지 않게(기존 재기동 줄과 같은 이유).

### 적용 후 확인

1. `bash -n "$W"`, `diff "$W.bak-task013-…" "$W"` 로 추가 줄만 바뀌었는지.
2. 2~3분 뒤 `~/ai-api-local-logs/watchdog`(crontab 의 리디렉션 대상)에 새 오류가 없고, `ocr-ensure.log` 가 비어 있거나 사건 줄만 있는지.
3. (선택, 짧은 OCR 중단을 감수할 때만) `bash ~/home-m4-api-run/scripts/ocr-service.sh stop` → 1~2분 안에
   `ocr-ensure.log` 에 `server process not running … restarting` 과 `started pid=…`, 이어서 `ocr-service.sh check` 가 `health=ok`.

### 되돌리기

```bash
cp -p "$W.bak-task013-<시각>" "$W"
```

이미 떠 있는 ensure 는 최대 55초 안에 스스로 끝난다. 남은 OCR 잠금은 보유 PID 가 죽었거나(즉시) pid 없이 120초가 지나면 다음 실행이 회수한다.
