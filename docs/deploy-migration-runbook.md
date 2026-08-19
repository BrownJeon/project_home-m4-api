# 배포 아키텍처 마이그레이션 런북

> **상태 (2026-08-19): 마이그레이션 완료.** M4가 SSH로 응답 확인된 뒤(IP가 `192.168.219.163`→`192.168.219.100`로 재할당됐던 게 원인) 아래 0~4단계를 전부 실행·검증했다. 실제 서비스는 `~/home-m4-api-run`(독립 git clone)에서 **포트 8000**으로 정상 서비스 중이며, `git push` → `webhook-deploy` 자동배포가 실측으로 성공했다(`>>> OK sha=... port=8000`).
>
> 아래 3단계에 있던 "실패 시 수동 복구" 명령은 원래 포트 8001을 쓰고 있었다(지금은 8000으로 정정됨) — 배포가 정식으로 8000 전환에 성공한 지금은 이 명령을 실행할 필요가 없다. 아래 절차는 **참고용 이력**으로 남겨두고, 다음에 재마이그레이션이 필요할 상황을 대비해 그대로 둔다. (실제로 8001에 프로세스가 계속 재생성되던 원인은 이 명령이 아니라 별개의 시스템 launchd였다 — 아래 "발견한 특이사항" 참조.)

## 실행 결과 요약

| 단계 | 결과 |
|---|---|
| 0. 워치독 원문 대조 | 완료. 실제 `~/ai-api-watchdog.sh`는 `.venv/bin/python3.14 -m uvicorn`(직접 `.venv/bin/uvicorn` 아님) + 로그는 `~/ai-api-local-logs/`(리포 `logs/` 아님) + 락/graceful-stop 없음(원본은 기존 프로세스 안 죽이고 무조건 새로 띄워 좀비 누적 확인됨) — `scripts/ai-api-watchdog.sh`를 실측값에 맞게 수정하고 `~/ai-api-watchdog.sh`를 그 파일로 심볼릭 링크 교체 완료 |
| 1. git clone 전환 | 완료. `~/home-m4-api-run`이 이제 Gitea 원격을 추적하는 독립 git clone. `.env`/`.venv`/`data`/`logs` 전부 무손실 보존 확인 |
| 2. 워치독 링크 교체 | 완료 (0단계에 통합) |
| 3. 포트 전환 | 완료. `deploy-home-m4-api.sh` 실행 → `>>> OK sha=e5d7d66 port=8000`. **단, 이 과정에서 `requirements.txt`가 Python 3.14용 사전빌드 wheel이 없는 구버전을 핀 하고 있어 최초 시도는 실패**(pydantic-core Rust 빌드가 PyO3 3.14 미지원으로 실패) — M4에 이미 설치된 실제 동작 버전에 맞춰 `requirements.txt`를 갱신(commit `e5d7d66`)한 뒤 재시도해 성공 |
| 4. StockInvest `.env` | 완료. `AI_API_BASE`를 `:8001`→`:8000`으로 변경 + `pm2 restart stockinvest --update-env`, `/api/health` 정상 확인 |
| 추가: bjj-trainning 폴백 기본값 | `classVideoService.js`/`chainAiVideoGenerator.js`의 `AI_API_BASE` 폴백 기본값도 `:8001`→`:8000`으로 수정(`.env`가 이미 8000이라 죽은 코드였지만 일관성을 위해 수정) |
| 추가: 죽은 launchd 정리 | `com.miraclepenguin.ai-api`가 여전히 launchd에 로드된 채 크래시루프 중이던 것을 발견 → `launchctl bootout` + plist를 `~/Library/LaunchAgents/disabled-20260819/`로 이동 |

## 발견한 특이사항 — 해결됨

마이그레이션 도중 `192.168.219.100:8001`에 프로세스가 계속(1~2분 간격) 재생성되는 현상을 발견. 워치독(신버전은 8000만 확인 — 배제)·`~/Library/LaunchAgents/com.miraclepenguin.ai-api`(포트 8000 대상이었음, 이미 unload — 배제)·colima·openclaw를 차례로 점검했지만 전부 무관했다.

