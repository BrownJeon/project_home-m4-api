"""Stable Video Diffusion 영상 생성 엔드포인트.

POST /v1/video/generate
  Request:  { image_b64, fps, steps, motion_bucket_id }
  Response: { frames_b64 }  — base64 PNG 프레임 배열 (25장)

SVD 파이프라인은 싱글톤으로 캐싱.
SD와 메모리 충돌 방지: 요청 처리 중 SD 파이프라인을 CPU로 이동.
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
_svd_pipe = None


def _load_svd():
    global _svd_pipe
    if _svd_pipe is not None:
        return _svd_pipe
    try:
        import torch
        from diffusers import StableVideoDiffusionPipeline

        log.info("[video] SVD 파이프라인 로딩 중...")
        pipe = StableVideoDiffusionPipeline.from_pretrained(
            "stabilityai/stable-video-diffusion-img2vid-xt",
            torch_dtype=torch.float16,
            variant="fp16",
        )
        pipe.enable_sequential_cpu_offload()
        pipe.enable_attention_slicing()
        _svd_pipe = pipe
        log.info("[video] SVD 파이프라인 로딩 완료")
        return _svd_pipe
    except Exception as e:
        log.error("[video] SVD 로딩 실패: %s", e)
        raise


def _generate_sync(image_b64: str, fps: int, steps: int, motion_bucket_id: int) -> list[str]:
    import torch
    from PIL import Image

    # SD 파이프라인이 MPS에 있으면 CPU로 이동 (메모리 확보)
    try:
        from . import image as img_mod
        if img_mod._sd_pipe is not None:
            img_mod._sd_pipe.to("cpu")
            if hasattr(torch.mps, "empty_cache"):
                torch.mps.empty_cache()
    except Exception:
        pass

    pipe = _load_svd()

    # base64 → PIL Image (1024x576 SVD 권장 해상도)
    img_bytes = base64.b64decode(image_b64)
    image = Image.open(io.BytesIO(img_bytes)).convert("RGB").resize((1024, 576))

    frames = pipe(
        image,
        num_frames=25,
        num_inference_steps=steps,
        fps=fps,
        motion_bucket_id=motion_bucket_id,
        decode_chunk_size=4,          # M4 메모리 최적화
        noise_aug_strength=0.02,
    ).frames[0]

    # 프레임 → base64 PNG 배열
    result = []
    for frame in frames:
        buf = io.BytesIO()
        frame.save(buf, format="PNG")
        result.append(base64.b64encode(buf.getvalue()).decode())
    return result


class VideoRequest(BaseModel):
    image_b64: str
    fps: int = Field(default=7, ge=4, le=25)
    steps: int = Field(default=25, ge=10, le=50)
    motion_bucket_id: int = Field(default=100, ge=1, le=255)


@router.post("/v1/video/generate")
async def generate_video(req: VideoRequest, _key: dict = Depends(require_api_key)):
    """이미지를 Stable Video Diffusion으로 25프레임 영상 클립으로 변환. base64 PNG 프레임 배열 반환."""
    loop = asyncio.get_event_loop()
    try:
        frames_b64 = await loop.run_in_executor(
            _executor,
            _generate_sync,
            req.image_b64,
            req.fps,
            req.steps,
            req.motion_bucket_id,
        )
    except Exception as e:
        log.error("[video] 생성 실패: %s", e)
        raise HTTPException(status_code=500, detail=f"영상 생성 실패: {e}")
    return {"frames_b64": frames_b64}
