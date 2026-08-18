# 배포 아키텍처 마이그레이션 런북

> **상태 (2026-08-18)**: NFS 소스 쪽 준비(이 문서, `.gitignore` 정리, `deploy-home-m4-api.sh` 재작성, `scripts/ai-api-watchdog.sh` 기준선 추가)는 완료·push됨(commit `fa3fbf9`). **M4(`192.168.219.163`)가 SSH로 닿지 않아 이 문서의 실행 단계는 아직 아무것도 수행되지 않았다** — `webhook-deploy` 프로세스(실제 배포를 수행하는 인프라 호스트)에서 직접 시도한 SSH도 `Connection timed out`으로 실패했다(단순 세션 네트워크 제약이 아니라 M4 자체가 응답하지 않는 상태로 추정). 이 문서는 **M4가 다시 SSH로 응답할 때** 순서대로 실행하면 된다.

## 사전 검증 완료 (M4 없이, 로컬 시뮬레이션)

M4에 닿지 않는 동안 `deploy-home-m4-api.sh`의 REMOTE 블록 로직을 그대로 복사해 스크래치 디렉토리에서 mock uvicorn/pip으로 반복 실행해 실제 버그 2건을 찾아 수정했다(현재 `deploy-home-m4-api.sh`·`scripts/ai-api-watchdog.sh`에 반영 완료):

1. **락 파일디스크립터 상속으로 인한 영구 락**: `exec 200>"$LOCK"` 이후 `nohup uvicorn ... &`로 백그라운드 기동하면 그 자식 프로세스가 fd 200을 상속해서, 배포 스크립트 자신은 종료해도 오래 사는 uvicorn 프로세스가 계속 fd를 쥐고 있어 `flock`이 영원히 안 풀림 — 두 번째 배포부터 계속 "lock timeout"으로 실패하고 워치독도 영구히 skip. **수정**: nohup 라인에 `200>&-` 추가해 자식이 fd를 상속하지 않게 함.
2. **pkill 직후 재기동 시 포트 경합 가능성**: `pkill` 후 고정 `sleep 1`만 하고 바로 새 프로세스를 같은 포트로 기동 — 이전 프로세스가 (특히 이 앱의 lifespan shutdown에서 Redis/Ollama client를 정리하느라) 아직 완전히 죽지 않았으면 포트 바인딩이 실패할 수 있음. **수정**: `stop_matching()` 헬퍼로 SIGTERM 후 실제로 프로세스가 사라질 때까지(최대 10초) 폴링, 그래도 안 죽으면 SIGKILL.

검증한 시나리오(전부 통과): 정상 배포 → 연속 재배포(락 안 새는지) → 완전 실패(헬스체크 계속 실패) 시 롤백도 실패하면 깔끔하게 exit 1 → `git clean -fdx`가 `.venv`/`.env`/`data`/`logs`/`.deploy.lock` 실제로 보존하는지 → 워치독의 non-blocking flock이 배포 중엔 정확히 "busy"로 skip하는지 → macOS엔 `flock`이 기본 없으므로 그 경우를 강제해 `mkdir` 기반 락 폴백도 동작·정리(cleanup)까지 확인.

이 검증은 로직 자체의 정확성만 확인한 것이고, **실제 M4 환경(진짜 uvicorn, 진짜 launchd/cron 부재 환경, 진짜 NFS EPERM 제약)에서의 최종 확인은 여전히 아래 단계들로 M4가 켜진 뒤에 해야 한다.**

## 왜 이 마이그레이션이 필요한가

2026-08-09~10 다운타임 복구(agent-vault `T-014`) 이후 실제 서비스는 `~/home-m4-api-run`이라는 **rsync로 통째 복사된 사본**에서 돌고 있고, 포트는 임시로 8001로 바뀌어 있다. 이 상태에선 git push로 새 코드를 배포할 방법이 없다(기존 배포 스크립트는 이미 죽은 launchd 경로를 가정해서 매 push마다 실패하며 운영 프로세스를 오히려 죽이는 상태였음 — 새 `deploy-home-m4-api.sh`로 이미 교체 완료). 이 마이그레이션의 목표는 그 rsync 사본을 **독립 git clone**으로 바꿔서 `git push`가 실제로 배포를 트리거하게 만들고, 포트를 원래 표준인 8000으로 되돌리는 것이다.

## 사전 확인

```bash
ping -c 3 192.168.219.163
ssh -o BatchMode=yes -o ConnectTimeout=6 brownjeon@192.168.219.163 'echo ok'
```
`ok`가 찍히지 않으면 이 런북을 진행하지 말 것 — M4가 아직 안 켜졌거나 네트워크 문제가 남아있다는 뜻.

## 0단계 — 실제 워치독 스크립트 확보·대조 (필수, 가장 먼저)

`~/ai-api-watchdog.sh`는 지금까지 git으로 관리되지 않은 채 M4에만 존재해왔다. 이 저장소의 `scripts/ai-api-watchdog.sh`는 **네트워크 접근 불가 상태에서 T-014 로그를 근거로 재구성한 기준선**이므로, 실제 파일과 반드시 대조해야 한다.

```bash
ssh brownjeon@192.168.219.163 'cat ~/ai-api-watchdog.sh; echo "---crontab---"; crontab -l'
```

