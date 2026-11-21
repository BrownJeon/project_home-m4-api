# 로컬 LLM 운영·구현 가이드 (Ollama on Mac mini M4)

> **본 문서는 home-m4-api 프로젝트의 모든 LLM 관련 작업의 단일 출처입니다.**
> 셋업 절차는 [README.md](../README.md), 본 문서는 **동작 원리·호출 절차·구현 패턴** 중심.

---

## 1. 개요

### 왜 로컬 LLM(Ollama on M4)인가
| 비교 항목 | 로컬 (Ollama on M4) | 외부 (Claude API) |
|---|---|---|
| 비용 | 전기료만 | 토큰당 과금 (유료) |
| 지연 | ~50-200ms (warm) / 1-3s (cold) | 500ms-2s (네트워크 포함) |
| 데이터 프라이버시 | 모두 사내 | 외부 전송 |
| 모델 품질 | llama3.3 70B 까지 (M4 메모리 한도) | Opus 4.7 1M context |
| 가용성 | M4·가정 인터넷 의존 | 99.x% SLA |

### 역할 분리 원칙
- **로컬 (이 게이트웨이)**: 임베딩, 뉴스 감성 분류, 단순 평가, 대량 저비용 호출, 사내 데이터
- **외부 Claude API**: 복잡한 추론·중요한 의사결정·1M 컨텍스트 필요 시
- 호출 측(예: tradinginvest analyst)에서 두 경로를 명시적으로 분기. 본 게이트웨이는 로컬만 담당.

---

## 2. 모델 매트릭스

### 2.1 Chat / Generate 모델

| 모델 | 파라미터 | 용도 | 메모리(추정) | 컨텍스트 | JSON 안정성 | 평균 지연(M4) |
|---|---|---|---|---|---|---|
| `llama3.1:8b` ⭐ default | 8B | 기본 chat/generate, 빠른 분석 | ~5GB | **128K** | 양호 | TBD |
| `llama3.3` | 70B | 복잡한 추론, 시그널 평가 | ~40GB | 128K | 양호 | TBD |
| `qwen2.5:7b` | 7B | 한국어 강함 | ~4GB | 128K | 양호 | TBD |
| ~~`llama3:8b`~~ (구 default) | 8B | **deprecated** — context 8K·구세대. `llama3.1:8b`로 교체 | ~5GB | 8K | 보통 | — |

> **default chat 모델 = `llama3.1:8b`** (`OLLAMA_DEFAULT_CHAT_MODEL`). 코드 폴백([app/config.py](../app/config.py) `ollama_default_chat_model`)은 후방호환상 `llama3` 로 두되, 실 운영은 `.env` 에 `llama3.1:8b` 명시 권장. 적용 전 M4에서 `ollama pull llama3.1:8b` 필수 (미설치 시 추론 라우트 502).

### 2.2 임베딩 모델 (KB / `/v1/embed`)

| 모델 | 차원 | 크기 | 한국어 | 속도(M4 실측) | 권장 용도 |
|---|---|---|---|---|---|
| **`bge-m3`** ⭐ default | 1024 | 1.2GB | ✅ **검증됨** (2026-04-26) | cold ~5s / warm 빠름 | 한국어 KB, 다국어 혼합 |
| `nomic-embed-text` | 768 | 274MB | ❌ 약함 | 빠름 | 영어 전용 KB |
| `mxbai-embed-large` | 1024 | 670MB | ❌ 약함 | 보통 | 영어 최상급 |
| `snowflake-arctic-embed2` | 1024 | 1.2GB | ✅ 양호 | 보통 | 100개+ 다국어 필요 시 |
| `paraphrase-multilingual` | 768 | 278MB | ✅ 보통 | 빠름 | 메모리 제약 시 (품질 ↓) |
| `llama3.1:8b` (chat 재활용) | 4096 | 4.7GB | ⚠️ 보통 | 매우 느림 | 비추천 (Qdrant 부하 4배) |

**임베딩 모델 검증 결과 (2026-04-26 M4 실측)**:

| 모델 | 동일 시드 + 질의 "비트코인 RSI 과매도 매수" | 결과 |
|---|---|---|
| `nomic-embed-text` | hits[0]=AAPL(1.0), hits[1]=ETH(0.73), hits[2]=BTC(0.69) | ❌ 한국어 collapse |
| `bge-m3` | hits[0]=BTC(0.69), hits[1]=ETH(0.55), hits[2]=AAPL(0.37) | ✅ 정상, 1-2위 score 차 0.14 |

→ `bge-m3` 로 default 변경 확정 (`app/config.py:kb_default_embed_model`). 영어 컬렉션은 생성 시 `model="nomic-embed-text"` 명시해 가벼운 모델 선택 가능.

기본값은 `app/config.py` 의 `OLLAMA_DEFAULT_CHAT_MODEL` / `KB_DEFAULT_EMBED_MODEL` 로 제어. 컬렉션 생성 시 `model` 파라미터로 override 가능 (단 컬렉션별 모델은 영구 고정).

**모델 추가 절차** (prompt-engineer 주관):
1. M4에서 `ollama pull <model>` → 디스크·메모리 사용 확인
2. 한국어 KB 검증: signals.test 컬렉션 생성 + `docs/kb-seeds/signals.tradinginvest.json` upsert + "비트코인 RSI 과매도 매수" search → BTC가 hits[0] + score 차이 ≥ 0.05 면 통과
3. 본 표에 행 추가 (실측 메모리·속도)
4. 사용처(라우트 또는 클라이언트)에 권장값 반영

---

## 3. 호출 흐름

```
클라이언트 (X-API-Key)
    │  POST /v1/chat
    ▼
FastAPI (app/main.py)
    │  Depends(require_api_key) → Redis 키 검증 + rate limit + usage 증가
    ▼
라우트 핸들러 (app/routes/chat.py)
    │  Pydantic 검증
    │  (분석 라우트인 경우) prompts/<domain>.py 에서 system + user 프롬프트 조립
    ▼
ollama_client.py
    │  httpx AsyncClient → POST http://localhost:11434/api/chat
    │  timeout: 300s read (LLM 추론 시간 고려)
    ▼
Ollama
    │  모델 로드(웜업 시 5-30s) → 추론 → 스트리밍/일괄 응답
    ▼
ollama_client.py → 라우트 핸들러
    │  (분석 라우트인 경우) _extract_json 후처리
    ▼
클라이언트 응답
```

### 단계별 책임
| 단계 | 책임 에이전트 | 주요 파일 |
|---|---|---|
| 인증·rate limit | developer | `app/auth.py`, `app/ratelimit.py`, `app/store.py` |
| 라우트 핸들러 | developer | `app/routes/*.py` |
| 프롬프트 조립 | prompt-engineer | `app/prompts/*.py` |
| Ollama 호출 | developer | `app/ollama_client.py` |
| JSON 후처리 | developer (`_extract_json`) + prompt-engineer (system 프롬프트로 강제) | `app/routes/analyze.py`, `app/prompts/*` |

---

## 4. 프롬프트 구현 패턴

### 4.1 모듈 규약 (`app/prompts/<domain>.py`)

```python
# system 프롬프트 — 역할·출력 포맷·금지 사항 명시. 마지막에 "JSON만 출력" 강조
system_prompt = """당신은 …. 다음 JSON 스키마로만 응답하라:
{
  "decision": "execute" | "skip" | "warn",
  "confidence": 0-100,
  "reasoning": "한국어 한 문장",
  "warnings": [...]
}
JSON 외 텍스트는 출력하지 말 것."""

def build_user_prompt(symbol: str, side: str, ...) -> str:
    """입력 정규화 + 컨텍스트 주입."""
    return f"종목={symbol}, 방향={side}, …"

# (옵션) tester가 검증에 사용
output_schema = {
    "type": "object",
    "required": ["decision", "confidence", "reasoning", "warnings"],
    "properties": {
        "decision": {"enum": ["execute", "skip", "warn"]},
        "confidence": {"type": "integer", "minimum": 0, "maximum": 100},
        ...
    },
}
```

### 4.2 JSON 강제 기법 (현 코드 패턴 유지)
1. **system 프롬프트에 명시** — "JSON 외 텍스트 금지" + 스키마 인라인
2. **temperature 낮춤** — 분석 0.2, 감성 0.3
3. **`_extract_json` 후처리** — `app/routes/analyze.py` 의 헬퍼. 모델이 ```json ... ``` 등 부가 텍스트를 같이 출력해도 첫 JSON 객체를 추출
4. **(필요 시) Ollama format 옵션** — `options={"format": "json"}` (모델 지원 시 강제 JSON 모드)

### 4.3 실패 사례 카탈로그 (실측되면 누적)

| 증상 | 모델 | 원인 | 대응 |
|---|---|---|---|
| (예시) "다음은 결과입니다:" 접두 동반 | llama3:8b | system 무시 | system 마지막 줄에 "JSON 외 출력 금지" 재강조 |
| (TBD) | | | |

새 케이스 발견 시 prompt-engineer가 위 표 + `tests/test_prompts/test_<domain>.py` 회귀 케이스 추가.

---

## 5. 모델 운영 (Ollama CLI)

```bash
# 설치된 모델 목록
ollama list

# 모델 다운로드 (M4 SSD 소비)
ollama pull llama3.1:8b      # ⭐ default chat — 구 llama3 대체
ollama pull llama3.3         # 복잡 추론용 (선택)
ollama pull nomic-embed-text

# 구 default 정리 (llama3.1:8b 검증 후)
ollama rm llama3

# 모델 정보
ollama show llama3 --modelfile
```

### 메모리 정책 (`OLLAMA_KEEP_ALIVE`)
- 기본 5분 — 마지막 호출 후 5분간 메모리 유지, 이후 unload
- 상시 호출(예: 자동매매 시그널)이면 `1h` 이상으로 늘려 콜드 스타트 방지
- 설정 위치: launchd plist 환경 변수 또는 `~/.zshrc` 영속

### 콜드 스타트 vs 웜업 측정
```bash
# 콜드 (모델 unload된 상태)
ollama stop llama3
time curl -s http://localhost:11434/api/generate \
  -d '{"model":"llama3","prompt":"hi","stream":false}'

# 웜 (직후 재호출)
time curl -s ...
```

---

## 6. 성능·튜닝

| 파라미터 | 기본 | 영향 | 권장 |
|---|---|---|---|
| `OLLAMA_NUM_PARALLEL` | 1 (M4) | 동시 요청 처리 수 | 게이트웨이가 다중 클라이언트면 2-4 |
| `num_ctx` | 모델별 | 컨텍스트 윈도우. 클수록 메모리·지연↑ | 분석 라우트는 2048-4096 |
| `temperature` | 0.7 | 결정성 (낮을수록 결정적) | JSON 강제는 0.2-0.3 |
| `top_p` | 0.9 | nucleus sampling | JSON은 0.8 |
| `OLLAMA_KEEP_ALIVE` | 5m | unload 지연 | 상시 호출은 1h+ |

