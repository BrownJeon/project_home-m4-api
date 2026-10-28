from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# task-007: RSS fetch 용 서비스 식별 UA. 라이브러리 기본값(python-httpx/…)은 CNBC 가 403 으로 막는다.
NEWS_FETCH_USER_AGENT_DEFAULT = "home-m4-api/1.0 (+rss-fetch)"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "info"

    admin_token: str = ""
    # task-006: 읽기 전용 관측 토큰(X-Observer-Token). ADMIN_TOKEN 과 별개 값이어야 한다.
    # 비어 있으면 /observe/* 는 503 — 기존 기능에는 영향 없음.
    observer_token: str = ""

    ollama_base: str = "http://localhost:11434"
    # 기본 chat/generate 모델 — 구 llama3(8B 초판, context 8K) 대비 context 128K·추론/JSON 개선.
    # M4에 `ollama pull llama3.1:8b` 선행 필수 (미설치 시 추론 라우트 502).
    ollama_default_chat_model: str = "llama3.1:8b"
    ollama_default_embed_model: str = "nomic-embed-text"

    redis_url: str = "redis://localhost:6379/0"

    # task-002 R1: Ollama read 타임아웃 연산별 계층화.
    # 단일 300초 공유값이 (a) 긴 chat 을 끊고 (b) 짧아야 할 /api/tags 를 300초 매달리게 해
    # /health/deep·워치독 관측성을 망가뜨렸다. 연산 성격별로 분리한다.
    # 메타데이터 조회(/api/tags). 여기서 오래 걸리면 Ollama 가 먹통인 것 — 빨리 실패해야 한다.
    ollama_read_timeout_tags: float = 15.0
    # 임베딩(/api/embeddings). 실 부하는 짧지만 bge-m3(1.2GB) 콜드 로드가 꼬리.
    ollama_read_timeout_embed: float = 60.0
    # 생성(/api/chat, /api/generate). VoiceVault 실측 최대 성공 220.9초 + 동일 프롬프트 6배 변동.
    ollama_read_timeout_chat: float = 600.0
    # 유지보수 API(/api/delete). 모델 blob unlink — 짧지만 42GB 급에서 튈 수 있다.
    ollama_read_timeout_admin: float = 30.0
    # 클라이언트가 X-LLM-Read-Timeout 헤더로 요청할 수 있는 read 타임아웃 상한.
    # 클라이언트가 무한 예산으로 공유서버 슬롯을 점유하지 못하게 하는 안전장치.
    llm_read_timeout_max: float = 900.0

    # Qdrant — Knowledge Base 벡터 DB. docker-compose 의 host port와 일치.
    qdrant_url: str = "http://localhost:6333"
    # task-002 R3-#7: 미지정 시 qdrant-client 는 httpx 기본값 5초(connect/read/write/pool 전부)를
    # 그대로 쓴다. /v1/kb/{c}/upsert 는 최대 200 point × 1024차원을 한 번에 밀어넣어 5초를 넘길 수 있다.
    # /health/deep 의 kb.ping() 은 이 값과 무관하게 kb.py 에서 5초로 별도 제한한다.
    qdrant_timeout: int = 30
    # KB 기본 임베딩 모델 — 한국어 RAG 우수(다국어), 1024차원, 1.2GB.
    # 영어 전용 컬렉션은 생성 시 model="nomic-embed-text" 명시 (가볍고 빠름).
    # 정책: 컬렉션별 모델은 영구 고정. 변경 시 신규 컬렉션 + 재인덱싱 필수.
    kb_default_embed_model: str = "bge-m3"
    kb_default_top_k: int = 5

    default_rate_limit_per_min: int = 60
    default_rate_limit_per_day: int = 10000

    response_cache_ttl: int = 0

    # Phase 1: /v1/chat 시스템 프롬프트 자동 주입 (spec §9.2 롤백 대비).
    # False 로 설정하면 inject_system_prompt 가 no-op → 즉시 롤백 가능.
    chat_system_prompt_injection: bool = True

    # Phase 2: Fine-tune 학습 데이터셋 수신 디렉토리.
    # task-002(2026-08-28) 정정: launchd 는 2026-08-19 에 폐기됐다. 구동 프로세스의 cwd 는
    # ~/home-m4-api-run 이므로 이 상대경로는 ~/home-m4-api-run/data/trainset/ 으로 풀린다.
    # (구 문서가 적던 ~/services/home-m4-api/data/trainset/ 이 아니다 — 그쪽에 남은
    #  trainset-2026-04-27.jsonl 은 현재 구동 서비스에서 보이지 않는다. docs/local-llm.md §10.1 경고 참조)
    dataset_dir: str = "./data/trainset"
    # Phase 2.1: Dataset 업로드 안전장치 (B-7 검토 시 추가).
    # 한 파일당 최대 크기 (MB). 초과 시 413. 디스크 고갈 방어.
    dataset_max_size_mb: int = 50
    # 업로드 허용 content-type 화이트리스트. 빈 문자열은 검증 우회.
    # multipart 업로드는 보통 application/octet-stream 또는 text/plain 으로 옴.
    dataset_allowed_content_types: str = "application/jsonl,application/x-ndjson,application/octet-stream,text/plain,text/x-ndjson,"

    @property
    def dataset_allowed_content_types_set(self) -> set[str]:
        """dataset_allowed_content_types 콤마 구분 → set. 빈 항목 허용 (헤더 없음 케이스)."""
        return {t.strip() for t in self.dataset_allowed_content_types.split(",")}

    # Phase 3: /v1/chat RAG 자동 주입 설정 — docs/local-llm.md §11 참조.
    # chat_kb_auto_augment: true 일 때 kb_collections 미지정 요청에 대해
    # 마지막 user 메시지를 query 로 default 컬렉션에서 자동 검색·주입.
    # 기본 false — 후방 호환 보수적. 운영자가 명시적으로 켜야 활성화.
    chat_kb_auto_augment: bool = False
    # 콤마 구분 컬렉션 목록 (예: "signals.stockinvest,news.macro").
    # chat_kb_auto_augment=true 일 때만 사용. 비어 있으면 자동 주입 안 됨.
    chat_kb_default_collections: str = ""
    # 컨텍스트 최대 문자 수 (≈ 토큰 1,500). 초과 시 score 상위 hits 우선 보존.
    # 모델 컨텍스트 길이의 약 70% 안전 한도에 대응.
    chat_kb_max_context_chars: int = 4000

    # Phase 3.5: chat 응답 content 가 JSON 객체 ({...}) 로 시작하는 경우
    # 매칭 닫는 중괄호 이후 꼬리(설명문 등) 자동 절단. 7B~8B 로컬 LLM 비결정성 방어.
    # OFF 시 sanitize 우회 — 디버깅·롤백용. docs/local-llm.md spec §1.5 참조.
    chat_sanitize_json_tail: bool = True

    @property
    def chat_kb_default_collections_list(self) -> list[str]:
        """chat_kb_default_collections 을 list[str] 로 반환. 빈 값 필터링."""
        if not self.chat_kb_default_collections:
            return []
        return [c.strip() for c in self.chat_kb_default_collections.split(",") if c.strip()]

    # Phase R: Fine-tune job registry — `/v1/dataset/train` 비동기 트리거.
    # subprocess + 파일 기반 registry (Redis/RQ 의존 없음).
    finetune_jobs_dir: str = "./data/jobs"
    finetune_log_dir:  str = "./data/jobs/logs"
    # 기본 학습 파라미터 — TrainRequest 에서 미지정 시 적용.
    finetune_default_base_model:  str = "qwen2.5:14b-instruct"
    finetune_default_lora_r:      int = 16
    finetune_default_lora_alpha:  int = 32
    finetune_default_epochs:      int = 3
    finetune_default_batch_size:  int = 4
    # M4는 GPU 없는 단일 호스트 → 동시 1개만 허용. 초과 시 큐 진입.
    finetune_max_concurrent_jobs: int = 1
    # 큐 깊이 한계 — 초과 시에만 429 (Phase T 자동 큐잉).
    finetune_max_queued: int = 5
    # 단일 job 타임아웃 (초). 초과 시 SIGTERM.
    # task-002 R3-#4 (2026-08-28): 7200(2h) → 21600(6h). "짧은 작업 기준 기본값" 계열로 판정.
    # 근거 (3가지, 실측 학습시간 데이터는 없음 — 비대칭 손실 기반 판단):
    #   (a) M4 는 GPU 없는 단일 호스트라 qwen2.5:14b LoRA 3 epoch 가 2h 를 넘길 개연성이 크다
    #   (b) 오탐 SIGTERM 은 수 시간 학습을 파괴하고 반쪽 어댑터를 남기는 반면,
    #       정탐 지연은 관리자가 수동 트리거하는 큐를 늦추는 것뿐이다 (손실이 비대칭)
    #   (c) 이 값은 하드 타이머가 아니라 jobs.py _refresh() 폴링 시점에만 평가되는 backstop 이다.
    #       정밀 스케줄러가 아니라 backstop 이므로 넉넉해야 한다.
    finetune_max_runtime_seconds: int = 21600
    # Phase U: 학습 코퍼스 최소 크기. dataset 유효 JSONL 라인 수가 이 미만이면 422.
    finetune_min_dataset_lines: int = 10
    # 테스트·개발용 fake worker — `bash -c "echo ... && sleep 1"` 류로 대체.
    # ENV M4_FINETUNE_FAKE_WORKER=1 시 실제 finetune.py 대신 echo subprocess 실행.
    finetune_fake_worker: bool = False

    # Phase D: 시장 컨텍스트 캐시 + 뉴스 fetch 설정
    market_context_cache_ttl: int = 1800  # Redis TTL (초), 기본 30분
    news_fetch_max_items: int = 20
    news_kr_rss_url: str = "https://www.yna.co.kr/rss/economy.xml"
    # task-007: 기존 Dow Jones RSSMarketsMain 은 2025-01-27 이후 갱신이 멈췄다(2026-10-28 실측).
    # CNBC Top News — 항목 수가 많아(limit 20 충족) 3일 조회 창에 충분한 건수가 쌓인다.
    # 환경변수 NEWS_US_RSS_URL 로 덮어쓸 수 있다(운영 .env 에 값이 있으면 이 기본값은 무시된다).
    news_us_rss_url: str = "https://www.cnbc.com/id/100003114/device/rss/rss.html"
    # RSS 요청 User-Agent. 환경변수 NEWS_FETCH_USER_AGENT 로 덮어쓰기, 빈 값·공백이면 기본값.
    news_fetch_user_agent: str = NEWS_FETCH_USER_AGENT_DEFAULT

    @field_validator("news_fetch_user_agent")
    @classmethod
    def _news_ua_blank_to_default(cls, v: str) -> str:
        v = (v or "").strip()
        return v or NEWS_FETCH_USER_AGENT_DEFAULT


@lru_cache
def get_settings() -> Settings:
    return Settings()
