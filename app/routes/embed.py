from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .. import ollama_client
from ..auth import require_api_key

router = APIRouter()


class EmbedRequest(BaseModel):
    model: str | None = None
    text: str = Field(min_length=1)


@router.post("/v1/embed")
async def embed(req: EmbedRequest, _key=Depends(require_api_key)):
    vec = await ollama_client.embeddings(req.text, model=req.model)
    return {"embedding": vec, "dim": len(vec)}
