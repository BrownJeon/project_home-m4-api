from functools import lru_cache
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# task-007: RSS fetch 용 서비스 식별 UA. 라이브러리 기본값(python-httpx/…)은 CNBC 가 403 으로 막는다.
NEWS_FETCH_USER_AGENT_DEFAULT = "home-m4-api/1.0 (+rss-fetch)"

# task-008: 시장별 RSS 피드 목록 기본값(쉼표 구분). 2026-10-28 앱과 같은 httpx 설정으로 4개 모두 200 확인.
# Nasdaq Markets 는 이 클라이언트로 15초 ReadTimeout 이라 대체 1순위 Bloomberg Markets 로 교체했다.
# MarketWatch·Bloomberg 는 공개 주소가 301 이라 최종 주소(https)를 직접 쓴다.
NEWS_US_RSS_URLS_DEFAULT = ",".join([
    "https://www.cnbc.com/id/100003114/device/rss/rss.html",  # CNBC Top News
    "https://feeds.content.dowjones.io/public/rss/mw_topstories",  # MarketWatch Top Stories
    "https://www.bloomberg.com/feeds/markets/news.rss",  # Bloomberg Markets
    "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EGSPC&region=US&lang=en-US",  # Yahoo ^GSPC
])
NEWS_KR_RSS_URLS_DEFAULT = "https://www.yna.co.kr/rss/economy.xml"  # 연합뉴스 경제


def split_url_list(raw: str) -> list[str]:
    """쉼표 구분 URL 문자열 → 공백 제거·빈 값 제외·중복 제거(첫 등장 순서 유지)."""
    seen: dict[str, None] = {}
    for part in (raw or "").split(","):
        url = part.strip()
        if url:
            seen.setdefault(url, None)
    return list(seen)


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
    # task-008: 시장별 여러 피드(쉼표 구분). 실제로 쓸 목록은 news_rss_urls(market) 로만 얻는다.
    # 복합 타입(list[str])은 pydantic-settings 가 환경변수를 JSON 으로 파싱하려 해 문자열로 둔다.
    news_us_rss_urls: str = NEWS_US_RSS_URLS_DEFAULT
    news_kr_rss_urls: str = NEWS_KR_RSS_URLS_DEFAULT
    # deprecated(task-008) — 단일 URL 옛 변수. 환경에 명시돼 있고 새 변수가 없을 때만 그 값 하나를 쓴다.
    # task-007: 기존 Dow Jones RSSMarketsMain 은 2025-01-27 이후 갱신이 멈췄다(2026-10-28 실측).
    news_kr_rss_url: str = "https://www.yna.co.kr/rss/economy.xml"
    news_us_rss_url: str = "https://www.cnbc.com/id/100003114/device/rss/rss.html"
    # RSS 요청 User-Agent. 환경변수 NEWS_FETCH_USER_AGENT 로 덮어쓰기, 빈 값·공백이면 기본값.
    news_fetch_user_agent: str = NEWS_FETCH_USER_AGENT_DEFAULT

    # task-013: OCR 전용 진입점(app.ocr_server, 별도 TLS 포트). :8000 앱은 이 값들을 쓰지 않는다.
    # 운영 값(포트·인증서·도우미 경로/sha256·허용 출발 주소)은 scripts/ocr-service.sh 가 환경 변수로 넘긴다.
    # 숫자 상한은 계약 p0-3-ocr-endpoint-contract.md §4·§6 의 초기값 — M4 실측 뒤 확정한다.
    ocr_host: str = "0.0.0.0"
    ocr_port: int = 8300
    ocr_tls_certfile: str = ""
    ocr_tls_keyfile: str = ""
    # 도우미 실행 파일 절대경로와 그 sha256(hex). 둘 중 하나라도 비었거나 다르면 OCR 은 503.
    ocr_helper_path: str = ""
    ocr_helper_sha256: str = ""
    ocr_max_body_bytes: int = 20 * 1024 * 1024
    ocr_max_long_side: int = 12_000
    ocr_max_pixels: int = 60_000_000
    # 도우미 처리 상한(초). 넘으면 프로세스 그룹을 SIGKILL 하고 504. X-OCR-Deadline-Ms 는 이보다 줄이기만 한다.
    ocr_process_timeout_seconds: float = 20.0
    # 동시 처리 슬롯과 슬롯 대기 상한. 슬롯은 본문을 읽기 전에 잡는다(C1-1).
    ocr_max_concurrency: int = 2
    ocr_queue_wait_seconds: float = 10.0
    # 본문 전체 수신 시간 상한 — 느린 업로드가 슬롯·메모리를 오래 붙잡지 못하게(C1-1). 넘으면 408.
    ocr_upload_timeout_seconds: float = 10.0
    # 허용 출발 주소(쉼표 구분, request.client.host 와 비교 — X-Forwarded-For 는 보지 않는다).
    # 기본은 loopback 만. 운영은 ocr-service.sh 가 Ubuntu 앱 서버 주소를 더해 넘긴다.
    ocr_allowed_client_ips: str = "127.0.0.1,::1"
    ocr_max_lines: int = 5000
    # uvicorn 동시 연결·keep-alive (C1-1). 동시 처리 슬롯(2)보다 넉넉하되 작게.
    ocr_limit_concurrency: int = 8
    ocr_timeout_keep_alive: int = 2

    @property
    def ocr_allowed_client_ips_list(self) -> list[str]:
        return [p.strip() for p in (self.ocr_allowed_client_ips or "").split(",") if p.strip()]

    @field_validator("news_fetch_user_agent")
    @classmethod
    def _news_ua_blank_to_default(cls, v: str) -> str:
        v = (v or "").strip()
        return v or NEWS_FETCH_USER_AGENT_DEFAULT

    def news_rss_urls(self, market: str) -> list[str]:
        """market("domestic"|"overseas") 의 RSS URL 목록. 우선순위(task-008):

        1. 새 변수(NEWS_*_RSS_URLS)에 URL 이 하나라도 있으면 그 목록
        2. 옛 변수(NEWS_*_RSS_URL)가 환경·.env 에 **명시**돼 있고 비어 있지 않으면 그 값 하나
           — 운영 설정을 새 기본 목록이 조용히 덮지 않게 한다
        3. 새 변수 기본 목록

        "명시" 판별은 model_fields_set(환경·.env·생성자 인자로 값이 들어온 필드)이다.
        옛 필드의 코드 기본값(CNBC)은 명시로 치지 않는다 → 기본 목록을 가리지 않는다.
        """
        if market == "domestic":
            new_field, old_field = "news_kr_rss_urls", "news_kr_rss_url"
        else:
            new_field, old_field = "news_us_rss_urls", "news_us_rss_url"
        new_urls = split_url_list(getattr(self, new_field))
        if new_field in self.model_fields_set and new_urls:
            return new_urls
        if old_field in self.model_fields_set:
            old_urls = split_url_list(getattr(self, old_field))
            if old_urls:
                return old_urls[:1]
        return split_url_list(type(self).model_fields[new_field].default)


@lru_cache
def get_settings() -> Settings:
    return Settings()
