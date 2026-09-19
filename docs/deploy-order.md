# home-m4-api — 배포 작업절차서

> **이 프로젝트 배포의 정본.** 배포를 실행하기 전에 이 문서를 먼저 읽는다.
> 작성 2026-09-19 · 근거: [`deploy-migration-runbook.md`](deploy-migration-runbook.md)(2026-08-19 마이그레이션 실측)와
> VoiceVault 파일럿 작업서(`VoiceVault/docs/task-038-deploy-order.md`)의 형식.
>
> | 문서 | 다루는 것 |
> |---|---|
> | [`../../docs/dev-deploy-workflow.md`](../../docs/dev-deploy-workflow.md) | 워크스페이스 표준 배포 — **이 프로젝트는 대상이 아니다**(아래 §0) |
> | [`../../docs/webhook-deploy-guide.md`](../../docs/webhook-deploy-guide.md) | webhook 수신기 구조 |
> | [`deploy-migration-runbook.md`](deploy-migration-runbook.md) | 현 배포 아키텍처가 만들어진 경위·실측 함정 |
> | **이 문서** | 이 프로젝트에서 실제로 무엇을 어떤 순서로 하는가 |

---

## 0. 🔴 먼저 — 이 프로젝트는 배포 경로가 다르다

다른 프로젝트는 **우분투 + pm2 + `scripts/deploy.sh`** 로 blue/green 배포한다.
**home-m4-api 는 아니다.**

| | 다른 프로젝트 | **home-m4-api** |
|---|---|---|
| 운영 호스트 | 우분투 `125.177.194.26` | **맥 M4 `192.168.219.100`** |
| 운영 경로 | `/home/brownjeon/apps/<p>/current` | **`/Users/brownjeon/home-m4-api-run`** (NFS 와 독립된 git clone) |
| 프로세스 관리 | pm2 | **cron 워치독** (`~/ai-api-watchdog.sh`, `.deploy.lock` 으로 조율) |
| 배포 트리거 | `scripts/deploy.sh <p>` | **`git push`** → Gitea webhook → `deploy-home-m4-api.sh` |
| 결과 판정 | `RELEASE_RESULT` JSON | **webhook 로그의 `>>> OK sha=... port=8000`** |
| 롤백 | `--rollback` (릴리스 심볼릭 링크) | 배포 스크립트의 **자동 롤백** (이전 sha 로) |

```
맥(개발): 소스 편집 → 테스트 → 커밋
                              │
                    🔔 사용자 승인   ← 이 프로젝트 고유 게이트 (§2)
                              │
                         git push origin main
                              ▼
Gitea webhook → deploy-home-m4-api.sh → M4 의 ~/home-m4-api-run 갱신 → :8000 재기동
                              └─ 실패 → 이전 sha 로 자동 롤백
```

> ❌ **`scripts/deploy.sh home-m4-api` 는 존재하지 않는다.** 실행하지 않는다.
> 이 프로젝트에는 `deploy.yml` 도 두지 않았다 — 그 스키마는 우분투 pm2 전용이다.

---

## 1. 🔴 선결 조건

| # | 항목 | 확인 방법 |
|---|---|---|
| 1 | **사용자 승인** — push 가 곧 공유 인프라 배포다 | §2 |
| 2 | Tester 가 `verdict=PASS` 를 냈는가 | 인계 보고 |
| 3 | M4 에 접속 가능한가 | `ping -c 3 192.168.219.100` · `ssh -o BatchMode=yes brownjeon@192.168.219.100 'echo ok'` |
| 4 | 운영 포트가 **8000** 인가 (8001 아님) | `curl -fsS http://192.168.219.100:8000/health` |
| 5 | `requirements.txt` 변경이 포함됐는가 | 포함됐다면 **의존성 설치가 배포 중에 일어난다** — §5 의 함정 참고 |



### 왜 승인 게이트가 따로 있나

이 게이트웨이는 **공유 인프라**다. 아래가 전부 여기에 의존한다.

- VoiceVault — 전사 요약·템플릿 분석·Ask Q&A (`/v1/chat`, `/v1/kb/docs.voicevault/search`)
- StockInvest · TradingInvest — 분석 LLM 호출
- TheCareerMng · bjj-trainning — AI 기능

여기서 깨지면 **여러 서비스가 동시에 멈춘다.** 그래서 `git push` 는 사용자 승인 사항이다.
(프로젝트 `CLAUDE.md` 에도 "push 가 곧 공유 운영서버 자동배포라 사용자 승인 필요"로 적혀 있다)

---

## 2. 배포 전 — 승인 요청

```bash
cd /Volumes/homes/brownjeon/project/home-m4-api

# 무엇이 나가는지 먼저 보여준다
git log --oneline origin/main..HEAD
git status --short | head
git branch --show-current        # 기대: main
```

