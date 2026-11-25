# home-m4-api

**Mac M4 AI Hub** — Ollama + Qdrant 위에 얹은 인증·rate limit·KB(RAG)·표준 라우팅 레이어. 모든 홈서버 프로젝트(코인·주식 자동매매, n8n, 신규 프로젝트 등)가 공통으로 사용하는 AI API 서버.

---

## 빠른 그림

```
client (X-API-Key 헤더)
   │ http://192.168.219.100:8000  ← 내부망 (PM2 서비스)
   │ https://api.미라클펭귄.com    ← 외부 (Authelia + nginx)
   ▼
FastAPI :8000  ── 인증 / 분당·일별 rate limit / 호출 로깅
   ├─ Ollama :11434         (LLM 추론·임베딩)
   ├─ Redis :6379            (API key + rate limit + 캐시 + KB 메타 + RDB persist)
   ├─ Qdrant :6333/:6334     (KB 벡터 DB — native 1.12.4, brownjeon 시스템 LaunchDaemon)
   └─ (Celery worker — 미도입, 5분+ 작업 생기면 추가)
```

## API 표면

| Method | Path | 설명 |
|---|---|---|
| GET | `/` | 서비스 메타 |
| GET | `/health` | liveness (인증 X) |
| GET | `/health/deep` | Ollama/Redis 연결 검사 |
| GET | `/v1/models` | 설치된 모델 목록 |
| POST | `/v1/chat` | multi-turn chat. `kb_collections` 지정 시 KB 자동 주입 (Phase 3) |
| POST | `/v1/generate` | 단발 generate |
| POST | `/v1/embed` | 임베딩 |
| POST | `/v1/analyze/trading-signal` | 시그널 평가(JSON 강제). `kb_collections` 지정 시 KB 자동 주입 |
| POST | `/v1/analyze/news-sentiment` | 뉴스 감성. `kb_collections` 지정 시 KB 자동 주입 |
| POST | `/v1/kb/collections` | KB 컬렉션 생성 (X-Admin-Token, 모델 영구 고정) |
| GET | `/v1/kb/collections` | 컬렉션 목록 |
| DELETE | `/v1/kb/collections/{name}` | 컬렉션 삭제 (X-Admin-Token) |
| POST | `/v1/kb/{collection}/upsert` | 항목 적재 (text → 임베딩 → Qdrant) |
| POST | `/v1/kb/{collection}/search` | 의미 검색 top-k |
| DELETE | `/v1/kb/{collection}/items/{id}` | 항목 삭제 |
| GET | `/v1/kb/{collection}/stats` | 컬렉션 통계 |
| POST | `/admin/keys` | API key 발급 (X-Admin-Token), `allowed_collections` scope 부여 가능 |
| GET | `/admin/keys` | API key 목록 |
| DELETE | `/admin/keys/{key}` | 비활성화 |
| GET | `/admin/usage/{key}` | 오늘 호출 수 |
| GET | `/observe/keys` | 키 목록(읽기 전용, **X-Observer-Token**) — `key_id`·project·created_at·disabled·rpm·rpd·`allowed_collections` 개수(`"all"`=전체). 키 원문·미리보기·컬렉션 이름 없음 |
| GET | `/observe/usage?days=N` | 날짜 × key_id × 라우트 템플릿 × 상태 등급별 횟수·평균/최대 지연 + 키별 일 호출 수(`usage:*`). N=1~90, 기본 7, 범위 밖 422 (X-Observer-Token) |
| GET | `/observe/summary` | 오늘·최근 7일 총 호출·등급별 수·오류율·429 수·키별 상위 5 라우트 (X-Observer-Token) |

**OCR 전용 진입점** (task-013 — `python -m app.ocr_server`, **TLS :8300**. `:8000` 에는 없다. 상세 `docs/local-llm.md §12`)

프로젝트별 키 발급, 인증서 배치, 서버 호출 예제와 연결 검증은 [M4 OCR API 공통 연동 가이드](docs/ocr-integration-guide.md)를 참고한다.

| Method | Path | 설명 |
|---|---|---|
| POST | `/v1/ocr/image` | 이미지 1장(원 바이트, `Content-Length`·`X-Request-Id` 필수) → Apple Vision 줄별 `text`·`confidence`·`box`. X-API-Key + 출발 주소 허용 목록. 모든 응답 `Cache-Control: no-store` |
| GET | `/health` | liveness (인증 X) |
| GET | `/health/deep` | Redis + `ocr:{helper_present, helper_version, helper_sha256_ok}` (Vision 실행 없음) |
| POST | `/admin/ocr/self-test` | 합성 이미지로 실제 Vision 확인 (X-Admin-Token) — 일치 여부·개수만 |

---

