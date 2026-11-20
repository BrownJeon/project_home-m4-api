"""API key 관리 endpoints. X-Admin-Token 헤더로 보호.

새 프로젝트 추가 시:
  curl -X POST http://192.168.219.100:8000/admin/keys \
    -H "X-Admin-Token: <ADMIN_TOKEN>" \
    -H "Content-Type: application/json" \
    -d '{"project": "tradinginvest"}'
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator

from ..auth import require_admin
from ..store import (
    create_api_key,
    disable_api_key,
    get_usage,
    is_manage_prefix_scope,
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
    # task-014: true 면 관리자 토큰 없이 자기 접두사 범위 안에서 KB 컬렉션 생성·삭제·필터 삭제.
    # 기본 false — 기존 발급 방식·기존 키 권한 불변.
    manage_collections: bool = False

    @model_validator(mode="after")
    def _manage_requires_prefix_scopes(self):
        if self.manage_collections:
            scopes = self.allowed_collections or []
            if not scopes or not all(is_manage_prefix_scope(sc) for sc in scopes):
                raise ValueError(
                    "manage_collections=true requires allowed_collections made only of "
                    "'<prefix>.*' scopes (no '*' or exact names)"
                )
        return self


@router.post("/admin/keys", dependencies=[Depends(require_admin)])
async def admin_create_key(req: CreateKeyRequest):
    """⚠️ 발급 시점에만 평문 key 노출. 이후엔 disabled/usage 조회만 가능."""
    return await create_api_key(
        project=req.project, rpm=req.rpm, rpd=req.rpd,
        allowed_collections=req.allowed_collections,
        manage_collections=req.manage_collections,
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
