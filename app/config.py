from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "info"

    admin_token: str = ""

    ollama_base: str = "http://localhost:11434"
    ollama_default_chat_model: str = "llama3"
    ollama_default_embed_model: str = "nomic-embed-text"

    redis_url: str = "redis://localhost:6379/0"

    # Qdrant — Knowledge Base 벡터 DB. docker-compose 의 host port와 일치.
    qdrant_url: str = "http://localhost:6333"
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


@lru_cache
def get_settings() -> Settings:
    return Settings()