## LLM 호출 타임아웃과 에러 응답 규약 (task-002, 2026-08-28)

> 클라이언트(StockInvest·BJJ·VoiceVault·TradingInvest 등)가 반드시 읽어야 하는 절.
> **이전에 `500 Internal Server Error` 로 오던 게이트웨이 타임아웃이 이제 `504` 로 온다.**

### 1) 왜 바뀌었나

Ollama 호출 read 타임아웃이 전 연산 공통 **300초 단일값**이었다. 이 값이 두 방향으로 틀렸다.

- **너무 짧았다** — VoiceVault 가 35분 강의 전사(프롬프트 20,896자)를 분석에 넣자 220.9초에 성공한 적도, ~290초에 `httpx.ReadTimeout` 으로 끊긴 적도 있었다. M4 로그 전수집계상 `httpx.ReadTimeout` **16건이 전부 `/v1/chat`** 이었다.
- **너무 길었다** — `/api/tags`(모델 목록) 같은 메타데이터 조회까지 같은 300초를 썼다. Ollama 가 먹통이면 `/health/deep` 과 `/v1/models` 가 300초 매달려 장애 관측이 무력화된다.
- 게다가 예외를 아무도 잡지 않아 클라이언트에는 **`500` 으로만** 도달했다. 게이트웨이 타임아웃인지 모델 오류인지 인증 문제인지 구분할 수 없었다.

### 2) 타임아웃 계층 (연산별)

`connect` / `write` / `pool` 은 전 연산 공통 **10초 코드 상수**다 (LAN 내 Ollama 로의 연결·바디전송·풀획득은 연산과 무관하게 수 ms). **`read` 만** 연산별로 다르다.

| 연산 | env | 기본값 | 근거 |
|---|---|---|---|
| `/api/tags` (모델 목록) | `OLLAMA_READ_TIMEOUT_TAGS` | **15초** | 메타데이터 조회. 오래 걸린다 = Ollama 먹통이므로 빨리 실패해야 `/health/deep`·cron 워치독이 장애를 관측한다 |
| `/api/embeddings` | `OLLAMA_READ_TIMEOUT_EMBED` | **60초** | 실 부하는 짧지만 bge-m3(1.2GB) 콜드 로드가 꼬리. ReadTimeout 이력 0건 |
| `/api/chat`, `/api/generate` | `OLLAMA_READ_TIMEOUT_CHAT` | **600초** | 실측 최대 성공 220.9초(20.9k자)의 2.7배. 30k자 추정 297초의 2.0배. 동일 프롬프트 6배 변동(13.8~80.8초) 흡수 |
| `/api/delete` (유지보수) | `OLLAMA_READ_TIMEOUT_ADMIN` | **30초** | 42GB 급 blob unlink 가 튈 수 있다 |
| 클라이언트 헤더 상한 | `LLM_READ_TIMEOUT_MAX` | **900초** | 클라이언트가 무한 예산으로 공유서버 슬롯을 점유하지 못하게 하는 안전장치 |
| Qdrant(KB) REST | `QDRANT_TIMEOUT` | **30초** | 미지정 시 qdrant-client 는 httpx 기본 **5초**(connect/read/write/pool 전부)를 쓴다. upsert 는 최대 200 point × 1024차원을 한 번에 밀어넣는다 |

> **공유 서버 부하는 늘지 않는다.** uvicorn 은 `--workers 1` 단일 asyncio 루프라 긴 대기가 `await` 로 양보되고, Ollama 러너가 `-np 1` 이라 생성은 업스트림에서 이미 직렬화된다. 타임아웃을 늘려도 "이미 대기 비용을 다 치른 요청이 답을 받느냐 500 을 받느냐"만 달라진다.

### 3) 요청별 예산 — `X-LLM-Read-Timeout` 헤더

```bash
curl -X POST http://192.168.219.100:8000/v1/chat \
  -H "X-API-Key: ${API_KEY}" \
  -H "X-LLM-Read-Timeout: 900" \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"..."}]}'
```

| 규칙 | 동작 |
|---|---|
| **헤더 미전송** | 서버 기본값 사용. **기존 클라이언트는 요청을 한 글자도 안 바꿔도 된다** |
| 적용 범위 | **chat / generate 계열만** (`/v1/chat`, `/v1/generate`, `/v1/analyze/*`, `/v1/market-context`). `/v1/embed`·`/v1/models` 는 무시 — 클라이언트가 헬스체크 경로를 900초로 늘릴 수 있으면 위 §2 가 닫은 구멍이 다시 열린다 |
| 범위 밖 값 | `[1, LLM_READ_TIMEOUT_MAX]` 로 **clamp** + 서버 WARNING 로그. 요청은 정상 진행 |
| 파싱 불가 (`abc`, 빈 값, `10s`, `nan`, `inf`) | **400 `invalid_read_timeout`**. 조용히 기본값으로 폴백하면 클라이언트는 자기 예산이 걸린 줄 알고 "원인 모를 타임아웃"을 다시 겪는다 |

