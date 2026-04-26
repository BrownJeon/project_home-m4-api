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
    ollama_default_embed_model: str = "llama3"

    redis_url: str = "redis://localhost:6379/0"

    default_rate_limit_per_min: int = 60
    default_rate_limit_per_day: int = 10000

    response_cache_ttl: int = 0


@lru_cache
def get_settings() -> Settings:
    return Settings()