- 재기동 커맨드(uvicorn 실행 라인)가 `scripts/ai-api-watchdog.sh`와 다르면, **이 저장소 쪽을 실측값에 맞춰 수정**하고 파일 상단의 "⚠️ 기준선(baseline) 버전" 경고 주석을 지운다. `deploy-home-m4-api.sh`의 `restart_and_check()`도 동일한 커맨드로 맞춘다.
- 다르지 않으면 경고 주석만 지운다.
- 이후 `~/ai-api-watchdog.sh` 자체는 1단계에서 만드는 clone 안의 `scripts/ai-api-watchdog.sh`를 가리키는 심볼릭 링크로 바꿔서(`ln -sf ~/home-m4-api-run/scripts/ai-api-watchdog.sh ~/ai-api-watchdog.sh`), 이후로는 git push만으로 워치독 자신도 갱신되게 한다.

## 1단계 — 로컬사본을 독립 git clone으로 전환 (기존 8001 프로세스는 계속 띄운 채)

```bash
ssh brownjeon@192.168.219.163 bash -s <<'REMOTE'
set -eo pipefail
cd /Users/brownjeon/home-m4-api-run
git init -q
git remote add origin http://192.168.219.154:3000/brownjeon/project_home-m4-api.git
git fetch origin
git checkout -f -B main origin/main
.venv/bin/pip install -q -r requirements.txt
echo ">>> clone 전환 완료, 기존 프로세스는 아직 안 건드림"
curl -fsS http://localhost:8001/health && echo " <- 기존 8001 프로세스 정상"
REMOTE
```

## 2단계 — 워치독 심볼릭 링크 교체 + crontab 확인

```bash
ssh brownjeon@192.168.219.163 bash -s <<'REMOTE'
ln -sf /Users/brownjeon/home-m4-api-run/scripts/ai-api-watchdog.sh ~/ai-api-watchdog.sh
chmod +x /Users/brownjeon/home-m4-api-run/scripts/ai-api-watchdog.sh
crontab -l
REMOTE
```
crontab의 워치독 라인이 `~/ai-api-watchdog.sh`를 가리키고 있으면(심볼릭 링크로 이미 대체됐으므로) 수정 불필요. 다른 경로를 가리키고 있으면 `crontab -e`로 `~/home-m4-api-run/scripts/ai-api-watchdog.sh`를 가리키도록 고친다.

## 3단계 — 실제 포트 전환 (8001 → 8000)

여기서부터 실제 다운타임이 발생할 수 있다(수 초, 헬스체크 통과까지). `deploy-home-m4-api.sh`를 그대로 한 번 수동 실행해서 검증하는 게 가장 안전하다 — 이 스크립트 자체가 실패 시 자동 롤백하도록 짜여 있다:

```bash
bash /home/brownjeon/.local/webhook-deploy/deploy-home-m4-api.sh
```
(Linux 쪽 `webhook-deploy` 호스트에서 실행 — 이 스크립트가 내부적으로 M4에 SSH로 들어가 8001 프로세스를 내리고 8000으로 새로 띄운 뒤 헬스체크한다.)

성공하면 로그에 `>>> OK sha=... port=8000`이 찍힌다: `tail -20 /home/brownjeon/.local/webhook-deploy/logs/project_home-m4-api.log`

실패(헬스체크 실패 → 자동 롤백까지 실패)하면 T-014의 검증된 수동 복구 커맨드로 즉시 되돌린다:
```bash
ssh brownjeon@192.168.219.163 'cd /Users/brownjeon/home-m4-api-run && nohup .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8001 --workers 1 >>logs/stdout.log 2>>logs/stderr.log & disown'
```

## 4단계 — StockInvest `.env` 8001 → 8000 되돌리기 (3단계 성공 직후 바로)

```bash
# StockInvest/.env 에서:
# AI_API_BASE=http://192.168.219.163:8001  →  http://192.168.219.163:8000
pm2 restart stockinvest --update-env
```

## 5단계 — 검증

1. `tail -f /home/brownjeon/.local/webhook-deploy/logs/project_home-m4-api.log` — no-op 커밋 push 후 `>>> OK` 확인
2. TradingInvest·TheCareerMng·bjj-trainning 각각 실제 기능(매매 시그널 분석 / 이력서 요약 / 영상 생성) 1회씩 실행 — 3단계 이후 별도 조치 없이 자동 복구됐는지 확인
3. StockInvest `/v1/chat` 정상 확인
4. `ssh brownjeon@192.168.219.163 'ps aux | grep uvicorn'` — 정확히 1개, 포트 8000인지 확인
5. 의도적 실패 커밋(예: `requirements.txt`에 없는 패키지 추가)을 push해 롤백 경로 실제 동작 확인(선택, 여유 있을 때)

## 6단계 — 선택 정리

```bash
ssh brownjeon@192.168.219.163 'sudo launchctl bootout system/com.miraclepenguin.ai-api 2>/dev/null; sudo rm -f /Library/LaunchDaemons/com.miraclepenguin.ai-api.plist'
```
(T-014 때부터 크래시루프 중이던 잔재 정리. 무해하지만 sudo 필요 — 사용자가 직접.)