### 4) 에러 응답 규약

바디는 FastAPI 관례(`{"detail": ...}`)를 유지하고 `detail` 안에 판별 구조를 넣는다.

```json
{"detail": {"error": "upstream_timeout", "message": "...", "timeout_seconds": 600.0, "endpoint": "/api/chat"}}
```

| 상황 | 상태 | `detail.error` | 추가 필드 |
|---|---|---|---|
| 게이트웨이가 Ollama 응답을 기다리다 초과 | **504** | `upstream_timeout` | `timeout_seconds` = 실제 적용된 read 값 |
| Ollama 에 도달조차 못 함 (재기동 중 등) | **503** | `upstream_unavailable` | — |
| 게이트웨이 커넥션 풀 포화 | **503** | `gateway_saturated` | — |
| Ollama 가 에러 응답 (모델 미설치 404 등) | **502** | `upstream_error` | `upstream_status` |
| 그 외 전송 실패 (연결 끊김·프로토콜 오류) | **502** | `upstream_request_failed` | — |
| `X-LLM-Read-Timeout` 헤더 파싱 실패 | **400** | `invalid_read_timeout` | `header` |

- **`detail.error` 는 클라이언트가 문자열 매칭할 안정적 식별자다.** 값이 바뀌면 클라이언트도 함께 갱신해야 한다.
- 바디에 **트레이스백·내부 호스트 URL·업스트림 응답 본문을 담지 않는다.** `endpoint` 는 업스트림 **경로만**(`/api/chat`) — host·port·query 제외. 업스트림 본문은 서버 로그에만 200자 잘라 남긴다.

### 5) ⚠️ 클라이언트 마이그레이션 노트

| 라우트 | 이전 | 이후 |
|---|---|---|
| `/v1/chat`, `/v1/generate`, `/v1/analyze/*` | 타임아웃이 **500** | **504** `upstream_timeout` |
| `/v1/market-context` | 타임아웃이 **502** (`"Ollama error: ..."`, 내부 URL 유출) | **504** `upstream_timeout` |

**500(또는 502) 을 코드·문자열로 분기하던 클라이언트가 있으면 갱신이 필요하다.**
VoiceVault 처럼 20k자 이상 프롬프트를 정기적으로 보낸다면 기본 600초로 대부분 커버되지만,
30k자 이상이면 `X-LLM-Read-Timeout: 900` 을 붙여라.

---

## M4 설치 절차 (1회 셋업)

아래 운영 안내는 현재 M4의 배치 기준이다. 새 장비용 자동 설치 절차로 확정된 명령은 아니며, Qdrant의 실제 경로·설치물은 §1.5와 task-010 기록을 따른다.

### 1) 사전 패키지

```bash
# Homebrew 패키지
brew install python@3.12 redis pyenv

# 운영 M4 Redis: task-010에서 brownjeon 시스템 LaunchDaemon으로 전환(RDB 유지)
/bin/launchctl print system/com.miraclepenguin.redis
/opt/homebrew/opt/redis/bin/redis-cli ping   # → PONG
# 새 설치/복구는 docs/plans/task-010-redis-launchdaemon.md 참고

# Ollama 임베딩 모델 (KB 사용 시 필수)
ollama pull nomic-embed-text
```

### 1.5) Qdrant (KB 벡터 DB) — 현재 M4 native 운영

2026-11-18에 기존 v1.12.4 데이터를 보존하며 native 시스템 LaunchDaemon으로 전환했다. `system/com.miraclepenguin.qdrant`가 **brownjeon**으로 실행하며 HTTP/gRPC는 `127.0.0.1:6333/6334`다. 시스템 plist는 root:wheel 0644, soft/hard nofile은 각각 65536이다.

| 용도 | 현재 M4 경로 |
|---|---|
| 실행 파일 | `~/services/qdrant-native/bin/qdrant-1.12.4` |
| config | `~/services/qdrant-native/config/production.yaml` |
| 데이터 | `~/services/qdrant-native/data/production-20261118` |
| snapshot·로그 | `~/services/qdrant-native/snapshots/`, `~/services/qdrant-native/logs/` |

```bash
# 읽기 전용 상태 확인
/bin/launchctl print system/com.miraclepenguin.qdrant
/usr/bin/curl --fail --silent --show-error http://127.0.0.1:6333/readyz
```

등록된 job의 재기동은 KB 중단 영향을 사전 고지한 뒤 **사용자가 직접 sudo를 입력**한다. job이 미등록이면 자동 bootstrap·compose 기동으로 대체하지 않고 설치물과 상태를 확인한다.

