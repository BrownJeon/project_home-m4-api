from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import cache, ollama_client
from ..auth import require_api_key

router = APIRouter()


class EmbedRequest(BaseModel):
    model: str | None = None
    text: str = Field(min_length=1)


@router.post("/v1/embed")
async def embed(req: EmbedRequest, _key=Depends(require_api_key)):
    cache_key = cache.make_cache_key("POST", "/v1/embed", req.model_dump())
    cached = await cache.get_cached(cache_key)
    if cached is not None:
        return {**cached, "cached": True}

    vec = await ollama_client.embeddings(req.text, model=req.model)
    body = {"embedding": vec, "dim": len(vec)}
    await cache.set_cached(cache_key, body)
    return body