**진짜 원인**: `/Library/LaunchDaemons/com.miraclepenguin.ai-api.plist`(시스템 LaunchDaemon, T-014 당시인 2026-08-09 23:09에 생성). T-014 기록엔 "`launchctl bootstrap`이 매번 `Bootstrap failed`로 실패한다"고 남아있었지만, `launchctl print system/com.miraclepenguin.ai-api`로 확인하니 실제로는 `state = running`이었다 — 그 이후 어느 시점부터(아마 사용자가 M4에 물리적으로 로그인한 GUI 세션이 있었을 때) 성공적으로 떠서 `KeepAlive:true`로 계속 유지되고 있었던 것. ProgramArguments가 NFS 옛 경로(`/Users/brownjeon/NFS/homes/.../home-m4-api`)에서 포트 8001로 uvicorn을 직접 실행하도록 하드코딩돼 있어, kill해도 launchd가 즉시 재기동시켰다.

사용자가 직접 `sudo launchctl bootout system/com.miraclepenguin.ai-api` + plist 삭제로 완전히 제거, `ps aux`에 8000 프로세스 하나만 남는 것 확인 완료(2026-08-19). 8000 서비스 자체는 이 기간 내내 영향받지 않았다(포트가 달라 충돌 없음).

---

## (참고 이력) 원래 작성했던 단계별 절차

### 사전 확인
```bash
ping -c 3 192.168.219.100
ssh -o BatchMode=yes -o ConnectTimeout=6 brownjeon@192.168.219.100 'echo ok'
```

### 0단계 — 워치독 스크립트 대조
```bash
ssh brownjeon@192.168.219.100 'cat ~/ai-api-watchdog.sh; echo "---crontab---"; crontab -l'
```

### 1단계 — 로컬사본을 독립 git clone으로 전환
```bash
ssh brownjeon@192.168.219.100 bash -s <<'REMOTE'
set -eo pipefail
cd /Users/brownjeon/home-m4-api-run
git init -q
git remote add origin http://192.168.219.154:3000/brownjeon/project_home-m4-api.git
git fetch origin
git checkout -f -B main origin/main
.venv/bin/pip install -q -r requirements.txt
REMOTE
```

### 2단계 — 워치독 심볼릭 링크 교체
```bash
ssh brownjeon@192.168.219.100 bash -s <<'REMOTE'
ln -sf /Users/brownjeon/home-m4-api-run/scripts/ai-api-watchdog.sh ~/ai-api-watchdog.sh
chmod +x /Users/brownjeon/home-m4-api-run/scripts/ai-api-watchdog.sh
REMOTE
```

### 3단계 — 배포 실행
```bash
bash /home/brownjeon/.local/webhook-deploy/deploy-home-m4-api.sh
```
성공 시 로그: `>>> OK sha=... port=8000` (`tail -20 /home/brownjeon/.local/webhook-deploy/logs/project_home-m4-api.log`)

**실패 시 수동 복구(포트 8000 기준으로 정정됨 — 절대 8001로 띄우지 말 것)**:
```bash
ssh brownjeon@192.168.219.100 'cd /Users/brownjeon/home-m4-api-run && pkill -f "uvicorn app.main:app.*--port 8000"; sleep 2; nohup .venv/bin/python3.14 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 >>~/ai-api-local-logs/stdout.log 2>>~/ai-api-local-logs/stderr.log < /dev/null & disown'
```

### 4단계 — StockInvest `.env` 되돌리기
```bash
# AI_API_BASE=http://192.168.219.100:8001 → :8000
pm2 restart stockinvest --update-env
```

### 5단계 — 검증
1. no-op 커밋 push 후 webhook-deploy 로그에서 `>>> OK` 확인
2. TradingInvest·TheCareerMng·bjj-trainning·StockInvest 실기능 확인
3. `ssh brownjeon@192.168.219.100 'ps aux | grep uvicorn'` — 포트 8000 프로세스 정확히 1개
4. 의도적 실패 커밋으로 롤백 경로 확인(선택)

### 6단계 — (완료) 죽은 launchd 정리
```bash
launchctl bootout gui/$(id -u)/com.miraclepenguin.ai-api
mv ~/Library/LaunchAgents/com.miraclepenguin.ai-api.plist* ~/Library/LaunchAgents/disabled-20260819/
```