```bash
/usr/bin/sudo /bin/launchctl kickstart -k system/com.miraclepenguin.qdrant
```

06:41 KST 기동 후 13 collections·14,109 points/green, deep 세 항목 true, 기존 API 키 인증·실제 KB 검색을 확인했고 독립 읽기 전용 QA도 통과했다. 이 수치는 당시 관찰값이다.

2026-11-18 **07:02:11 KST 계획 authrestart 1회 후**, 07:03~07:05 관측에서 console=root·GUI501 세션 없음 상태로 Ollama·Redis·Qdrant의 실행과 API 인증·실제 KB 검색·임베딩·생성을 확인했다. 독립 QA도 통과했다. 로그인 부재 판단은 해당 관측 구간에 한정하며, 정전 후 FileVault 수동 해제 한계는 남는다. [재부팅 후 실검증 근거](docs/verification/task-010/headless-reboot-20261118.md).

Ollama·Redis도 brownjeon 시스템 daemon이며, FastAPI `:8000`은 계속 로컬 clone+cron 워치독으로 운영한다(§6).

기존 Colima는 stopped, old container는 stopped/restart=no, old GUI launcher는 disabled·미등록 상태다. `docker-compose.yml`은 **legacy 복구 자료**로만 보존한다. 현재 native와 포트가 겹치므로 임의 `docker compose up/restart`를 실행하지 않는다. 기존 VM·container·`~/services/qdrant_storage`·보호 이전 자료는 **최소 2026-12-02 06:43:44 KST까지 보존하며, 이후에도 삭제는 별도 승인**이다. [이전·복구 경계](docs/plans/task-010-qdrant-native-launchdaemon.md)와 [실행 이력](agent-vault/10-Flow/tasks/task-010-m4-service-launchdaemon-migration.md)을 참조한다.

### 2) 저장소 clone

```bash
mkdir -p ~/services && cd ~/services

# Gitea 토큰 + NAS 직접 IP (Authelia 우회)
GITEA_TOKEN=<토큰>
git clone "http://brownjeon:${GITEA_TOKEN}@192.168.219.154:3000/brownjeon/project_home-m4-api.git" home-m4-api
cd home-m4-api
```

### 3) Python venv + 의존성

```bash
python3.14 -m venv .venv   # M4 실측 기준 (Homebrew python@3.14)
source .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
```

### 4) `.env` 작성

```bash
cp .env.example .env
# 핵심 — ADMIN_TOKEN 발급
echo "ADMIN_TOKEN=$(openssl rand -hex 32)" >> .env
nano .env   # 필요 시 모델/포트 조정
chmod 600 .env
```

### 5) 수동 기동 검증

```bash
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000

# 다른 터미널 또는 Linux DMZ 에서
curl http://192.168.219.100:8000/health
curl http://192.168.219.100:8000/v1/models
curl http://192.168.219.100:8000/health/deep
```

### 6) 운영 배포 — 독립 git clone + cron 워치독 + git push 자동배포

launchd(LaunchAgent/LaunchDaemon)는 더 이상 이 서비스를 관리하지 않는다. macOS에서 **세션 없는 백그라운드 프로세스(launchd·cron 모두)는 이 저장소가 있는 NFS 마운트에 읽기·쓰기 모두 EPERM**이 나는 제약이 있어(2026-08-09~10 다운타임 복구, agent-vault T-014), 실제 서비스는 **NFS와 무관한 로컬 디스크의 독립 git clone**에서 돈다.

```bash
# 최초 1회 셋업 — 이 저장소(NFS)와는 별개로, 같은 원격을 추적하는 로컬 clone을 만든다
mkdir -p ~/home-m4-api-run && cd ~/home-m4-api-run
git init -q
git remote add origin http://192.168.219.154:3000/brownjeon/project_home-m4-api.git
git fetch origin && git checkout -f -B main origin/main

python3.14 -m venv .venv   # M4 실측 기준 (Homebrew python@3.14)
.venv/bin/pip install -U pip && .venv/bin/pip install -r requirements.txt

ln -s ~/services/home-m4-api/.env .env   # ADMIN_TOKEN 등 — 이 clone에는 git으로 안 들어옴
mkdir -p logs data/trainset data/jobs
```