### 응답 캐시 (`app/cache.py`)
- 키: `cache:<sha256(method|path|json.dumps(body, sort_keys=True))>` — 결정성 확보
- TTL: `RESPONSE_CACHE_TTL` env 초 단위. **0이면 전 라우트 우회** (기본)
- **적용 범위**: `/v1/embed` 만 — 결정적 응답이므로 안전
- **비대상**: `/v1/chat`, `/v1/generate`, `/v1/analyze/*` — temperature > 0 이라 비결정적. 코드에서도 의도적으로 캐시 호출 안 함
- 캐시 적중 시 응답에 `"cached": true` 필드 부가 (디버깅 용이)
- 임베딩 모델(`nomic-embed-text` 등)은 동일 입력 → 동일 벡터 → 캐시 ON 권장 (`RESPONSE_CACHE_TTL=86400` = 24h 등)

### 6.1 호출 타임아웃 계층 (task-002, 2026-08-28)

**2026-08-28 이전**: `app/ollama_client.py` 가 `httpx.Timeout(connect=10, read=300, write=10, pool=10)` 단일
인스턴스를 전 연산에 공유했다. 이 300초가 (a) 20k자 chat 을 끊고 (b) 짧아야 할 `/api/tags` 까지 300초
매달리게 해 `/health/deep`·워치독의 장애 관측을 무력화했다. 실측: `httpx.ReadTimeout` 16건 전부 `/v1/chat`.

**현재**: `connect`/`write`/`pool` 은 전 연산 공통 10초(코드 상수), **`read` 만 연산별**로 분리한다.

| 연산 | env | 기본 | 성격 |
|---|---|---|---|
| `/api/tags` | `OLLAMA_READ_TIMEOUT_TAGS` | 15s | 메타데이터 — 빨리 실패해야 장애가 관측된다 |
| `/api/embeddings` | `OLLAMA_READ_TIMEOUT_EMBED` | 60s | 짧지만 bge-m3(1.2GB) 콜드 로드가 꼬리 |
| `/api/chat`·`/api/generate` | `OLLAMA_READ_TIMEOUT_CHAT` | 600s | 긴 생성. 실측 최대 성공 220.9초의 2.7배 |
| `/api/delete` | `OLLAMA_READ_TIMEOUT_ADMIN` | 30s | 유지보수 |
| 클라이언트 헤더 상한 | `LLM_READ_TIMEOUT_MAX` | 900s | `X-LLM-Read-Timeout` 의 서버 상한 |
| Qdrant REST (KB) | `QDRANT_TIMEOUT` | 30s | 미지정 시 qdrant-client 가 httpx 기본 **5초**를 쓴다 |

**응답 시간 실측 (glm-4.7-flash, VoiceVault 측정 2026-08-28)** — 값 조정 시 이 표를 근거로 쓸 것:

| 프롬프트 | 소요 |
|---|---|
| 2,360자 | 45.4 / 49.5 / 54.3초 |
| 13,052자 | 138초 |
| 20,896자 | 220.9초 성공 / ~290초 ReadTimeout |
| 동일 프롬프트 반복 | 13.8 ~ 80.8초 (약 6배 변동) |

회귀 근사 `약 45초 + 0.0084초/자` → 30,000자 ≈ 297초, 40,000자 ≈ 381초.

> **6배 변동 가설(미검증)**: 설치 모델이 19~42GB 급이고 Ollama 러너가 `-np 1` 이다. 여러 프로젝트가
> 서로 다른 모델을 부르면 모델 evict→reload 가 끼어들고 동시 요청은 Ollama 안에서 직렬 대기한다.
> 즉 변동의 상당분은 추론 속도가 아니라 **큐잉 + 모델 스왑**으로 설명된다.

> **왜 타임아웃 증가가 공유서버 부하를 늘리지 않는가**: uvicorn 이 `--workers 1` 단일 asyncio 루프라
> 긴 대기는 `await` 로 양보되고(대기 비용 = TCP 소켓 1개 + task 1개), Ollama 가 `-np 1` 이라 생성은
> 업스트림에서 이미 직렬화돼 있다. httpx 기본 `Limits(max_connections=100)` 대비 무시할 수준이다.
> 늘어나는 것은 "이미 대기 비용을 다 치른 요청이 답을 받느냐, 500 을 받느냐"뿐이다.

에러 응답 규약(504/503/502 + `detail.error` 식별자)과 `X-LLM-Read-Timeout` 사용법은
[README.md "LLM 호출 타임아웃과 에러 응답 규약"](../README.md) 절이 단일 출처다.

---

## 7. 장애 시나리오

| 증상 | 원인 | HTTP 응답 | 복구 |
|---|---|---|---|
| `/health/deep`의 `ollama=false` | Ollama 미기동 | 200 (JSON의 ollama=false) | README 운영 메모의 system Ollama job 상태 조회·사용자 직접 sudo 재기동 |
| 모든 추론 라우트 502 | 모델 미설치 | **502 `upstream_error`** + `upstream_status` | `ollama pull <model>` |
| 타임아웃 (chat 600s 초과) | 프롬프트 과대 / 모델 스왑·큐잉 | **504 `upstream_timeout`** | 프롬프트 축소, `X-LLM-Read-Timeout` 상향(≤900), 작은 모델 |
| Ollama 도달 불가 (재기동 중) | 프로세스 down | **503 `upstream_unavailable`** | README 운영 메모의 system Ollama job 상태 조회·사용자 직접 sudo 재기동 |
| 게이트웨이 커넥션 풀 포화 | 동시 in-flight > 100 | **503 `gateway_saturated`** | 잠시 후 재시도 |
| 메모리 부족 (응답 느림 + swap) | M4 메모리 한계 (16GB/24GB) | 정상 응답이지만 지연 ↑↑ | 다른 모델 unload (`ollama stop`) |
| `502 LLM returned non-JSON` | system 무시 | 502 | prompt-engineer 재설계, temp 낮추기 |
| Ollama 연결 실패 (LAN에서) | system job·바인드·네트워크 확인 필요 | - | system plist의 `OLLAMA_HOST=0.0.0.0:11434`와 LAN 도달성을 확인. 현재 값은 task-010에서 실제 적용됨 |
| `/health/deep`의 `qdrant=false` | native Qdrant job·loopback 연결 확인 필요 | 200이어도 JSON의 qdrant=false, KB 요청 실패 가능 | `/bin/launchctl print system/com.miraclepenguin.qdrant`와 `127.0.0.1:6333/readyz` 확인. 등록 job만 사전 고지 뒤 사용자 직접 sudo 재기동(§9.6); Docker/Colima를 임의 기동하지 않음 |
| KB upsert/search 502 "embedding dim mismatch" | 컬렉션 생성 후 모델 변경 | 502 | 컬렉션 삭제 후 재생성 (모델 = 영구 고정) |
| KB 생성 실패 "embedding model returned empty vector" | 임베딩 모델 미설치 | 500 | `ollama pull nomic-embed-text` |
| Qdrant 데이터 누락·손실 의심 | native config·데이터 경로·복원 상태 확인 필요 | - | `~/services/qdrant-native/config/production.yaml`과 `data/production-20261118` 확인. 컬렉션 삭제·옛 데이터 덮어쓰기 전에 현 상태를 보존하고 §9.6.2 복원 범위를 별도 확인 |

실측 사례는 본 표 + `README.md` 트러블슈팅 표에 누적.

---

## 8. 신규 분석 라우트 추가 절차

> Prompt-Engineer 주관, 5단계. 다른 에이전트와 직렬형 협업.

| # | 작업 | 담당 | 산출물 |
|---|---|---|---|
| 1 | 프롬프트 작성 | prompt-engineer | `app/prompts/<domain>.py` (`system_prompt`, `build_user_prompt`, `output_schema`) |
| 2 | 회귀 테스트 작성 | prompt-engineer | `tests/test_prompts/test_<domain>.py` (입력별 JSON 스키마 검증) |
| 3 | 라우트 사양 정리 | prompt-engineer → leader | 요청 Pydantic 모델, 응답 Pydantic 모델, temperature, 모델명 |
| 4 | 라우트 핸들러 추가 | leader → developer | `app/routes/analyze.py` 에 핸들러 + `_extract_json` 재사용 |
| 5 | 통합 검증 | tester | 정상·에지·인증 실패 + 프롬프트 회귀 통과 → leader 보고 |

### 체크리스트 (단계별)
- [ ] system 프롬프트가 "JSON 외 출력 금지" 명시했는가
- [ ] `output_schema` 가 라우트 응답 모델과 일치하는가
- [ ] 회귀 테스트가 외부 Ollama 없이 (httpx mock으로) 실행되는가
- [ ] 핸들러에 `Depends(require_api_key)` 적용했는가
- [ ] `README.md` API 표면 표에 신규 엔드포인트 추가했는가 (leader)
- [ ] 본 문서 §2 모델 매트릭스에 사용 모델이 등재되어 있는가

---

## 9. Knowledge Base (RAG)

> 게이트웨이 자체에 KB(벡터 DB) 통합. 클라이언트는 자체 RAG를 구축할 필요 없이 `/v1/kb/*` 엔드포인트로 학습·검색.

### 9.1 인프라
- **벡터 DB**: native Qdrant 1.12.4, brownjeon 시스템 LaunchDaemon `system/com.miraclepenguin.qdrant`, loopback 6333/6334. `docker-compose.yml`은 legacy 복구 자료다. 2026-11-18 계획 재부팅 후 GUI 세션 없는 관측 구간의 실행·기능을 확인했으며 범위·한계·보존 조건은 §9.6을 따른다.
- **임베딩 모델 default**: `bge-m3` (다국어, 1024차원, 한국어 RAG 표준)
  - 영어 전용 컬렉션은 생성 시 `model="nomic-embed-text"` 명시 (가볍고 빠름)
- **메타데이터 저장소**: Redis (`kbcoll:<name>` 해시) — Qdrant 자체에 collection-level 메타가 약해 보강

### 9.2 컬렉션 명명 규약
형식: `<domain>.<project>` (예: `signals.tradinginvest`, `fundamentals.stockinvest`, `macro` 글로벌)

