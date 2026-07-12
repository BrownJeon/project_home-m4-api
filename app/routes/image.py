"""Stable Diffusion 이미지 생성 엔드포인트.

POST /v1/image/generate
  Request:  { prompt, negative_prompt, width, height, steps }
  Response: { image_b64 }  — base64 PNG

SD 파이프라인은 싱글톤으로 캐싱 (최초 요청 시 ~30초 로딩).
ThreadPoolExecutor(1) 로 직렬 처리 — M4 MPS GPU 충돌 방지.
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import require_api_key

log = logging.getLogger(__name__)
router = APIRouter()

_executor = ThreadPoolExecutor(max_workers=1)
_sd_pipe = None


def _load_sd():
    global _sd_pipe
    if _sd_pipe is not None:
        return _sd_pipe
    try:
        import torch
        from diffusers import StableDiffusionPipeline

        log.info("[image] SD 파이프라인 로딩 중...")
        pipe = StableDiffusionPipeline.from_pretrained(
            "dreamlike-art/dreamlike-anime-1.0",
            torch_dtype=torch.float16,
        )
        pipe = pipe.to("mps")
        pipe.enable_attention_slicing()
        _sd_pipe = pipe
        log.info("[image] SD 파이프라인 로딩 완료")
        return _sd_pipe
    except Exception as e:
        log.error("[image] SD 로딩 실패: %s", e)
        raise


def _generate_sync(prompt: str, negative_prompt: str, width: int, height: int, steps: int) -> str:
    pipe = _load_sd()
    result = pipe(
        prompt=prompt,
        negative_prompt=negative_prompt,
        width=width,
        height=height,
        num_inference_steps=steps,
        guidance_scale=7.5,
    )
    buf = io.BytesIO()
    result.images[0].save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


class ImageRequest(BaseModel):
    prompt: str
    negative_prompt: str = "blurry, low quality, text, watermark, ugly, deformed, nsfw"
    width: int = Field(default=768, ge=256, le=1024)
    height: int = Field(default=432, ge=256, le=768)
    steps: int = Field(default=25, ge=10, le=50)


@router.post("/v1/image/generate")
async def generate_image(req: ImageRequest, _key: dict = Depends(require_api_key)):
    """BJJ 장면 이미지를 Stable Diffusion으로 생성. base64 PNG 반환."""
    loop = asyncio.get_event_loop()
    try:
        image_b64 = await loop.run_in_executor(
            _executor,
            _generate_sync,
            req.prompt,
            req.negative_prompt,
            req.width,
            req.height,
            req.steps,
        )
    except Exception as e:
        log.error("[image] 생성 실패: %s", e)
        raise HTTPException(status_code=500, detail=f"이미지 생성 실패: {e}")
    return {"image_b64": image_b64}