> 🔑 **운영 `.env` 의 실체 위치 (2026-08-28 실측·문서화)**
> `~/home-m4-api-run/.env` 는 파일이 아니라 **심볼릭 링크**이고, 가리키는 실체는
> **`/Users/brownjeon/services/home-m4-api/.env`** 다. 즉 두 경로가 같은 `.env` 하나를 공유한다.
> - 조사 시 "`~/services/...` 의 ADMIN_TOKEN 으로 API 가 통하는데 traceback 은 `~/home-m4-api-run/.venv`" 라는
>   모순처럼 보이는 관측은 이 링크 때문이며, **배포 경로 드리프트가 아니다.**
> - `~/services/home-m4-api` 자체는 task-001(2026-08-19) 이전 커밋에 멈춘 **비구동 사본**이다.
>   정리하고 싶어도 **그냥 지우면 운영 `.env` 실체가 사라져 게이트웨이가 죽는다.**
>   치우려면 `.env` 를 run 디렉토리로 먼저 옮기고 링크를 끊어야 한다(사용자 승인 사항).
> - `.env` 는 git 에 없다. **새 환경변수는 `git push` 자동배포로 전달되지 않는다** —
>   운영자가 `~/services/home-m4-api/.env` 를 직접 편집해야 한다(미편집 시 `app/config.py` 기본값 적용).

이후 정상 운영 흐름:
- **git push → 자동 배포**: Gitea(`project_home-m4-api`) push 이벤트가 `webhook-deploy`(Linux DMZ 상시 구동 PM2 프로세스)로 전달되면, 이 로컬 clone에서 `git reset --hard origin/main` → `pip install` → uvicorn 재기동 → `/health` 확인까지 자동 수행된다. 실패 시 직전 커밋으로 1회 자동 롤백.
- **cron 워치독**(`~/ai-api-watchdog.sh`, `scripts/ai-api-watchdog.sh`로 이 저장소에도 버전관리됨, crontab `* * * * *`)이 별도로 매분 `/health`를 확인해 죽어 있으면 재기동 — 배포 스크립트와는 `.deploy.lock`(macOS에 `flock`이 없으면 `mkdir` 기반 락으로 대체)으로 조율해 동시 재기동 레이스를 막는다.

수동 확인·재기동이 필요하면:
```bash
# 실제 로그 위치는 리포 안 logs/ 가 아니라 ~/ai-api-local-logs/ 다 (watchdog·deploy 스크립트가 여기에 기록).
tail -f ~/ai-api-local-logs/stderr.log
ps aux | grep "uvicorn app.main:app"   # 정확히 1개만 떠 있어야 정상
```

### 7) 읽기 전용 관측 토큰·요청 계량 (task-006)

조회 전용 대시보드(TheAdmin)가 **관리자 토큰 없이** 사용량을 읽게 하는 경로다. 관측 토큰은 `/observe/*` 만 열고,
`/admin/*`·KB 생성·삭제·dataset·news 등 쓰기·관리 경로에는 쓸 수 없다. 관리자 토큰으로도 `/observe/*` 는 열리지 않는다.

**설정 (운영자 직접 — `.env` 는 git push 로 전달되지 않는다)**
```bash
# M4 에서. 실체 파일은 ~/services/home-m4-api/.env (~/home-m4-api-run/.env 는 그 링크, §6 참조)
openssl rand -hex 32                      # ADMIN_TOKEN 과 다른 새 값, 최소 32자(이 명령은 64자)
# .env 에 한 줄 추가:  OBSERVER_TOKEN=<위에서_만든_값>
# 이후 uvicorn 재기동(설정은 기동 때 읽는다) — 재기동 방법은 §6·트러블슈팅 표
curl -s http://192.168.219.100:8000/observe/summary -H "X-Observer-Token: <OBSERVER_TOKEN>"
```
- 미설정이면 `/observe/*` 는 **503** (`OBSERVER_TOKEN not configured`), 기존 기능 영향 없음.
  **최소 32자** — 짧으면 503(`too short`). 무효 토큰 시도는 분당 상한을 소진하지 않으므로(정상 수집기 잠금 방지) 길이로 대입을 막는다.
  `ADMIN_TOKEN` 과 같은 값이면 503(`must differ`) — 권한을 섞지 않는다.
- 헤더 없음 401 · 틀림 403 · 관측 토큰 요청 **분당 60회** 초과 429(`Retry-After`) · `/observe/*` 응답은 성공·오류(401·403·422·429·503) 모두 `Cache-Control: no-store`.

**계량** — 배포 즉시 모든 요청을 집계한다(설정 불필요, 요청당 Redis 파이프라인 1회, 응답 후 기록).

| Redis 키 | 형태 | 내용 |
|---|---|---|
| `metr:<YYYY-MM-DD>` | hash | `<key_id>\|<METHOD> <라우트 템플릿>\|<등급>` → 횟수, 같은 필드 + `\|ms` → 지연 합(ms) |
| `metr:max:<YYYY-MM-DD>` | zset | 같은 필드 → 최대 지연(ms). `ZADD GT` 로 원자 갱신 — **Redis ≥ 6.2 필요**. 6.2 미만이면(같은 파이프라인의 다른 명령은 성공하고 ZADD 만 문법 오류로 거부될 때만 판정) 그 날은 max 만 건너뛰고(`max_ms` 0.0, 로그 `metering_max_disabled` 1줄) 횟수·합은 정상 기록 |