| 도메인 | 용도 | 권장 모델 | 텍스트 직렬화 예 | metadata 권장 |
|---|---|---|---|---|
| `signals.<project>` | 과거 시그널 + 결과(P&L) | `bge-m3` | "BTC 매수, RSI=30, 결과: +2% 24h" | `{symbol, side, strategy, pnl, date}` |
| `fundamentals.<project>` | 종목 fundamentals / 공시 (한국어) | `bge-m3` | "삼성전자 Q1 매출 71조, YoY +12%" | `{ticker, date, source, type}` |
| `user_rules.<project>` | 사용자 전략·금기·노트 (한국어) | `bge-m3` | "FOMC 24h 전후 신규 진입 금지" | `{user, type, priority}` |
| `macro` | 거시 지표 (혼합 언어) | `bge-m3` | "2026-04 FOMC 0.25% 인상" | `{event_type, date, impact}` |
| **`news.macro`** ⭐ B-8 | 거시·정책·이벤트 뉴스 (n8n 자동 적재) | `bge-m3` | "## 지정학 리스크와 유가 급등\n2026년 4월 호르무즈 해협..." | `{date, source, region, topic, notion_page_id, section_title, impact, event_type}` |
| **`news.us_market`** ⭐ B-8 | 미국 종목·섹터 뉴스 | `bge-m3` | "## NVIDIA 1분기 실적..." | 위 + `{tickers_mentioned, event_type}` |
| **`news.kr_market`** ⭐ B-8 | 한국 종목·시장 뉴스 | `bge-m3` | "## SK하이닉스 1분기 사상 최대..." | 위 + `{tickers_mentioned, market_event}` |
| `english_news.<project>` (예시) | 영어 뉴스 아카이브 | `nomic-embed-text` | "Fed cuts rate by 25bps in March meeting" | `{source, date}` |

**B-8 news.* 컬렉션 운영 규칙**:
- 출처: n8n workflow 가 Notion 페이지 → 섹션 단위 chunking → upsert (자세한 절차는 [docs/n8n-pipelines.md](n8n-pipelines.md))
- 컬렉션 라우팅: Notion 페이지의 region 속성 → news.macro / news.us_market / news.kr_market
- chunking: 마크다운 H2/H3 헤더 단위. 섹션 제목을 텍스트 첫줄에 포함 (검색 정확도 ↑)
- analyze 라우트 자동 주입: 사용 권장 `kb_top_k=2` (뉴스는 컨텍스트 길어서 5는 과함)

**공통 metadata — 서버 자동 주입 필드**:
- `ingested_at` (UTC ISO8601) — `/v1/kb/{collection}/upsert` 호출 시 서버가 자동 주입. 클라이언트가 명시한 경우(백필 시나리오)는 그 값을 존중. 동일 text 재upsert 시 갱신되어 "최근 적재/갱신 시각" 의미.
  - 활용: "오늘 21시에 n8n으로 미국시장 데이터 유입됐는지" 같은 시간대별 추적 질의에 사용.

**모델 선택 원칙**: 한국어 또는 한·영 혼합 → `bge-m3`. 영어 전용 → `nomic-embed-text` (가볍고 빠름).

### 9.2.1 검색 metadata 필터 (Phase 1.6, 2026-04-27)

`/v1/kb/{coll}/search` + analyze `kb_filter` 에 metadata 기반 필터 지원. 키는 자동 `metadata.<key>` prefix.

| 형식 | 예 | 동작 |
|---|---|---|
| exact | `{"region": "us"}` | `metadata.region == "us"` |
| any-of | `{"region": ["us", "kr"]}` | IN 매치 |
| range (숫자) | `{"score": {"gte": 0.5, "lte": 0.9}}` | numeric Range |
| range (날짜) | `{"date": {"gte": "2026-04-20"}}` | DatetimeRange (자동 감지) |
| 결합 (AND) | `{"region": "us", "date": {"gte": "..."}}` | 모두 만족 |

**신선도 보장 활용** — 매일 적재되는 news 컬렉션에서 최근 데이터만:
```bash
curl -sX POST http://localhost:8000/v1/analyze/trading-signal \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{
    "symbol":"NVDA","side":"buy","strategy":"momentum","price":"900","indicators":"RSI=65",
    "kb_collections":["news.us_market","news.macro"],
    "kb_top_k":2,
    "kb_filter":{"date":{"gte":"2026-04-20"}}
  }'
```

또는 서버 자동 주입 `ingested_at` 으로 "최근 N시간 적재 분"만 사용:
```json
{"kb_filter": {"ingested_at": {"gte": "2026-04-27T00:00:00Z"}}}
```

### 9.3 모델 영구 고정 정책
컬렉션 생성 시 임베딩 모델·차원이 영구 고정. 모델 교체 시 신규 컬렉션 생성 + 재인덱싱이 유일한 경로 — 다른 모델로 인덱싱한 벡터는 같은 의미 공간이 아니므로 섞으면 검색 품질 붕괴.

### 9.4 클라이언트 사용 흐름

#### 수동 (Phase 1)
```
1. (관리자 1회) POST /v1/kb/collections {name, model?}      # admin token 필요 (관리 키는 자기 접두사 안에서 직접 — §9.9)
2. (앱) POST   /v1/kb/{collection}/upsert {items[]}          # 비동기로 KB 적재
3. (앱) POST   /v1/kb/{collection}/search {query, top_k?}    # 분석 직전에 컨텍스트 검색
4. (앱) → 검색 결과 hits 를 prompt 의 context 에 주입 → /v1/analyze/* 호출
```

#### 자동 주입 (Phase 2 — 2026-04-26 도입)
```
1·2단계는 동일.
3·4단계 통합: /v1/analyze/* 호출 시 kb_collections 파라미터로 컬렉션 명시
   → 게이트웨이가 자동으로 의미 검색 (query는 라우트별 자동 조합) → prompt KB 블록 주입
   → 응답에 kb_used = [{collection, hit_count}] 부가
```

자동 검색 query 조합:
| 라우트 | query 조합 |
|---|---|
| `/v1/analyze/trading-signal` | `f"{symbol} {side} {strategy} {indicators}"` |
| `/v1/analyze/news-sentiment` | `f"{title} {body[:200]}"` |

예시 (signals + user_rules 동시 참조):
```bash
curl -sX POST http://localhost:8000/v1/analyze/trading-signal \
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \
  -d '{
    "symbol":"BTC", "side":"buy", "strategy":"rsi-divergence",
    "price":"50000", "indicators":"RSI=28",
    "kb_collections":["signals.tradinginvest","user_rules.tradinginvest"],
    "kb_top_k": 3
  }'
```

응답:
```json
{
  "decision": {...},
  "kb_used": [
    {"collection": "signals.tradinginvest", "hit_count": 3},
    {"collection": "user_rules.tradinginvest", "hit_count": 2}
  ]
}
```

존재하지 않는 컬렉션은 `{"hit_count":0,"error":"not_found"}` 로 표시되고 분석은 그대로 진행 — KB 장애가 분석을 막지 않음.

### 9.5 검색 품질 검증 체크리스트
- [ ] top-k=5 결과의 1순위가 query와 의미적으로 명확히 관련 있는가
- [ ] score 분포: 1순위 ≥ 0.7 (cosine), 마지막 ≤ 0.4 면 컬렉션 노이즈 의심
- [ ] 동일 query 5회 호출 시 결과 동일 (결정적 임베딩)
- [ ] metadata 필터로 도메인 격리가 의도대로 동작하는가

### 9.6 운영

**현재 M4(2026-11-18)**는 native v1.12.4를 `system/com.miraclepenguin.qdrant`에서 brownjeon으로 실행한다. system plist는 root:wheel 0644, soft/hard nofile 65536이고 HTTP/gRPC는 `127.0.0.1:6333/6334`다. 실행 파일은 `~/services/qdrant-native/bin/qdrant-1.12.4`, config는 같은 루트의 `config/production.yaml`, 실제 데이터는 `data/production-20261118`이다. 상시 job에는 snapshot 복원 인수가 없다.

상태는 `/bin/launchctl print system/com.miraclepenguin.qdrant`와 readyz/deep으로 확인한다. deep은 HTTP 200뿐 아니라 `ollama/redis/qdrant` 세 값이 true인지 확인한다. **등록된 job** 재기동은 KB 중단 영향을 사전 고지한 뒤 사용자가 직접 실행한다.

```bash
/usr/bin/sudo /bin/launchctl kickstart -k system/com.miraclepenguin.qdrant
```

job이 미등록이면 설치물·config·데이터 상태부터 확인한다. Docker/Colima나 두 번째 native를 임의로 기동하지 않는다. 옛 Colima는 stopped, old container는 stopped/restart=no, old GUI는 disabled·미등록이며 원 agent는 보호 보관했다. 기존 VM·container·`~/services/qdrant_storage`·이전 보호 자료는 **최소 2026-12-02 06:43:44 KST까지 보존하며 이후에도 삭제는 별도 승인**이다. compose의 `unless-stopped`는 legacy 선언으로, 실제 retired container의 현재 restart=no와 구분한다.

기동·실제 KB 검색과 독립 읽기 전용 QA는 통과했다. 2026-11-18 07:02:11 KST 계획 authrestart 1회 뒤, 07:03~07:05 관측에서 console=root·GUI501 세션 없음 상태로 세 system daemon(uid501/PPID1)과 deep 세 항목 true·기존 키 인증·실제 KB 검색·임베딩·생성을 확인했고 독립 QA도 통과했다. 로그인 부재 판단은 해당 관측 구간에 한정한다. 장기 지속성과 정전 후 FileVault 수동 해제 한계는 남는다. [재부팅 후 실검증](verification/task-010/headless-reboot-20261118.md)과 [이전 계획](plans/task-010-qdrant-native-launchdaemon.md)의 복구 경계를 확인한다.

#### 9.6.1 native snapshot 백업 — daily cron 등록·실제 호출 확인

소스는 `scripts/backup_qdrant.sh`, 현재 M4 runtime은 **`/Users/brownjeon/services/qdrant-native/backup_qdrant.sh`**다. Bash 3.2와 Python stdlib·curl을 사용하며, collection 목록과 각 snapshot 응답을 검증한다. 한 collection이라도 생성에 실패하면 정리 삭제를 건너뛴다. 정리 범위는 검증된 **native snapshot 디렉터리 내부**로 한정한다.

2026-11-18 **06:43:44~06:43:51 KST 수동 실행**은 exit0, ok=13/fail=0/purged=0이었다. 생성한 collection snapshot 13개의 합계는 1,663,616,512 bytes, 로그 권한은 0600이었다. 이 수동 이력과 아래 스케줄러 실행을 구분한다.

이후 brownjeon 개인 crontab에 **매일 04:00 KST daily 항목 1개**를 등록했다. 다음은 실제 등록된 행이며 문서에 적힌 명령을 다시 중복 등록하지 않는다.

```cron
0 4 * * * /usr/bin/env PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin /bin/bash /Users/brownjeon/services/qdrant-native/backup_qdrant.sh >> /Users/brownjeon/services/qdrant-native/logs/qdrant-backup-cron.log 2>&1 # task-011-qdrant-backup-daily-v1
```

