"""Stable Diffusion 이미지/영상 생성 엔드포인트.

POST /v1/image/generate  — txt2img 또는 img2img, base64 PNG 반환
POST /v1/video/animate   — AnimateDiff txt2video, base64 PNG 프레임 배열 반환

SD/AnimateDiff 파이프라인은 싱글톤으로 캐싱 (최초 요청 시 ~30초 로딩).
ThreadPoolExecutor(1) 로 직렬 처리 — M4 MPS GPU 충돌 방지.
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import require_api_key

log = logging.getLogger(__name__)
router = APIRouter()

_executor = ThreadPoolExecutor(max_workers=1)
_sd_pipe = None
_anim_pipe = None  # AnimateDiff 싱글톤


# ── SD 파이프라인 ───────────────────────────────────────────────────────────────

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
            torch_dtype=torch.float32,  # float16은 MPS에서 NaN → 빈 이미지 발생
        )
        pipe = pipe.to("mps")
        pipe.enable_attention_slicing()
        _sd_pipe = pipe
        log.info("[image] SD 파이프라인 로딩 완료")
        return _sd_pipe
    except Exception as e:
        log.error("[image] SD 로딩 실패: %s", e)
        raise


def _generate_sync(
    prompt: str,
    negative_prompt: str,
    width: int,
    height: int,
    steps: int,
    seed: int,
    init_image_b64: Optional[str],
    strength: float,
) -> str:
    import torch
    from PIL import Image

    pipe = _load_sd()

    # CLIP 77토큰 한계 — 초과 시 명시적으로 절단 (초과하면 NaN 유발 가능)
    def _clip_truncate(text: str) -> str:
        ids = pipe.tokenizer(text, truncation=False, add_special_tokens=False)["input_ids"]
        if len(ids) <= 75:
            return text
        return pipe.tokenizer.decode(ids[:75], skip_special_tokens=True)

    prompt = _clip_truncate(prompt)
    negative_prompt = _clip_truncate(negative_prompt)

    generator = None
    if seed != -1:
        generator = torch.Generator(device="mps").manual_seed(seed)

    if init_image_b64:
        # img2img: 기존 파이프의 컴포넌트 재사용 (추가 메모리 없음)
        from diffusers import StableDiffusionImg2ImgPipeline

        img2img_pipe = StableDiffusionImg2ImgPipeline(
            vae=pipe.vae,
            text_encoder=pipe.text_encoder,
            tokenizer=pipe.tokenizer,
            unet=pipe.unet,
            scheduler=pipe.scheduler,
            safety_checker=None,
            feature_extractor=None,
            requires_safety_checker=False,
        )
        init_img = Image.open(io.BytesIO(base64.b64decode(init_image_b64))).convert("RGB")
        init_img = init_img.resize((width, height))
        result = img2img_pipe(
            prompt=prompt,
            negative_prompt=negative_prompt,
            image=init_img,
            strength=strength,
            num_inference_steps=steps,
            guidance_scale=7.5,
            generator=generator,
        )
    else:
        result = pipe(
            prompt=prompt,
            negative_prompt=negative_prompt,
            width=width,
            height=height,
            num_inference_steps=steps,
            guidance_scale=7.5,
            generator=generator,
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
    seed: int = Field(default=-1)
    init_image_b64: Optional[str] = None
    strength: float = Field(default=0.65, ge=0.1, le=1.0)


@router.post("/v1/image/generate")
async def generate_image(req: ImageRequest, _key: dict = Depends(require_api_key)):
    """SD 이미지 생성. init_image_b64 없으면 txt2img, 있으면 img2img. base64 PNG 반환."""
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
            req.seed,
            req.init_image_b64,
            req.strength,
        )
    except Exception as e:
        log.error("[image] 생성 실패: %s", e)
        raise HTTPException(status_code=500, detail=f"이미지 생성 실패: {e}")
    return {"image_b64": image_b64}


# ── AnimateDiff 파이프라인 ──────────────────────────────────────────────────────

def _load_anim():
    """AnimateDiff 싱글톤. 최초 호출 시 motion adapter 다운로드 후 캐싱."""
    global _anim_pipe
    if _anim_pipe is not None:
        return _anim_pipe
    try:
        import torch
        from diffusers import AnimateDiffPipeline, MotionAdapter, DDIMScheduler

        log.info("[animate] AnimateDiff 로딩 중 (motion adapter 다운로드 포함, 최초 1회)...")
        adapter = MotionAdapter.from_pretrained(
            "guoyww/animatediff-motion-adapter-v1-5-2",
            torch_dtype=torch.float32,
        )
        sd_pipe = _load_sd()  # 기존 SD 가중치 재사용
        scheduler = DDIMScheduler.from_config(
            sd_pipe.scheduler.config,
            clip_sample=False,
            timestep_spacing="linspace",
            beta_schedule="linear",
        )
        pipe = AnimateDiffPipeline(
            unet=sd_pipe.unet,
            text_encoder=sd_pipe.text_encoder,
            tokenizer=sd_pipe.tokenizer,
            vae=sd_pipe.vae,
            scheduler=scheduler,
            motion_adapter=adapter,
        )
        pipe.enable_attention_slicing()
        pipe.enable_vae_slicing()
        # AnimateDiff temporal attention은 MPS에서 81GB buffer 오류 발생 → CPU 실행
        # M4 CPU가 충분히 빠름 (unified memory 덕분에 GPU offload 없이도 동작)
        pipe = pipe.to("cpu")
        _anim_pipe = pipe
        log.info("[animate] AnimateDiff 로딩 완료")
        return _anim_pipe
    except Exception as e:
        log.error("[animate] AnimateDiff 로딩 실패: %s", e)
        raise


def _animate_sync(
    prompt: str,
    negative_prompt: str,
    num_frames: int,
    steps: int,
    seed: int,
    guidance_scale: float,
) -> List[str]:
    import torch

    pipe = _load_anim()
    sd_pipe = _load_sd()

    # CLIP 토큰 절단 (SD tokenizer 재사용)
    def _clip_truncate(text: str) -> str:
        ids = sd_pipe.tokenizer(text, truncation=False, add_special_tokens=False)["input_ids"]
        if len(ids) <= 75:
            return text
        return sd_pipe.tokenizer.decode(ids[:75], skip_special_tokens=True)

    prompt = _clip_truncate(prompt)
    negative_prompt = _clip_truncate(negative_prompt)

    # MPS Generator는 AnimateDiff에서 불안정 — CPU generator 사용
    generator = torch.Generator(device="cpu").manual_seed(seed) if seed != -1 else None

    result = pipe(
        prompt=prompt,
        negative_prompt=negative_prompt,
        num_frames=num_frames,
        num_inference_steps=steps,
        guidance_scale=guidance_scale,
        generator=generator,
    )

    frames_b64 = []
    for frame in result.frames[0]:
        buf = io.BytesIO()
        frame.save(buf, format="PNG")
        frames_b64.append(base64.b64encode(buf.getvalue()).decode())
    return frames_b64


class AnimateRequest(BaseModel):
    prompt: str
    negative_prompt: str = (
        "photorealistic, realistic, photo, gradient, shading, detailed face, "
        "texture, 3D render, blurry, ugly, deformed, watermark, nsfw, "
        "extra limbs, bad anatomy, realistic skin"
    )
    num_frames: int = Field(default=8, ge=4, le=24)
    steps: int = Field(default=8, ge=4, le=30)
    seed: int = Field(default=-1)
    guidance_scale: float = Field(default=7.5, ge=1.0, le=20.0)


@router.post("/v1/video/animate")
async def animate_video(req: AnimateRequest, _key: dict = Depends(require_api_key)):
    """AnimateDiff: 텍스트 → num_frames 프레임 실제 모션 애니메이션. base64 PNG 배열 반환."""
    loop = asyncio.get_event_loop()
    try:
        frames_b64 = await loop.run_in_executor(
            _executor,
            _animate_sync,
            req.prompt,
            req.negative_prompt,
            req.num_frames,
            req.steps,
            req.seed,
            req.guidance_scale,
        )
    except Exception as e:
        log.error("[animate] 생성 실패: %s", e)
        raise HTTPException(status_code=500, detail=f"AnimateDiff 생성 실패: {e}")
    return {"frames_b64": frames_b64}