- 날짜 UTC, TTL 90일(기존 `usage:*` 와 같음). 등급 `2xx`·`3xx`·`4xx`·`5xx`, **429 는 `4xx` 와 따로**.
- `key_id` = `sha256(키)` hex 앞 12자(유효 키만), 관측 토큰 요청은 `observer`, 그 외(무효 키·`/health`·관리자 경로) `-`.
  새로 발급하는 키는 `apikey:<key>` 해시에 `key_id` 필드도 저장한다(기존 키는 조회 때 계산).
- 라우트는 **템플릿**(`/v1/kb/{collection}/search`)만 남긴다. 실제 컬렉션·파일 이름, 요청 본문·쿼리·헤더 값은 기록하지 않는다.
  매칭 안 된 경로는 `(unmatched)`, 표준 외 메서드는 `OTHER`.
- **지연 = 응답 시작(헤더 전송)까지.** 스트리밍·파일 다운로드의 본문 전송 시간은 넣지 않는다.
- `summary` 의 `error_rate` = 5xx/전체, `client_error_rate` = 4xx(429 제외)/전체, 429 는 `rate_limited_429` 로 따로.
- `usage` 의 `calls_by_key` 는 기존 `usage:<key>:<day>`(인증 통과 호출 수, 429 제외) 를 key_id 로 묶은 값이다 — `routes` 합계와 다를 수 있다.
- Redis 장애·지연(1초 초과) 시 계량만 건너뛰고 원 요청은 그대로 응답한다. 로그는 `metering_write_failed error=… suppressed=… dropped=…` 1분에 한 줄.
- 자원 상한: 동시 계량 쓰기 **32개**까지(넘으면 그 요청은 계량 생략), 쓰기 **연속 3회 실패 시 10초간** 쓰기 시도 중단(회로 차단기, 이후 자동 재시도·성공 시 복귀).
  Redis 가 멈춰도 연결·fd 가 요청 수만큼 쌓여 `/health`(워치독 판정) 가 실패하지 않게 하는 장치다. 차단기는 연결·타임아웃 실패만 센다(Redis 가 명령을 거부한 오류는 세지 않음).
  생략한 건수는 로그 `dropped=` — 실패가 없어도 생략이 있으면 `metering_dropped dropped=N` 1분 1줄.
- **기동 직후 첫 동시 폭주에서는 일부 계량이 건너뛰어질 수 있다**(Redis 연결을 새로 맺는 동안 동시 32 상한 초과). 이때 `/observe` 의 라우트 합계가 `usage:*`(`calls_by_key`) 보다 작게 보이며, 건너뛴 수는 `metering_dropped` 로그에만 남는다.

---

## 새 프로젝트에 API 키 발급하기

관리자가 한 번만 실행:

```bash
# Linux DMZ 또는 M4에서
ADMIN_TOKEN=<.env에서_복사>

# 전체 컬렉션 접근 (default, 하위호환)
curl -sX POST http://192.168.219.100:8000/admin/keys \
  -H "X-Admin-Token: ${ADMIN_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"project": "tradinginvest"}'

# 컬렉션 scope 제한 (B-7 Phase 1.5 권장 — 사고 시 KB 오염 방지)
# 예: n8n 키는 news.* 만 write
curl -sX POST http://192.168.219.100:8000/admin/keys \
  -H "X-Admin-Token: ${ADMIN_TOKEN}" \
  -H "Content-Type: application/json" \
  -d '{"project":"n8n","rpm":120,"rpd":50000,"allowed_collections":["news.*"]}'

# 매칭 규칙: "*"=전체, "news.*"=prefix, "signals.tradinginvest"=exact
```

응답:
```json
{
  "key": "mk_aBcD...",
  "project": "tradinginvest",
  "rpm": 60,
  "rpd": 10000,
  "created_at": "2026-04-26T..."
}
```

이 평문 `key` 값은 **이때만 노출**됩니다. 즉시 프로젝트의 `.env`에 저장:

```env
AI_API_BASE=http://192.168.219.100:8000
AI_API_KEY=mk_aBcD...
```

---

## 클라이언트 사용 예 (TypeScript / Next.js)

`src/lib/ai-client.ts` (각 프로젝트에 복사):