같은 명령의 임시 시각 항목을 통해 **2026-11-18 07:21~07:21:08 KST 실제 cron 호출**을 확인했다. 메인은 cron→sh→bash 계보를 직접 관측했고, 새 snapshot 13개·1,663,616,512 bytes 및 API 목록의 크기 일치, ok=13/fail=0/purged=0을 확인했다. 기존 13개는 변경 없이 보존돼 검증 직후 총 26개였다. 임시 marker는 제거해 0개, daily는 1개이며 기존 cron 3개 원문을 그대로 보존했다. 기존 runtime은 변경하지 않았고 서비스 중지·sudo는 없었다.

**정규 04:00 첫 실행은 2026-11-19 04:00 KST 예정**이다. 이번 증거는 임시 시각에서 같은 명령을 실행한 스케줄러 검증이며, 아직 관측하지 않은 정규 시각 실행으로 표시하지 않는다. [task-011 실행 검증](verification/task-011/qdrant-scheduled-backup-20261118.md).

| 환경 변수·산출물 | 현재 기본값·위치 |
|---|---|
| `QDRANT_URL` | `http://127.0.0.1:6333` |
| `BACKUP_KEEP_DAYS` | `14` — native snapshot 정리에만 적용 |
| `QDRANT_SNAPSHOT_DIR` | `~/services/qdrant-native/snapshots` |
| collection snapshot | 위 디렉터리의 `<collection>/<snapshot>.snapshot` |
| 결과 로그 | `~/services/qdrant-native/logs/qdrant-backup.log`, 0600 |
| cron stdout/stderr | `~/services/qdrant-native/logs/qdrant-backup-cron.log`, uid501/0600으로 등록 전 준비 |

아래는 brownjeon의 **수동 실행 명령**이다. 원문 collection 이름·snapshot·payload를 외부 출력하지 않고 결과 개수·실패 여부를 확인한다.

```bash
/usr/bin/env PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin \
  /bin/bash /Users/brownjeon/services/qdrant-native/backup_qdrant.sh
```

등록을 되돌릴 때는 현재 crontab에서 고유 marker **`task-011-qdrant-backup-daily-v1`의 daily 행 1개만 제거**하고 다른 행을 보존한다. 이전 crontab 전체를 덮어써 복구하지 않는다. 이번 백업은 같은 M4 디스크의 native snapshot이며, offsite 복제·새 복원 실검증·실패 알림은 이번 등록 범위가 아니다.

이전 보호 자료·old storage/VM/container에는 mtime 기반 정리를 적용하지 않는다. 기존 자산은 **최소 2026-12-02 06:43:44 KST까지 보존하며 이후에도 삭제는 별도 승인**이다. native snapshot의 14일 정리와 이 보존 조건은 다른 정책이다.

#### 9.6.2 복원 — 현재 상태 보존과 범위 확인부터

2026-11-18 07:47:59 KST, 07:21 자동 생성 snapshot 13개를 동일 native 1.12.4의 새 storage·격리 포트 16333/16334에 1회 복원해 13컬렉션·14,109 points의 전체 ID/vector/payload 논리 digest·schema·exact count와 저장 벡터 39질의의 exact top5 검색 동등성(오차 1e-5·동점 허용, 관측 tie 0)을 확인했다. 결과는 해당 13개와 39질의에 한정한다([실검증 근거·한계](verification/task-012/qdrant-backup-restore-20261118.md)).

먼저 현재 collection·config·저장 데이터와 Redis 메타의 상태를 보존하고, snapshot 종류·시점·해시·복원 대상·이후 수락한 쓰기 영향을 확인한다. **collection을 먼저 삭제하는 명령을 기본 복원 절차로 사용하지 않는다.** 실행 범위·중단·되돌림을 별도로 확인한 뒤 복원한다.

collection snapshot의 API 형태는 `PUT /collections/{URL-encoded-collection}/snapshots/recover`다. 현재 native 프로세스가 brownjeon으로 읽을 수 있는 실제 절대 경로를 file URI로 지정하며, `/qdrant/...` 컨테이너 경로를 사용하지 않는다. 아래는 실제 파일·대상을 확인한 뒤 사용할 **요청 본문 형식**이며 그대로 실행하는 명령이 아니다.

```json
{
  "location": "file:///Users/brownjeon/services/qdrant-native/snapshots/<collection>/<snapshot>.snapshot",
  "priority": "snapshot"
}
```

`priority: snapshot`은 snapshot 상태를 우선하므로 현재 데이터와 차이를 검토해야 한다. 복원 후 count/schema·검색·Redis collection 메타 정합성을 확인한다. full-storage snapshot은 이 collection API 입력과 구분하고, 별도 빈 storage/격리 포트에 `--storage-snapshot`으로 복원·검증한 뒤 전환한다. 상시 daemon에 복원 인수를 추가하거나 현재 데이터에 무조건 덮어쓰지 않는다. 디렉터리 전체 복사는 정상 종료·writer 부재가 확인된 cold 상태를 기준으로 한다.

Qdrant snapshot에는 Redis의 `kbcoll:*`·`kbindex` collection 메타와 `apikey:*` 인증키가 포함되지 않는다. Redis RDB(`/opt/homebrew/var/db/redis/dump.rdb`)는 별도 영속·백업 대상이다. 두 저장소의 원자적 snapshot/동시 복원을 보장하는 절차는 아니며 모델·차원·collection 상태를 별도로 대조한다. 운영 공개 후 새 쓰기를 받은 native에서 옛 frozen 원본으로 바로 되돌리면 그 쓰기를 잃을 수 있으므로, 최신 데이터 보존을 포함한 복구안을 확인한다.

### 9.7 신규 컬렉션 추가 절차

| # | 작업 | 담당 |
|---|---|---|
| 1 | 컬렉션 명·도메인 의미 결정 | leader (사용자 협의) |
| 2 | 텍스트 직렬화·metadata 스키마 정의 → 본 문서 §9.2 표에 행 추가 | prompt-engineer |
| 3 | `POST /v1/kb/collections` 호출 (admin token) — M4 실 환경 | leader / 운영자 |
| 4 | 시드 데이터 작성 → `docs/kb-seeds/<collection>.json` | prompt-engineer |
| 5 | 클라이언트 wiring (upsert·search) 추가 | 해당 프로젝트 개발자 |

### 9.8 뉴스 수집 `POST /v1/news/fetch` (task-007·008·009)

시장별 RSS 피드 여러 개를 받아 `news.kr_market`(국내)·`news.us_market`(해외) 컬렉션에 upsert 한다. 인증은 **admin 토큰**(`require_admin`). 피드 목록은 `NEWS_KR_RSS_URLS`·`NEWS_US_RSS_URLS`(설정 `news_rss_urls(market)`), 요청 본문으로 URL 을 받지 않는다.

**요청**: `{"market": "domestic"|"overseas", "limit": 1~100(기본 20), "mode": "ingest"|"peek"(기본 ingest)}`

| mode | 동작 |
|---|---|
| `ingest` | 피드 수신 → 병합(피드별 최신순 라운드로빈, 같은 본문·같은 정규화 제목 제거) → 컬렉션 자동 생성 → 임베딩 → upsert |
| `peek` (task-009) | 위와 같이 **수신·병합·`fresh` 계산까지만**. 컬렉션 조회·생성·임베딩·upsert 를 하지 않는다. `upserted: 0` |

**응답**: `upserted, skipped, collection, source_url, date_unparsed, sources[], fresh` (task-007·008, 불변) + `mode`, `items`(task-009, 가산).

- `items[]`(길이 ≤ `limit`): `{guid, link, title(≤400자), published_at(ISO UTC), pub_date_raw, feed_host}` — 값이 없으면 `null`. 링크·GUID 는 정제를 통과한 값만 나온다(http/https 절대 URL·512자 이하·공백 없음 / GUID 300자 이하, 제어문자 없음). `<link>` 가 없거나 무효하면 `isPermaLink` 가 "false" 가 아닌 `<guid>` 를 링크로 쓴다(RSS 2.0 기본값).
- ⚠ **이름 주의**: 응답 최상위 `source_url` 은 **첫 피드의 URL**(기존 계약)이고, KB payload 와 `/v1/kb/<c>/search` 결과의 `metadata.source_url` 은 **기사 링크**(task-009 신규)다. 서로 다른 값이다.
- KB payload `metadata` 에 `source_url`·`guid`·`feed_host` 가 값이 있을 때만 추가된다. 포인트 ID(본문 sha256)는 그대로라 같은 본문은 여전히 한 포인트이고, **재적재하면 payload 전체(`ingested_at` 포함)가 교체된다** — 최초 관측 시각의 영구 보존은 호출자(StockInvest `ci_raw_item`)의 책임이다.
- **호출자 주의**: ① `peek` 응답의 `upserted: 0` 을 수집 실패·0건으로 해석하지 않는다(StockInvest T-106 수집 0건 감시에 넘기지 않음). ② `items[].link`·`title`·`guid` 는 **신뢰할 수 없는 외부 데이터**다 — 이 게이트웨이는 링크로 요청을 보내지 않으며, 제어문자·유니코드 서식 문자(U+200B~200F·2028~202E·2060~2064·FEFF)는 걸러내지 않으므로 화면·알림에 싣기 전에 호출자가 정제한다.
- 피드 하나가 실패해도 나머지로 계속하고 `sources[].error` 에 분류어만 싣는다. 전부 실패하면 두 모드 모두 502.

### 9.9 범위 키의 컬렉션 관리 · 본문 미저장 · 필터 삭제 (task-014, 2026-11-20)

TheSecondBrain(세컨드브레인) S2-b 의미 검색용으로 넣은 **가산 변경**이다. 기본값은 모두 이전 동작 그대로라
VoiceVault·news.*·analyze·chat 등 기존 사용처의 요청·응답은 바뀌지 않는다(시험 726건 회귀 0 + 신규 45건).

**1) 관리 키 발급** — `POST /admin/keys` 에 `manage_collections: bool`(기본 `false`).

- `true` 면 `allowed_collections` 가 비어 있지 않고 **전부 `<접두사>.*` 꼴**이어야 한다(`*`·정확 이름 섞이면 422).
- 응답·`GET /admin/keys` 목록에는 관리 키일 때만 `"manage_collections": true` 가 붙는다(일반 키 형태 불변).
- 플래그 없는 기존 키(전체 허용·접두사·정확 이름)는 관리 권한이 **생기지 않는다**.

**2) 컬렉션 생성·삭제** — `POST /v1/kb/collections`, `DELETE /v1/kb/collections/{name}[?force=true]`

| 인증 | 동작 |
|---|---|
| `X-Admin-Token` 헤더가 있음 | 관리자 검사만(현행). 잘못된 토큰이면 같이 온 키와 무관하게 403 |
| 없고 `X-API-Key` 가 있음 | 키 인증 → `manage_collections` 확인 → 이름이 키의 `<접두사>.` 로 시작하고 접두사보다 긴지 확인 |
| 둘 다 없음 | 현행 그대로(403, `ADMIN_TOKEN` 미설정이면 503) |

