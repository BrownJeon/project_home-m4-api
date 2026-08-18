"""API key 관리 endpoints. X-Admin-Token 헤더로 보호.

새 프로젝트 추가 시:
  curl -X POST http://192.168.219.100:8000/admin/keys \
    -H "X-Admin-Token: <ADMIN_TOKEN>" \
    -H "Content-Type: application/json" \
    -d '{"project": "tradinginvest"}'
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth import require_admin
from ..store import (
    create_api_key,
    disable_api_key,
    get_usage,
    list_api_keys,
)

router = APIRouter()


class CreateKeyRequest(BaseModel):
    project: str = Field(min_length=2, max_length=64)
    rpm: int | None = Field(default=None, ge=1)
    rpd: int | None = Field(default=None, ge=1)
    # 컬렉션 scope. 미지정 또는 ["*"] 이면 전체 허용 (하위호환).
    # 예: ["news.*", "signals.tradinginvest"] → news.* prefix + 정확 매치
    allowed_collections: list[str] | None = Field(default=None, max_length=20)


@router.post("/admin/keys", dependencies=[Depends(require_admin)])
async def admin_create_key(req: CreateKeyRequest):
    """⚠️ 발급 시점에만 평문 key 노출. 이후엔 disabled/usage 조회만 가능."""
    return await create_api_key(
        project=req.project, rpm=req.rpm, rpd=req.rpd,
        allowed_collections=req.allowed_collections,
    )


@router.get("/admin/keys", dependencies=[Depends(require_admin)])
async def admin_list_keys():
    return {"keys": await list_api_keys()}


@router.delete("/admin/keys/{key}", dependencies=[Depends(require_admin)])
async def admin_disable_key(key: str):
    ok = await disable_api_key(key)
    if not ok:
        raise HTTPException(status_code=404, detail="key not found")
    return {"ok": True, "disabled": key[:8] + "..." + key[-4:]}


@router.get("/admin/usage/{key}", dependencies=[Depends(require_admin)])
async def admin_usage(key: str):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return {"key_preview": key[:8] + "..." + key[-4:], "today": today, "calls": await get_usage(key, today)}
