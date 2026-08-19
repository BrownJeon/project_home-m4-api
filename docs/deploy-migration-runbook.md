# 배포 아키텍처 마이그레이션 런북

> **상태 (2026-08-19): 마이그레이션 완료.** M4가 SSH로 응답 확인된 뒤(IP가 `192.168.219.163`→`192.168.219.100`로 재할당됐던 게 원인) 아래 0~4단계를 전부 실행·검증했다. 실제 서비스는 `~/home-m4-api-run`(독립 git clone)에서 **포트 8000**으로 정상 서비스 중이며, `git push` → `webhook-deploy` 자동배포가 실측으로 성공했다(`>>> OK sha=... port=8000`).
>
> **⚠️ 아래 3단계에 있던 "실패 시 수동 복구" 명령이 포트 8001을 쓰고 있었다 — 배포가 정식으로 8000 전환에 성공한 지금은 이 명령을 실행하면 안 된다.** 이 문서를 보고 "배포가 실패한 것 같다"며 저 명령을 실행하면 8001에 불필요한 프로세스가 뜨는 것뿐이니(8000 서비스와는 무관, 충돌 없음), 만약 그런 프로세스를 발견하면 그냥 `pkill -f "uvicorn app.main:app.*--port 8001"`로 지우면 된다. 아래 절차는 **참고용 이력**으로 남겨두고, 다음에 재마이그레이션이 필요할 상황을 대비해 그대로 둔다.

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

## 발견한 특이사항 (미해결, 참고용)

마이그레이션 도중 `192.168.219.100:8001`에 정체불명의 프로세스가 간헐적으로(수 분 간격) 재생성되는 현상을 관찰했다. 원인으로 워치독(신버전은 8000만 확인 — 배제됨)·`com.miraclepenguin.ai-api`(포트 8000 대상이었음 — 배제됨)·colima·openclaw를 모두 점검했으나 확정하지 못했다. `who`/`w` 확인 결과 `125.177.194.26`(Linux DMZ)에서 온 SSH 세션이 이 작업 내내 활성 상태였던 것으로 보아, **이 문서의 구버전(8001 대상 수동 복구 명령)을 그 세션에서 실행했을 가능성**이 유력하다 — 위 경고 문구로 그 명령을 정정해뒀으니 이후로는 재발하지 않을 것으로 예상한다. 8000 서비스 자체에는 영향 없었다(포트가 달라 충돌 없음).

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