관리 키 경로의 응답:

| 상황 | 코드 |
|---|---|
| 무효·회수된 키 / 플래그 없는 키 / 접두사 밖 이름(존재 여부와 무관) / 접두사 자체(`secondbrain.dev.`) | 403 |
| 분당·일 상한 초과 | 429(`Retry-After`) |
| `model` 이 `null`·`bge-m3`(`KB_DEFAULT_EMBED_MODEL`)·`nomic-embed-text`(`OLLAMA_DEFAULT_EMBED_MODEL`) 밖 | 400 |
| 이미 있음 / 고아(메타 없이 Qdrant 에만) / 키의 관리 접두사 안 컬렉션 100개 도달 / 같은 관리 범위의 다른 생성이 진행 중(재시도) | 409 |
| 삭제 대상이 접두사 안인데 없음 | 404 |

- 생성 본문에 `store_text: bool`(기본 `true`) 추가. `false` 면 그 컬렉션은 **본문을 저장하지 않는다**(생성 후 변경 불가). 응답에 `store_text` 추가.
- 고아 정리 `?force=true` 도 접두사 안이면 관리 키로 가능하다.
- 감사 로그(키 경로만): `kb.manage op=create|delete|delete_by_filter collection=… actor=key key_id=<12자> project=…` — 키 원문·본문·필터 값은 남기지 않는다.

**3) upsert 본문 미저장** — `POST /v1/kb/{c}/upsert` 에 `store_text: bool | null`(기본 `null` = 컬렉션 설정).

- 실효값이 `false` 면 Qdrant payload 는 `{"metadata": …}` 만(벡터 + 메타). **모든 item 에 `id`(UUID 또는 부호 없는 정수) 필수** — 빠지면 422(임베딩 호출 전에 거부). 기본 id 가 본문 sha256 이라 짧은 본문은 id 로 역추정될 수 있어서다.
- `store_text=false` 컬렉션에 `store_text: true` 를 보내면 409(아무것도 저장하지 않음).
- 임베딩하는 동안 같은 이름 컬렉션이 삭제·재생성되면(쓰기 직전 `created_at` 재확인) 쓰지 않고 409 `…was recreated during upsert; retry`.
- 응답에 실효값 `store_text` 추가: `{"upserted": n, "ids": […], "store_text": false}`.

**4) 검색 응답** — `POST /v1/kb/{c}/search` 의 hit 은 컬렉션이 `store_text=false` 이거나 그 point 를 본문 없이 올렸으면 **`text` 키를 생략**한다: `{"id", "score", "metadata"}`. 기존 컬렉션은 모든 point 에 text 가 있어 그대로다. `GET /v1/kb/collections`·`/stats` 의 메타에 `store_text`(task-014 이전 컬렉션 = `true`) 추가.

**5) 메타 필터 삭제** — `POST /v1/kb/{c}/delete-by-filter` `{"filter": {…}}` (관리자 또는 관리 키의 접두사 안)

- 필터 형식은 §9.2.1 과 같다(정확·목록·범위, 키마다 AND). 단 **엄격 검사** — 아래 밖이면 400(검색처럼 조용히 건너뛰면 의도보다 넓게 지워진다):
  정확 일치 = 문자열·정수·불리언(실수 불가) / 목록 = 비어 있지 않고 전부 문자열 또는 전부 정수 / 범위 = `gte·lte·gt·lt` 만, 값이 전부 유한한 숫자 또는 전부 ISO 날짜 문자열 / 정수는 int64 범위 / 빈 필터·빈 키·`null`·중첩 값 불가.
- 빈 필터만 막는다. `{"ingested_at":{"gte":"1970-01-01"}}` 처럼 넓은 조건은 전부 지운다(관리 키는 같은 범위의 컬렉션 자체를 지울 수 있어 새 권한이 아니다).
- 응답 `{"ok": true, "deleted": N}` — N 은 삭제 직전 일치 개수(같은 순간 upsert 가 겹치면 근사값). 없는 컬렉션 404, 본문 누락 422.
- 일반 키(전체 허용 포함)는 403 — 기존 키에 한 번에 지우는 능력을 새로 주지 않았다. 일반 키의 point 단건 삭제(`DELETE /v1/kb/{c}/items/{id}`)는 그대로.

**6) chat·analyze KB 주입** — `text` 없는 hit 은 주입하지 않는다(`kb_used[].hit_count` 는 주입한 hit 수). 미저장 컬렉션을 `kb_collections` 로 넘겨도 오류 없이 0건.

**7) 검색 캐시 세대** — `RESPONSE_CACHE_TTL>0` 일 때 검색 캐시 키에 컬렉션 세대 `kbgen:<name>`(Redis 정수)을 넣는다. 컬렉션 생성·삭제·upsert·point 삭제·필터 삭제가 끝날 때마다 세대가 오르므로, 쓰기 뒤에는 이전 검색 응답(본문 미저장으로 덮기 전 text, 지운 point)을 다시 읽지 않는다. 컬렉션 삭제 때도 세대 키는 지우지 않는다. 캐시 키 형식이 바뀌어 배포 직후 기존 검색 캐시는 한 번 모두 빗나간다(운영은 `RESPONSE_CACHE_TTL=0` 이라 영향 없음).

**접속 주소·TLS** — KB 는 `http://192.168.219.100:8000`(다른 프로젝트 `AI_API_BASE` 와 같은 LAN 평문 HTTP). OCR(§12)의 TLS `:8300` + 고정 인증서 방식과 **다르다** — OCR 진입점은 OCR 라우터 하나로 설계했다(task-013). 남은 위험: upsert 요청 본문(노트 조각)과 검색 질의가 LAN 구간을 평문으로 지난다(Qdrant·로그에는 남지 않는다). `api.미라클펭귄.com` 외부 경로에서도 `/v1/kb/*` 가 열려 있으므로 관리 키가 새면 외부에서 접두사 안 컬렉션을 지울 수 있다 — 필요하면 nginx 에서 `/v1/kb/secondbrain.` 외부 차단(OCR 의 `/v1/ocr/` 차단과 같은 방식, Ubuntu sudo)을 후속으로 건다.

**발급된 전용 키**(값은 기록하지 않는다):

| 키 project | allowed_collections | manage | 옮길 곳 |
|---|---|---|---|
| `thesecondbrain-kb-dev` | `["secondbrain.dev.*"]` | true | M2 `TheSecondBrain/.env` 의 `KB_API_KEY` |
| `thesecondbrain-kb-prod` | `["secondbrain.prod.*"]` | true | Ubuntu `/home/brownjeon/apps/thesecondbrain/shared/.env` 의 `KB_API_KEY` |

**알려진 한계**: ① 키별 라우트 범위가 없어 이 키로 `:8000` 의 chat·embed·analyze 도 부를 수 있다(OCR 키와 같음). ② ~~`/v1/chat` 의 `kb_collections` 는 키 범위를 검사하지 않는다~~ — task-015(2026-11-21)에서 검사 추가(§11.3). ③ upsert 의 `created_at` 재확인과 Qdrant 쓰기 사이, 생성 잠금(120초 만료)이 풀린 뒤의 창은 남는다 — 폭이 await 한 번이라 수용. ④ 자동 백업(task-011 Qdrant snapshot)에 벡터·메타가 포함된다(본문 없음).

---

## 10. Phase 2 Fine-tune 인프라

### 10.0 job 타임아웃은 하드 타이머가 아니다 (task-002 R3-#4, 2026-08-28)

`FINETUNE_MAX_RUNTIME_SECONDS`(기본 **21600 = 6h**, 2026-08-28 에 7200 에서 상향)는
**정밀 스케줄러가 아니라 backstop** 이다. `app/jobs.py` 의 `_refresh()` 가 **누군가 job 상태를
조회할 때만** 경과시간을 평가하고 초과 시 SIGTERM 한다. 아무도 `/v1/dataset/train` 을 조회하지
않으면 초과된 job 도 계속 돈다.

상향 근거(실측 학습시간 데이터 없음 — 손실 비대칭 기반 판단): M4 는 GPU 없는 단일 호스트라
qwen2.5:14b LoRA 3 epoch 이 2시간을 넘길 개연성이 크고, **오탐 SIGTERM 은 수 시간 학습을
파괴하고 반쪽 어댑터를 남기는** 반면 정탐 지연은 관리자가 수동 트리거하는 큐를 늦추는 것뿐이다.

### 10.1 학습 데이터셋 수신 디렉토리

M4 운영 기준 실제 경로: **`~/home-m4-api-run/data/trainset/`** (2026-08-28 정정)

구동 프로세스의 cwd 가 `~/home-m4-api-run` 이므로 상대경로 `./data/trainset` 은 여기로 풀린다.
환경변수 `DATASET_DIR` 로 재정의 가능 (`.env`).

> ⚠️ **2026-08-28 실측 드리프트 — 미해결(사용자 승인 필요)**
> 이 문서는 이전까지 `~/services/home-m4-api/data/trainset/` 을 실제 경로로 적고 그 근거로
> launchd plist 의 `WorkingDirectory` 를 들었다. **launchd 는 2026-08-19 에 폐기됐고**
> ([[task-001-deploy-automation-port-8000]]) 서비스는 `~/home-m4-api-run` 에서 돈다.
> 그 결과 기존 학습 데이터 `~/services/home-m4-api/data/trainset/trainset-2026-04-27.jsonl` 이
> **구동 중인 서비스에서 보이지 않는다**(run 쪽 trainset 에는 `.gitkeep` 만 있음).
> 필요하면 운영자가 파일을 `~/home-m4-api-run/data/trainset/` 으로 옮겨야 한다 — 파일 이동은
> 사용자 승인 사항이라 이번 조사에서는 실행하지 않았다.

```
data/
└── trainset/
    ├── trainset-2026-04-26.jsonl              # 통합 (legacy, 하위 호환)
    ├── trainset-2026-05-01-domestic.jsonl     # Phase P 이후: 국내 신호 분리
    └── trainset-2026-05-01-overseas.jsonl     # Phase P 이후: 해외 신호 분리
```

파일명 규칙 (Phase P 이후):
- `trainset-YYYY-MM-DD.jsonl` — 통합 (suffix 없음, 하위 호환)
- `trainset-YYYY-MM-DD-domestic.jsonl` — 국내 시장 (KIS 국내 6자리 종목)
- `trainset-YYYY-MM-DD-overseas.jsonl` — 해외 시장 (NAS:/NYS:/AMS: 등)

다른 이름·도메인 suffix 는 업로드 API가 422 로 거부.

### 10.2 POST /v1/dataset/upload