```typescript
const BASE = process.env.AI_API_BASE!;
const KEY  = process.env.AI_API_KEY!;

async function call<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-API-Key": KEY,
    },
    body: JSON.stringify(body),
    cache: "no-store",
  });
  if (!r.ok) throw new Error(`AI API ${r.status}: ${await r.text()}`);
  return r.json() as Promise<T>;
}

export const ai = {
  chat: (
    messages: { role: "system" | "user" | "assistant"; content: string }[],
    model?: string,
    kbCollections?: string[],
    kbTopK?: number,
  ) =>
    call<{
      message: { content: string };
      eval_count: number;
      total_duration_ms: number;
      kb_used: { collection: string; hit_count: number; error?: string }[];
    }>("/v1/chat", { messages, model, kb_collections: kbCollections, kb_top_k: kbTopK }),

  analyzeSignal: (input: {
    symbol: string; side: string; strategy: string;
    price: string; indicators: string; context?: string; model?: string;
  }) => call<{ decision: { decision: string; confidence: number; reasoning: string; warnings: string[] } }>(
    "/v1/analyze/trading-signal", input,
  ),

  analyzeNews: (input: { title: string; body: string; source?: string; model?: string }) =>
    call<{ result: { sentiment: string; score: number; key_points: string[] } }>(
      "/v1/analyze/news-sentiment", input,
    ),
};
```

---

## 운영 메모

- **Ollama 기동(2026-11-18)**: `system/com.miraclepenguin.ollama` LaunchDaemon 하나가 brownjeon으로 앱 내장0.40.6을 실행한다. `OLLAMA_HOST=0.0.0.0:11434`, 기존 로컬 모델 경로를 유지한다. 상태는 `/bin/launchctl print system/com.miraclepenguin.ollama`로 확인한다. 등록된 job 재기동은 영향 고지 후 사용자가 `/usr/bin/sudo /bin/launchctl kickstart -k system/com.miraclepenguin.ollama`를 직접 실행한다. 앱·터미널의 별도 `serve`나 `brew services start ollama`로 중복 서버를 만들지 않는다. [Ollama 전환 당시 확인](docs/verification/task-010/ollama-launchdaemon-20261118.md); 재부팅 후 무GUI 실행·기능 결과는 §1.5의 실검증 근거를 따른다.

- **Redis 기동(2026-11-18)**: `system/com.miraclepenguin.redis`가 brownjeon으로 기존8.6.2·config·RDB·loopback6379를 유지한다. `brew services start redis`로 사용자 agent를 다시 만들지 않는다. 상태는 `/bin/launchctl print system/com.miraclepenguin.redis`로 확인하고 등록 job 재기동은 영향 고지 후 사용자 직접 `/usr/bin/sudo /bin/launchctl kickstart -k system/com.miraclepenguin.redis`로 한다. [전환·기존 키 검증](docs/verification/task-010/redis-launchdaemon-20261118.md).
- **Qdrant 기동·백업(2026-11-18)**: native 1.12.4 시스템 daemon과 로컬 경로는 §1.5를 따른다. 백업 runtime은 `~/services/qdrant-native/backup_qdrant.sh`, snapshot은 같은 루트의 `snapshots`다. 06:43:44~51 KST 수동 실행은 exit0·13개 성공·실패/정리 삭제 0건이었다. 이후 **brownjeon daily cron을 매일 04:00 KST로 등록**했고, 07:21~07:21:08에 같은 명령의 임시 시각 cron 호출로 13개 성공·실패/정리 삭제 0건을 확인했다. 정규 04시 첫 실행은 **2026-11-19 04:00 KST 예정**이다. 결과는 `logs/qdrant-backup.log`, cron stdout/stderr는 `logs/qdrant-backup-cron.log`(각 0600)에 남는다. [§9.6.1 등록·검증·보존 조건](docs/local-llm.md). 07:47:59 KST에는 자동 생성 snapshot 13개의 1회 격리 복원에서 해당 13컬렉션의 전체 논리 데이터·schema/count와 저장 벡터 39질의의 exact top5 검색 동등성을 확인했다([검증 범위](docs/verification/task-012/qdrant-backup-restore-20261118.md)).
- **API key 영속**: Redis RDB(`/opt/homebrew/var/db/redis/dump.rdb`) — 기본 활성. M4 재부팅 시 키 보존
- **Rate limit**: 분당 + 일별 (env로 default 설정, key 발급 시 override). 초과 시 429 + `Retry-After` 헤더
- **호출 로깅**: `usage:<key>:<day>` 카운터(90일 보관) + 라우트·등급·지연 계량 `metr:*`(90일, §6-7). 조회는 `/observe/*`(X-Observer-Token). 별도 access log 필요하면 uvicorn `--access-log` 활용
- **모델 선택**: 기본 `llama3` (8B, 빠름). 복잡한 추론은 요청 시 `model: "llama3.3"` 명시
- **외부 노출**: nginx `api.미라클펭귄.com`은 Authelia + Authelia 통과 시에만 호출 가능. 내부 PM2 서비스는 `192.168.219.100:8000` 직접 사용 (Authelia 우회)