사용자에게 그대로 보여주고 승인을 받는다.

```
🔔 배포 승인 요청 — home-m4-api
이 프로젝트는 git push 가 곧 공유 운영 인프라(:8000) 배포입니다.
나갈 커밋:
  <위 출력 그대로>
영향 범위: VoiceVault · StockInvest · TradingInvest · TheCareerMng · bjj-trainning (AI 기능 전반)
승인하시면 push 합니다.
```

**승인 없이 push 하지 않는다.**

---

## 3. 배포 실행

```bash
git push origin main      # ← 이것이 배포다
```

그 외의 명령은 필요 없다. M4 에 ssh 해서 `uvicorn` 을 띄우거나 `pkill` 하지 않는다 —
**워치독과 경합해 좀비 프로세스가 누적된다**(2026-08-19 실측: 원본 워치독이 기존 프로세스를
죽이지 않고 무조건 새로 띄워 좀비가 쌓였다).

---

## 4. 결과 판정

이 프로젝트에는 `RELEASE_RESULT` JSON 이 없다. **아래 셋을 모두 확인해야 성공이다.**

```bash
# ① webhook 배포 로그 — 성공 표식은 이 한 줄이다
tail -20 /home/brownjeon/.local/webhook-deploy/logs/project_home-m4-api.log
#   기대: >>> OK sha=<이번 커밋 8자리> port=8000

# ② 헬스
curl -fsS http://192.168.219.100:8000/health

# ③ 심층 헬스 (Qdrant·모델)
curl -fsS http://192.168.219.100:8000/health/deep
```

- [ ] `>>> OK sha=` 의 sha 가 **이번 커밋과 일치**하는가
      — ⚠️ 이전 배포의 OK 줄을 보고 성공으로 오판하기 쉽다. sha 를 반드시 대조한다
- [ ] `/health` 200
- [ ] `/health/deep` 의 `qdrant_ok` 가 true

판정 매핑 (보고 시 `deploy_status` 에 그대로 쓴다):

| 상황 | `deploy_status` | 운영 상태 | 조치 |
|---|---|---|---|
| 위 셋 전부 통과 | `ok` | 새 sha | §5 로 |
| `>>> OK` 가 없다 (의존성·빌드 실패) | `build_failed` | **이전 sha 유지** | 로그 발췌 → developer |
| `>>> OK` 는 났는데 헬스 실패 | `health_failed` | 자동 롤백 확인 필요 | 로그 발췌 → developer |
| 롤백 후에도 `/health` 실패 | `rollback_unhealthy` | 🔴 **비정상** | 즉시 에스컬레이션. **재시도 금지** |

---

## 5. 배포 후 확인

```bash
# 프로세스가 정확히 1개인가 — 좀비 누적 확인
ssh brownjeon@192.168.219.100 'ps aux | grep -c "[u]vicorn app.main:app"'
```

- [ ] 🔴 **포트 8000 uvicorn 프로세스가 정확히 1개** — 여러 개면 좀비 누적이다. 즉시 보고
- [ ] 🔴 **포트 8001 에 아무것도 없는가** — 과거 죽은 launchd 가 8001 에 유령 프로세스를
      재생성한 이력이 있다(2026-08-19, `/Library/LaunchDaemons/com.miraclepenguin.ai-api.plist`).
      다시 나타나면 `sudo` 가 필요하므로 **사용자에게 요청**하고 `agent-vault/00-Context/OPS-QUEUE.md` 에 적는다
- [ ] `/v1/chat` 한 건이 정상 응답하는가
- [ ] KB/RAG 를 건드렸다면 `/v1/kb/<collection>/search` 가 정상 응답하는가
- [ ] 🔴 **소비 프로젝트 확인** — VoiceVault 나 StockInvest 의 AI 기능 한 건이 여전히 동작하는가

### ⚠️ 이 프로젝트에서 실제로 밟은 함정 — 의존성 핀

2026-08-19 배포가 **`requirements.txt` 때문에 실패**했다. 파일이 Python 3.14 용 사전빌드
wheel 이 없는 구버전을 핀 하고 있어 `pydantic-core` 의 Rust 빌드가 PyO3 3.14 미지원으로 깨졌다.
M4 에 실제로 설치된 동작 버전에 맞춰 `requirements.txt` 를 갱신(`e5d7d66`)한 뒤 성공했다.

**이것은 "환경 문제" 가 아니라 코드(핀)가 환경을 가정한 것이다.** 수정 후에는 Reviewer 부터 재순환한다.

---

## 6. 실패했을 때

### 자동 롤백

`deploy-home-m4-api.sh` 가 실패 시 이전 sha 로 자동 롤백한다. 그 이상의 수동 개입은
**사용자 지시가 있을 때만** 한다.

### 수동 복구 (사용자 지시가 있을 때만)