StockInvest export 파이프라인이 JSONL 파일을 HTTP 로 전송할 때 사용 (Option B).
scp 방식(Option A)과 선택적으로 사용 가능.

응답에 `domain` 필드 포함 — 파일명 suffix 기반으로 'domestic' / 'overseas' / null.

```bash
# 도메인별 업로드 (Phase P 이후 권장)
curl -X POST "${M4_API_URL}/v1/dataset/upload?overwrite=true" \
  -H "X-Admin-Token: ${ADMIN_TOKEN}" \
  -F "file=@/tmp/trainset-$(date +%F)-domestic.jsonl" | jq .
# {"ok":true,"filename":"trainset-YYYY-MM-DD-domestic.jsonl","domain":"domestic","size_bytes":...,"line_count":...}

curl -X POST "${M4_API_URL}/v1/dataset/upload?overwrite=true" \
  -H "X-Admin-Token: ${ADMIN_TOKEN}" \
  -F "file=@/tmp/trainset-$(date +%F)-overseas.jsonl" | jq .
```

인증: X-Admin-Token 필수. 일반 X-API-Key 로 접근 시 403.

### 10.3 모델 후보 평가

M4 에서 모델 pull 후 실행:
```bash
ollama pull llama3.1:8b
ollama pull qwen2.5:14b-instruct
ollama pull glm-4-9b-chat

cd ~/services/home-m4-api
python jobs/eval_models.py
# 결과: docs/model-eval/eval-YYYY-MM-DD.md
```

> **base 모델 업데이트 후보 (2026-06 기준)**: 현 default `qwen2.5:14b-instruct`(2024-09) 대비
> **Qwen3 14B 계열**이 추론·한국어에서 향상. 단 파인튜닝 base는 LoRA 툴체인 호환성·안정성이
> 우선이므로, `jobs/eval_models.py` 후보에 추가해 **실측 검증 후** `FINETUNE_DEFAULT_BASE_MODEL` 교체 권장.
> 즉시 변경은 비권장.

평가 항목: JSON 파싱 성공률 / 응답 키 정확도 / P50·P95 지연 / reasoning 길이 / EV 공식 언급률.
샘플 5종 정의: `jobs/eval_samples.py`

### 10.4 LoRA 학습 (데이터 도착 후)

#### 10.4.1 자동 트리거 (Phase R, 권장)

`POST /v1/dataset/train` 으로 비동기 fine-tune job 제출. 파일 기반 registry 가
`data/jobs/{job_id}.json` 에 상태 영속, subprocess Popen 으로 워커 실행.

```bash
# 데이터셋 업로드 후 즉시 학습 트리거
curl -X POST "${M4_API_URL}/v1/dataset/train" \
  -H "X-Admin-Token: ${ADMIN_TOKEN}" -H "Content-Type: application/json" \
  -d '{"dataset_filename":"trainset-2026-05-01-domestic.jsonl"}' | jq
# {"ok":true,"job_id":"abc123def456","status":"running","output_name":"analyst-domestic-2026-05-01"}

# 진행 상황 polling — log_tail 포함
curl -sH "X-Admin-Token: ${ADMIN_TOKEN}" \
  "${M4_API_URL}/v1/dataset/train/abc123def456" | jq

# 활성 job 목록
curl -sH "X-Admin-Token: ${ADMIN_TOKEN}" "${M4_API_URL}/v1/dataset/train" | jq

# 취소 (running) / 정리 (terminal)
curl -X DELETE -H "X-Admin-Token: ${ADMIN_TOKEN}" \
  "${M4_API_URL}/v1/dataset/train/abc123def456"
```

상태 머신: `queued → running → completed | failed | cancelled`

설정 (config.py — env 로 override 가능):
- `FINETUNE_DEFAULT_BASE_MODEL=qwen2.5:14b-instruct`
- `FINETUNE_DEFAULT_LORA_R=16` / `FINETUNE_DEFAULT_LORA_ALPHA=32`
- `FINETUNE_DEFAULT_EPOCHS=3` / `FINETUNE_DEFAULT_BATCH_SIZE=4`
- `FINETUNE_MAX_CONCURRENT_JOBS=1` (M4 GPU 부재 → 1개만 동시 실행)
- `FINETUNE_MAX_QUEUED=5` (Phase T — 한도 초과 시 큐에 적재, 그 이상은 429)
- `FINETUNE_MAX_RUNTIME_SECONDS=7200` (2h timeout, 초과 시 SIGTERM)
- `FINETUNE_FAKE_WORKER=false` (true 면 echo + sleep 으로 대체 — 테스트·개발용)

**Phase S 이후 — 학습 종료 후 자동 후처리**:
- subprocess 는 `scripts/finetune_and_register.sh` wrapper 호출
  - 1단계: `python jobs/finetune.py ...` (LoRA 학습)
  - 2단계: `python scripts/build_modelfile.py > Modelfile`
  - 3단계: `ollama create ${output_name} -f Modelfile`
  - 4단계: `ollama show ${output_name} --modelfile` (Phase T — 등록 후 가용성 검증)
- 단계 중 하나라도 실패하면 wrapper exit 0이 아니므로 registry 가 status='failed' 로 분류
- 알림 (옵셔널): `NOTIFY_TELEGRAM_TOKEN` + `NOTIFY_TELEGRAM_CHAT_ID` env 설정 시
  running → completed/failed/cancelled 전이마다 Telegram 메시지 송신.

**Phase T — 자동 큐잉**:
- `max_concurrent=1` 한도 초과 시 즉시 429 가 아닌 `status="queued"` 로 적재 (워커 미시작)
- 실행 중 job 종료 → `_start_next_queued()` 가 가장 오래 기다린 큐 항목을 자동 spawn
- 큐 깊이 한계는 `FINETUNE_MAX_QUEUED` (기본 5). 그 이상은 429
- queued 상태 job 도 cancel 가능 (PID 없으니 즉시 cancelled)
- StockInvest export 가 두 도메인 순차 trigger 시 **두 도메인 모두 학습됨** — 첫 번째 끝나면 두 번째 자동 시작

**Phase U — 코퍼스 가드 + 자동 버전 태그**:
- 데이터셋 라인 수 < `FINETUNE_MIN_DATASET_LINES` (기본 10) → 422 (학습 시작 안 함)
- 자동 derive 한 `output_name` 이 디스크에 이미 있으면 `-v2`, `-v3`, ... 자동 증가 (최대 v99)
- 명시적 `output_name` 지정 + 충돌 → 409 (운영자가 cleanup 후 재시도)
- 응답에 `dataset_lines` (코퍼스 크기) + `auto_versioned` (버전 자동 적용 여부) 필드 포함

**Phase V — overwrite 옵션 + Modelfile LABEL + 어댑터 목록 라우트**:
- `TrainRequest.overwrite=true` — 명시적 output_name 충돌 시 기존 어댑터 디렉토리 삭제 후 재학습 (auto-derive 모드는 무시 — `-v2` 사용)
- Modelfile 에 `LABEL trained_at=`, `LABEL dataset_lines=`, `LABEL base_model=`, `LABEL output_name=` 자동 주입 (wrapper 가 `build_modelfile.py` 에 인자 전달)
- `GET /v1/dataset/adapters` — 디스크의 학습 어댑터 + Modelfile LABEL 메타 조회 (X-Admin-Token)
  ```bash
  curl -sH "X-Admin-Token: $TOKEN" "$M4_API_URL/v1/dataset/adapters" | jq
  # {"adapters":[{"name":"analyst-domestic-2026-05-01","modelfile_labels":{
  #   "trained_at":"2026-05-01T03:15:42Z","dataset_lines":"547",...}}]}
  ```

**Phase W — 어댑터 cleanup + 노후 필터**:
- `GET /v1/dataset/adapters?older_than_days=N` — N일 이상 지난 어댑터만 반환 (cleanup 후보 추출)
- 응답 메타에 `age_days` 필드 포함 — 운영자가 mtime 직접 계산 안 해도 됨
- `DELETE /v1/dataset/adapters/{name}` — 단일 어댑터 디렉토리 삭제 (X-Admin-Token)

**Phase X — Archive 옵션 + Ollama 태그 자동 삭제**:
- `?archive=true` — 단순 삭제 대신 `data/models/archive/{name}.{ISO_TS}` 로 이동 (운영자 mv 로 복구 가능)
- `?delete_ollama=true` (기본값) — Ollama HTTP `DELETE /api/delete` 호출로 태그 자동 정리.
  실패해도 디스크 동작은 진행, 응답 `ollama_status: {deleted, error}` 포함
- archive/ 디렉토리는 `GET /v1/dataset/adapters` 응답에서 자동 제외

**Phase Y — Archive 목록 조회 + Restore**:
- `GET /v1/dataset/adapters/archive` — archive 디렉토리 항목 목록 + `original_name`, `archived_at`, `age_days`, Modelfile LABEL
- `POST /v1/dataset/adapters/restore` — archive 항목을 active 모델 풀로 복구 (X-Admin-Token)
  ```bash
  # archive 목록 확인
  curl -sH "X-Admin-Token: $TOKEN" "$M4_API_URL/v1/dataset/adapters/archive" | jq

  # 실수로 archive한 어댑터를 원래 이름으로 복구
  curl -X POST -H "X-Admin-Token: $TOKEN" \
    -H 'Content-Type: application/json' \
    -d '{"archived_name":"analyst-domestic-2026-05-01.20260501T141503Z"}' \
    "$M4_API_URL/v1/dataset/adapters/restore"

  # 새 이름으로 복구 (롤백 운영 시 권장 — 옛 이름과 충돌 회피)
  curl -X POST -H "X-Admin-Token: $TOKEN" \
    -H 'Content-Type: application/json' \
    -d '{"archived_name":"...","target_name":"analyst-domestic-rollback","overwrite":false}' \
    "$M4_API_URL/v1/dataset/adapters/restore"
  ```
- 복구 후 Ollama 태그는 자동 등록 안 됨 — `ollama create <name> -f Modelfile` 재실행 필요

**Phase Z — 일괄 cleanup·archive 정리·다운로드·LABEL 재생성**:
- `POST /v1/dataset/adapters/cleanup` — `older_than_days` 초과 활성 어댑터 일괄 archive/delete (cron 친화적)
  ```json
  {"older_than_days": 30, "action": "archive", "delete_ollama": true}
  ```
- `POST /v1/dataset/adapters/archive/cleanup` — archive 디렉토리에서 60일+ 항목 영구 삭제
  ```json
  {"older_than_days": 60}
  ```
- `GET /v1/dataset/adapters/{name}/download` — tar.gz 스트리밍 다운로드 (200MB 한도, 초과 시 413)
  ```bash
  curl -sH "X-Admin-Token: $TOKEN" \
    -o "analyst-domestic-2026-05-01.tar.gz" \
    "$M4_API_URL/v1/dataset/adapters/analyst-domestic-2026-05-01/download"
  ```