## 트러블슈팅

| 증상 | 원인 | 해결 |
|---|---|---|
| `503 OBSERVER_TOKEN not configured` | `.env` 의 `OBSERVER_TOKEN` 누락(관측 경로만 영향) | §6-7 대로 `.env` 에 추가 후 재기동 |
| `503 ADMIN_TOKEN not configured` | `.env`의 `ADMIN_TOKEN` 누락 | `~/home-m4-api-run/.env` 수정 + `pkill -f "uvicorn app.main:app"` 후 워치독이 1분 내 자동 재기동(또는 README §6 재기동 커맨드 수동 실행) |
| `502 LLM returned non-JSON` | LLM이 JSON 외 텍스트 동반 출력 | 프롬프트 `temperature` 낮추기, system 프롬프트에 "JSON 외 텍스트 금지" 강조 |
| `429 rate limit exceeded` | 분당/일별 한도 초과 | admin endpoint로 키의 `rpm/rpd` 조정 후 재발급 |
| Ollama 연결 실패 | system daemon 상태·포트·로그 확인 필요 | 위 운영 메모의 `launchctl print`로 조회한 뒤 등록 job만 사용자 직접 sudo 재기동. job 미등록이면 task-010 설치물/상태부터 확인 |

---

## 변경 이력

| 날짜 | 변경 |
|---|---|
| 2026-04-26 | 초기 골격 — chat/embed/analyze/admin 라우트 + Redis 인증·rate limit |
| 2026-04-26 | B-2 응답 캐시(`app/cache.py`, embed 적용), B-3 테스트 인프라(25건) |
| 2026-04-26 | B-7 KB/RAG Phase 1 — Qdrant + nomic-embed-text + `/v1/kb/*` 라우트 (37건 통과). docker-compose.yml 자동 기동 |
| 2026-04-26 | B-7 한국어 KB 모델 교체 — default `nomic-embed-text` → `bge-m3` (한국어 검색 collapse 해결, 1024차원) |
| 2026-04-26 | B-7 Phase 2 — `/v1/analyze/*` 에 `kb_collections` 자동 주입 (41건 통과) |
| 2026-04-26 | B-8 Notion → KB 파이프라인 — news.macro/us_market/kr_market 컬렉션 + n8n 워크플로우 가이드 ([docs/n8n-pipelines.md](docs/n8n-pipelines.md)) + 시드 3종 (42건 통과) |
| 2026-04-27 | B-7 Phase 1.5 권한 분리 — 키별 `allowed_collections` scope (`*`/`prefix.*`/exact). KB 라우트·analyze 자동 주입 모두 scope 검증. 컬렉션 목록 노출도 scope 필터. 회귀 테스트 8건 추가 (86건 통과) |
| 2026-04-27 | B-7 Phase 1.6 검색 metadata filter — `/v1/kb/{coll}/search` + analyze `kb_filter` 에 exact/any-of/range 지원. 날짜는 DatetimeRange 자동 감지. 회귀 8건 추가 (95건 통과) |
| 2026-04-27 | Dataset 업로드 보강 (Phase 2.1) — 크기 상한·content-type 화이트리스트·JSONL parse 검증·atomic write + GET/DELETE 라우트. 회귀 13건 추가 (108건 통과) |
| 2026-04-27 | D 옵션 — prompt-engineer 첫 작업: `app/prompts/{trading_signal,news_sentiment}.py` 에 `output_schema` (JSON Schema draft-7) 추가 + `tests/test_prompts/` 39건 회귀 (147건 통과). SYSTEM 프롬프트 와 schema 동기화 검증 |
| 2026-04-27 | Qdrant snapshot 자동 백업 — `scripts/backup_qdrant.sh` (cron 매일 04:00, 14일 보관). 복원·환경변수 가이드는 `docs/local-llm.md §9.6.1` |
| 2026-04-27 | Phase 3 /v1/chat RAG 주입 — `kb_collections`/`kb_top_k` 요청 필드 + `kb_used` 응답 필드 추가. 자동 augment 환경변수(`CHAT_KB_AUTO_AUGMENT` 등) 도입. 테스트 59→68건 |
| 2026-08-18 | 배포 아키텍처 전환 — launchd 폐기, `~/home-m4-api-run`(NFS와 독립된 로컬 git clone)에서 `git push` 자동배포(`webhook-deploy` + 실패 시 자동 롤백) + cron 워치독을 `.deploy.lock`으로 조율. 3주 무중단 감지 없이 서비스가 죽어있던 사고(agent-vault T-014) 재발 방지. 포트는 8000으로 통일 유지 |
