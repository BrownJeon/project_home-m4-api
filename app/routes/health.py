from fastapi import APIRouter

from .. import kb
from ..config import get_settings
from ..ollama_client import list_models
from ..store import get_redis

router = APIRouter()


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/v1/models")
async def models():
    s = get_settings()
    items = await list_models()
    return {
        "default_chat": s.ollama_default_chat_model,
        "default_embed": s.ollama_default_embed_model,
        "models": [
            {"name": m.get("name"), "size": m.get("size"), "param": m.get("details", {}).get("parameter_size")}
            for m in items
        ],
    }


@router.get("/health/deep")
async def deep_health():
    """Ollama / Redis / Qdrant 살아있는지 검사. 의존 인프라 중 하나라도 죽으면 클라이언트는 부분 기능만 사용 가능."""
    out = {"ollama": False, "redis": False, "qdrant": False}
    try:
        await list_models()
        out["ollama"] = True
    except Exception:
        pass
    try:
        r = get_redis()
        await r.ping()
        out["redis"] = True
    except Exception:
        pass
    out["qdrant"] = await kb.ping()
    return out