- Restore 시 `target_name`이 archive base와 다르면 Modelfile `LABEL output_name=` 자동 갱신 (응답 `label_rewritten: true`)

**일일 cron 예시 (운영 자동화)**:
```bash
# 매일 03:30 KST — 30일+ archive, 60일+ archive 영구 삭제
curl -X POST "$M4_API_URL/v1/dataset/adapters/cleanup" \
  -H "X-Admin-Token: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"older_than_days":30,"action":"archive","delete_ollama":true}'
curl -X POST "$M4_API_URL/v1/dataset/adapters/archive/cleanup" \
  -H "X-Admin-Token: $TOKEN" -H 'Content-Type: application/json' \
  -d '{"older_than_days":60}'
```
  ```bash
  # 30일 이상 어댑터 archive 후 Ollama 태그까지 자동 정리
  curl -sH "X-Admin-Token: $TOKEN" \
    "$M4_API_URL/v1/dataset/adapters?older_than_days=30" \
    | jq -r '.adapters[].name' \
    | while read name; do
        curl -X DELETE -H "X-Admin-Token: $TOKEN" \
          "$M4_API_URL/v1/dataset/adapters/${name}?archive=true&delete_ollama=true"
      done
  ```

#### 10.4.2 CLI 직접 실행 (디버깅·고급 파라미터)

```bash
# 별도 venv 생성 (운영 venv 와 분리)
python -m venv .venv-finetune
source .venv-finetune/bin/activate
pip install -r requirements-finetune.txt

python jobs/finetune.py \
  --base_model Qwen/Qwen2.5-14B-Instruct \
  --dataset "./data/trainset/trainset-2026-05-01-domestic.jsonl" \
  --output_dir ./data/models/analyst-domestic-v1 \
  --lora_r 16 --lora_alpha 32 \
  --epochs 3 --batch_size 4
```

학습 후 val_loss.csv 가 `output_dir` 에 생성됨.

### 10.5 Modelfile 빌드 절차

LoRA 어댑터를 Ollama 모델로 등록:
```bash
cd ~/services/home-m4-api

# SYSTEM_PROMPT 인라인 주입 + Modelfile 생성
python scripts/build_modelfile.py \
  --base_model qwen2.5:14b \
  --adapter /models/analyst-lora-v1 \
  > Modelfile

# Ollama 모델 등록
ollama create analyst-v1 -f Modelfile

# 확인
ollama list | grep analyst
```

템플릿: `templates/Modelfile.analyst` (플레이스홀더: `{{BASE_MODEL}}`, `{{ADAPTER_PATH}}`, `{{SYSTEM_PROMPT}}`).

---

---

## 11. Phase 3: /v1/chat RAG 주입

> `docs/llm-knowledge-base-spec.md §5 Phase 3` 구현. `/v1/analyze/*` 의 KB 자동 주입 패턴을 `/v1/chat` 에 이식.

### 11.1 동작 방식

세 가지 케이스에 따라 RAG 주입 여부가 결정된다:

| 케이스 | 조건 | 동작 |
|---|---|---|
| 명시 | 요청에 `kb_collections` 포함 | 해당 컬렉션으로 검색 + 주입 |
| 자동 | `CHAT_KB_AUTO_AUGMENT=true` + `CHAT_KB_DEFAULT_COLLECTIONS` 설정 | 마지막 user 메시지를 query 로 default 컬렉션 검색 + 주입 |
| 미주입 | 위 두 조건 모두 해당 없음 | Phase 1 SYSTEM_PROMPT 만 적용 (기존 동작 유지) |

자동 augment 기본값은 `false` — 운영자가 명시적으로 켜야 활성화. 기존 StockInvest 클라이언트는 영향 없음.

### 11.2 환경변수

| 환경변수 | 기본값 | 설명 |
|---|---|---|
| `CHAT_KB_AUTO_AUGMENT` | `false` | `true` 로 설정 시 명시 미지정 요청에 default 컬렉션 자동 검색 |
| `CHAT_KB_DEFAULT_COLLECTIONS` | `` (빈 문자열) | 자동 검색 대상 컬렉션 (콤마 구분). 예: `signals.stockinvest,news.macro` |
| `CHAT_KB_MAX_CONTEXT_CHARS` | `4000` | 주입 컨텍스트 최대 문자 수 (≈ 토큰 1,500). 초과 시 score 상위 hits 우선 보존 |

### 11.3 요청·응답 스키마 변경

**추가 요청 필드** (기존 필드 무변경, 옵션):
```json
{
  "model": "llama3",
  "messages": [...],
  "options": {"temperature": 0.3},
  "kb_collections": ["signals.stockinvest", "news.macro"],
  "kb_top_k": 3
}
```

**추가 응답 필드** (`kb_used` — 빈 배열도 항상 포함):
```json
{
  "model": "llama3",
  "message": {"role": "assistant", "content": "..."},
  "eval_count": 42,
  "total_duration_ms": 1200,
  "kb_used": [
    {"collection": "signals.stockinvest", "hit_count": 3},
    {"collection": "news.macro", "hit_count": 2}
  ]
}
```

존재하지 않는 컬렉션은 `{"collection": "...", "hit_count": 0, "error": "not_found"}` — 분석 차단 없음.

**키 범위 검사(task-015, 2026-11-21)** — 명시 `kb_collections` 와 자동 augment 기본 컬렉션 모두 호출 키의 `allowed_collections` 로 검사한다(`/v1/analyze/*` 와 같은 규칙). 범위 밖 컬렉션은 **검색하지 않고** `{"collection": "...", "hit_count": 0, "error": "forbidden"}` 로 표시하며 채팅은 200 으로 계속된다(403 아님). 서버 stderr 에 `chat.kb_forbidden key_id=<해시12> collection='<이름>'` WARNING 한 줄이 남는다(키 원문·질의·본문 없음). 전체 허용(`*`) 키는 이전과 같다.

### 11.4 컨텍스트 주입 위치

KB 검색 결과는 system 메시지 content 끝에 `## 참고 컨텍스트` 섹션으로 append:

```
(기존 SYSTEM_PROMPT 내용)

## 참고 컨텍스트
[signals.stockinvest]
- BTC 매수 RSI=28 EV+0.45% / 실제+1.20% / 적중
- ETH 매수 RSI=31 EV+0.30% / 실제+0.50% / 적중
[news.macro]
- ## FOMC 0.25% 인상 결정...
```

### 11.5 토큰 한도 정책

- `CHAT_KB_MAX_CONTEXT_CHARS=4000` (기본, ≈ 토큰 1,500)이 컨텍스트 총 문자 상한
- 컬렉션별 hit 을 score 내림차순으로 누적하다가 상한 초과 직전에 중단
- 첫 hit 이 이미 상한을 넘어도 포함 (최소 1건 보장)
- 목표: 전체 프롬프트가 모델 컨텍스트 길이의 70% 이내 (8K 모델이면 ≈ 5,600 토큰 안전)

### 11.6 호출 예시

**명시 kb_collections 방식** (StockInvest 측이 직접 컬렉션 지정):
```bash
curl -sX POST http://192.168.219.100:8000/v1/chat \
  -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "llama3",
    "messages": [
      {"role": "user", "content": "[종목 005930] RSI=32 EMA20>EMA60 매수 평가해줘"}
    ],
    "options": {"temperature": 0.3},
    "kb_collections": ["signals.stockinvest", "news.kr_market"],
    "kb_top_k": 3
  }'
```

**자동 augment 방식** (운영자가 서버 env 설정, 클라이언트 코드 무수정):
```bash
# .env 에 추가
CHAT_KB_AUTO_AUGMENT=true
CHAT_KB_DEFAULT_COLLECTIONS=signals.stockinvest,news.macro
CHAT_KB_MAX_CONTEXT_CHARS=4000

# StockInvest 기존 호출 그대로 — 서버에서 자동 주입
curl -sX POST http://192.168.219.100:8000/v1/chat \
  -H "X-API-Key: $KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"llama3","messages":[{"role":"user","content":"..."}],"options":{"temperature":0.3}}'
```

### 11.7 롤백

Phase 3 는 독립 롤백 가능:
- `CHAT_KB_AUTO_AUGMENT=false` (기본) + 클라이언트가 `kb_collections` 안 보내면 RAG 미동작
- 완전 제거하려면 `app/routes/chat.py` 의 KB 블록을 no-op 으로 변경 → 1개 조건문 비활성

---

## 12. OCR 전용 엔드포인트 (task-013, Apple Vision)

TheSecondBrain(세컨드브레인) Phase 1a-S2 추출 워커가 부르는 **이미지 OCR**. 계약 정본은
`TheSecondBrain/docs/phase0/p0-3-ocr-endpoint-contract.md` v1 이고, 이 절은 home-m4-api 쪽 구현 요약이다.
숫자 상한은 계약의 **초기값**이며 M4 실측 뒤 확정한다.

### 12.1 구조 — :8000 과 분리된 OCR 전용 진입점

| 항목 | 값 |
|---|---|
| 진입점 | `app/ocr_main.py`(라우터는 OCR 하나) → `python -m app.ocr_server`(uvicorn 을 코드로 기동) |
| 포트 | **8300, TLS 만**(인증서·키가 없으면 기동 거부, 최소 TLS 1.2). 평문 `:8000`·외부 `api.미라클펭귄.com` 에는 OCR 라우트가 없다(404) |
| 인증 | 기존 `X-API-Key`(분당·일 상한·계량 공유). TheSecondBrain **OCR 전용 키** 1개. 키별 라우트 범위 기능은 없다 — 이 키로 `:8000` 의 다른 기능도 부를 수 있다(계약 §3-3 남은 위험) |
| 출발 주소 | `OCR_ALLOWED_CLIENT_IPS`(기본 loopback, 운영 `127.0.0.1,::1,125.177.194.26`). `request.client.host` 만 본다 — `proxy_headers=False`·`forwarded_allow_ips=[]` 라 `X-Forwarded-For` 위조가 통하지 않는다 |
| 엔진 | `tools/ocr-helper/ocr-helper.swift` 를 요청마다 argv 로 실행(셸 없음), 이미지는 **표준 입력**. `VNRecognizeTextRequest` · `accurate` · `ko-KR`,`en-US` · 언어 교정 끔 · 자동 감지 끔 · EXIF 방향 반영(P0-3 실측과 같은 값) |
| 도우미 배치 | 저장소 밖 `~/.local/share/home-m4-api/ocr-helper/ocr-helper-<소스sha12>` + `.sha256` + `current` 링크(`scripts/build-ocr-helper.sh`). 서버는 실행 전 sha256 을 대조하고 파일 stat 이 바뀌면 다시 해시한다 |
| 인증서 | `~/.config/home-m4-api-ocr-tls/ocr-server.{crt,key}`(0700/0600, `scripts/ocr-tls-cert.sh`). OCR 전용 자체 서명 EC P-256, SAN `IP:192.168.219.100,IP:127.0.0.1`, 825일. 키 서버(`_sbkms`) CA 재사용 금지, mTLS 없음 |
| 기동·감시 | `scripts/ocr-service.sh start|stop|restart|check|ensure` — PID 파일로만 종료(명령줄 `-m app.ocr_server` 확인). `start` 는 포트 리슨 PID 를 먼저 확인(우리 서버면 PID 파일 복구 후 정리, 아니면 실패)하고, 성공 = 새 PID 생존 + 그 PID 리슨 + `/health` 200. 수명 주기는 OCR 전용 잠금(`~/.local/state/home-m4-api/ocr-service.lock.d`)으로 직렬화 — `:8000` 의 `.deploy.lock.d` 는 잡지 않고 보기만 한다. `ensure` 는 HTTP 응답이 오면(503 포화 포함) 살아 있음, 연결·TLS 실패·시간 초과가 연속 2회이거나 프로세스가 없을 때만 재기동, 전체 55초 상한. 로그 `~/ai-api-local-logs/ocr-{stdout,stderr}.log` |