```bash
# ⚠️ 절대 8001 로 띄우지 말 것
ssh brownjeon@192.168.219.100 'cd /Users/brownjeon/home-m4-api-run && pkill -f "uvicorn app.main:app.*--port 8000"; sleep 2; nohup .venv/bin/python3.14 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1 >>~/ai-api-local-logs/stdout.log 2>>~/ai-api-local-logs/stderr.log < /dev/null & disown'
```

### 흔할 만한 실패와 원인

| 증상 | 원인 | 조치 |
|---|---|---|
| webhook 로그에 `>>> OK` 가 없다 | 의존성 설치 실패 (대개 `requirements.txt` 핀) | 로그 전문 → developer. §5 함정 참고 |
| `>>> OK` 는 났는데 `/health` 실패 | 기동 직후 예외 | `~/ai-api-local-logs/stderr.log` 확인 |
| `/health/deep` 의 `qdrant_ok=false` | Qdrant 컨테이너 문제 | `docker compose` 상태 확인 → 사용자 보고 |
| uvicorn 프로세스가 여러 개 | 워치독과 수동 기동이 경합 | 🔴 보고. 스스로 `pkill` 하지 않는다 |
| 8001 에 프로세스가 재생성됨 | 죽은 launchd (과거 이력) | `sudo` 필요 → 사용자에게 요청 |
| M4 에 접속 불가 | IP 재할당 이력 있음 (`.163` → `.100`) | `ping` 으로 확인 후 보고 |

---

## 7. 하지 말 것

- ❌ **사용자 승인 없는 `git push`** — push 가 곧 공유 운영 인프라 배포다
- ❌ `scripts/deploy.sh home-m4-api` 실행 — 이 프로젝트 배포 경로가 아니다
- ❌ M4 에 직접 ssh 해서 `uvicorn`·`pkill`·`nohup` 실행 (워치독과 경합 → 좀비 누적)
- ❌ 포트 **8001** 로 프로세스를 띄우는 모든 명령
- ❌ `launchctl`·`sudo` 동반 작업 — 사용자에게 요청하고 `agent-vault/00-Context/OPS-QUEUE.md` 에 적는다
- ❌ `requirements.txt`·`.env` 를 배포 편의를 위해 수정
- ❌ Tester PASS 없이 배포
- ❌ 실패를 "환경 문제"로 단정하고 같은 명령 재시도

---

## 8. 보고 형식

**실측치만 적고, 확인하지 않은 항목은 "미확인"이라고 그대로 적는다.**

```
[배포 — home-m4-api]
- 사용자 승인: 받음/못받음 (언제)
- 나간 커밋: (git log --oneline origin/main..HEAD 출력 그대로)
- webhook 로그 마지막 줄: (원문 그대로)
- >>> OK 의 sha 가 이번 커밋과 일치: 예/아니오
- /health:
- /health/deep (qdrant_ok):

[배포 후 확인]
- uvicorn 프로세스 수 (포트 8000): (정확히 1이어야 한다)
- 포트 8001 프로세스: 없음/있음
- /v1/chat 1건: 예/아니오
- 소비 프로젝트 확인: (무엇을 어디서 확인했는지)

[이상 징후]
- 로그의 ERROR·스택트레이스:
- 그 밖에 예상과 달랐던 것:
```

> ⚠️ VoiceVault 파일럿에서 QA 에이전트 3인이 테스트를 실행하지 않은 채 "PASS·결함 0건"을
> 보고했고 전부 사실이 아니었다. **돌리지 않은 것을 돌렸다고 적지 않는다.**

---

## 9. 부록 — 경로·값 표

| 용도 | 값 |
|---|---|
| 편집 대상(유일한 SSOT) | `/Volumes/homes/brownjeon/project/home-m4-api` (맥) |
| 운영 경로 | `/Users/brownjeon/home-m4-api-run` (M4, NFS 와 독립된 git clone) |
| 운영 호스트 | 맥 M4 `192.168.219.100` |
| 포트 | **8000** (8001 아님) |
| 헬스 | `GET /health` · `GET /health/deep` |
| 외부 도메인 | `https://compute.미라클펭귄.com` → `192.168.1.20:8000` |
| 저장소 / ref | Gitea `project_home-m4-api` / `main` |
| webhook 스크립트 | `/home/brownjeon/.local/webhook-deploy/deploy-home-m4-api.sh` |
| webhook 로그 | `/home/brownjeon/.local/webhook-deploy/logs/project_home-m4-api.log` |
| 워치독 | `~/ai-api-watchdog.sh` (cron, `.deploy.lock` 조율) |
| 앱 로그 | `~/ai-api-local-logs/{stdout,stderr}.log` (리포 `logs/` 아님) |
| Qdrant | `:6333` (docker compose, `restart: unless-stopped`) |
| 실행 주체 | [`../.claude/agents/deployer.md`](../.claude/agents/deployer.md) |