### 12.2 요청·응답

```bash
curl --cacert ~/.config/home-m4-api-ocr-tls/ocr-server.crt \
  -H "X-API-Key: $OCR_KEY" -H "X-Request-Id: 01JDXXXXXXXXXXXXXXXXXXXXXX" \
  -H "Content-Type: application/octet-stream" --data-binary @image.jpg \
  https://192.168.219.100:8300/v1/ocr/image
```

- 요청 1건 = 이미지 1장, 원 바이트 본문, `Content-Length` 필수(청크 전송 거부), `X-Request-Id` `^[A-Za-z0-9-]{26,36}$` 필수,
  `X-OCR-Deadline-Ms` 선택(서버 상한을 줄이기만 한다).
- 성공 200: `schema_version`·`request_id`·`engine`(+`helper_version`)·`image`·`lines[{index,text,confidence,box{x,y,w,h}}]`·
  `line_count`·`notices`(0줄이면 `["NO_TEXT"]`)·`timing_ms{queue,recognize,total}`. `box` 는 0~1 정규화·**왼쪽 위 원점**.
- 모든 응답(오류·401·403·404 포함) `Cache-Control: no-store`.

### 12.3 처리 순서와 상한

| 순서 | 검사 | 실패 |
|---|---|---|
| ① | 출발 주소 허용 목록(인증보다 먼저) | 403 `ocr_forbidden_origin` |
| ② | `X-API-Key` | 401 / 429 `rate limit exceeded` |
| ③ | `X-Request-Id`·`Content-Length`(0·없음·청크)·`X-OCR-Deadline-Ms` | 400 `ocr_bad_request` |
| ③ | 본문 20MB(`OCR_MAX_BODY_BYTES`) | 413 `ocr_image_too_large` |
| ④ | 처리 슬롯 동시 2(`OCR_MAX_CONCURRENCY`), 대기 10초(`OCR_QUEUE_WAIT_SECONDS`) — **본문을 읽기 전에** 잡는다 | 503 `ocr_busy` + `Retry-After` |
| ⑤ | 본문 수신 전체 10초(`OCR_UPLOAD_TIMEOUT_SECONDS`) | 408 `ocr_upload_timeout` |
| ⑥ | 매직 바이트 JPEG·PNG·HEIC/HEIF·WebP·TIFF | 415 `ocr_unsupported_format` |
| ⑦ | 도우미: 헤더로 긴 변 12,000·60MP 검사(디코드 전) | 422 `ocr_image_dimensions_exceeded` |
| ⑦ | 도우미: 디코드 실패 | 422 `ocr_image_undecodable` |
| ⑦ | 처리 20초(`OCR_PROCESS_TIMEOUT_SECONDS`) 초과 → **프로세스 그룹 SIGKILL** | 504 `ocr_timeout` |
| ⑦ | Vision 오류·기타 비정상 종료·출력 계약 위반(필드·범위·줄 수 5,000) | 500 `ocr_engine_error` |
| ⑦ | 도우미 없음·sha256 불일치·실행 실패 | 503 `ocr_unavailable` |

`408 ocr_upload_timeout`·`403 ocr_forbidden_origin` 은 계약 v1 §5-3 표에 없는 식별자다(C1 지적 반영으로 추가) —
앱 쪽은 408 을 "대기", 403 을 `CONFIG/FORBIDDEN_ORIGIN` 으로 다루면 된다.

도우미 종료 코드: `0` 성공 · `10` 디코드 실패 · `11` 형식 · `12` 픽셀 상한 · `20` Vision 오류 · (`2` 인자 · `13` 입력 상한 · `21` 자체 시험 불일치 · `30` 내부).
도우미는 `--max-seconds`(서버 상한 + 5초)로 스스로도 끝난다(서버가 비정상 종료해도 남지 않게).

### 12.4 저장·로그

- 처리기는 아무것도 저장하지 않는다(디스크 임시 파일 없음, Redis·Qdrant 쓰기 없음, 응답 캐시 미적용).
- 요청당 로그 1줄(`ocr.request …`): `request_id`·`key_id`·상태·`error`·형식·크기(1MB 구간)·픽셀·`lines` 수·`timing`·종료 코드·동시 실행 수.
  인식 글자·좌표·신뢰도·이미지·파일명·출발 주소는 남기지 않는다. 도우미 표준 오류는 버린다(DEVNULL). uvicorn 접근 로그는 끔.
- 도우미 표준 출력은 읽는 중에 8MB 상한을 넘으면 그룹 SIGKILL + 500 `ocr_engine_error`. 처리 중 클라이언트가 끊기면 도우미 그룹을
  종료하고 슬롯을 바로 돌려준다(로그 `status=499 error=ocr_client_disconnected`).
- 계량(`metr:*`)은 기존 그대로 라우트 템플릿·`key_id`·상태 등급·지연만.

### 12.5 상태 확인

- `GET /health` — 인증 없음(앱 쪽 회로 차단 재개 확인용).
- `GET /health/deep` — 인증 없음, **출발 주소 허용 목록 적용**(허용 밖 403 `ocr_forbidden_origin`).
  `{"redis": bool, "ocr": {"helper_present", "helper_version", "helper_sha256_ok"}}`. Vision 은 돌리지 않는다.
  (계약 §8 의 "`/health/deep` 에 ocr 추가"는 `:8000` 이 아니라 **OCR 진입점의** `/health/deep` 이다 — `:8000` 앱은 OCR 을 모른다.)
- `POST /admin/ocr/self-test` — `X-Admin-Token` + 출발 주소 허용. 도우미가 메모리 안에서 합성 글자를 그려 실제 Vision 으로 읽고
  `{ok, expected, matched, line_count, helper_version, timing_ms}` 만 돌려준다(글자 원문 없음).

### 12.6 운영 반영(사용자 승인 뒤, 운영 변경 1~6)

1. M4: `bash scripts/ocr-tls-cert.sh`(1회) → 출력된 SHA-256 지문과 `ocr-server.crt` 를 TheSecondBrain 앱 고정값으로 전달.
2. 배포 스크립트(M4 쪽)·워치독이 `scripts/build-ocr-helper.sh`·`scripts/ocr-service.sh` 를 부르도록 추가 — 적용 전 원본 대조·diff·되돌리기는
   [`docs/ocr-ops-patches.md`](ocr-ops-patches.md). OCR 실패는 `:8000` 을 롤백하지 않고 `>>> OCR OK …` / `!!! OCR …` 로 따로 남긴다.
   `build-ocr-helper.sh` 는 새 도우미의 자체 시험이 통과한 뒤에만 `current` 링크를 바꾼다.
3. 외부 nginx 에 `/v1/ocr/` 차단(이중 방어). 4. OCR 전용 키 발급(키 값은 사용자가 `.env` 로 옮김).

**인증서 교체**(만료 825일 전): `bash scripts/ocr-tls-cert.sh --rotate`(새 키·인증서를 임시 경로에 만들어 쌍 일치·SAN·만료를 검증한 뒤에만
구본을 날짜 붙여 보관하고 승격 — 실패하면 구본 그대로) →
`bash scripts/ocr-service.sh restart` → 같은 시점에 앱의 고정 인증서 교체. 만료일은 `openssl x509 -in … -noout -enddate`.

---

## 변경 이력

| 날짜 | 변경 |
|---|---|
| 2026-04-26 | 초기 작성 — 골격 단계 기준. §2 모델 매트릭스·§4.3 실패 카탈로그·§7 실측은 B-1 검증 후 채움 |
| 2026-04-26 | §9 RAG 추가 (Qdrant + nomic-embed-text Phase 1) — 컬렉션 명명, 운영, 검증 체크리스트 |
| 2026-04-26 | KB default 모델 `nomic-embed-text` → `bge-m3` 교체 (한국어 검색 collapse 검증으로 확인). §2.2 임베딩 모델 표·§9.1 인프라·§9.2 모델 선택 원칙 갱신 |
| 2026-04-26 | B-7 Phase 2 KB 자동 주입 — `/v1/analyze/*` 에 `kb_collections`/`kb_top_k` 파라미터. §9.4 자동 주입 흐름 추가 |
| 2026-04-27 | §10 Phase 2 Fine-tune 인프라 추가 — dataset 수신 디렉토리, POST /v1/dataset/upload, 모델 평가, LoRA 학습, Modelfile 빌드 절차 |
| 2026-04-27 | §11 Phase 3 /v1/chat RAG 주입 — 명시·자동 두 방식, 환경변수, 토큰 한도 정책, 호출 예시 |
| 2026-10-28 | §9.8 뉴스 수집 `POST /v1/news/fetch` 계약 추가 — task-009 `mode`(ingest·peek)·응답 `items`·KB payload 출처 메타, `source_url` 이름 이중 의미 주의 |
| 2026-11-20 | §9.9 범위 키의 컬렉션 관리·본문 미저장·필터 삭제(task-014) — `manage_collections` 키, 컬렉션·upsert `store_text`, 검색 `text` 생략, `delete-by-filter`, 접속·TLS 와 전용 키 2개 |
| 2026-11-20 | §12 OCR 전용 엔드포인트(task-013) — 별도 TLS 포트 8300 진입점·Swift 도우미(표준 입력)·처리 순서와 상한·로그 규칙·상태 확인·인증서 교체 |
| 2026-11-21 | §11.3 `/v1/chat` 의 `kb_collections`·자동 augment 기본 컬렉션에 키 `allowed_collections` 범위 검사(task-015) — 범위 밖은 `error:"forbidden"`, 채팅은 계속. §9.9 알려진 한계 ② 해소 |
