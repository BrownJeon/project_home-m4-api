"""POST /v1/dataset/upload — Fine-tune 학습 데이터셋 수신 엔드포인트.

접근 제어:
- X-Admin-Token 필수 (require_admin). 일반 X-API-Key 로는 접근 불가.

파일명 규칙:
- 패턴: trainset-YYYY-MM-DD.jsonl (정규식 검증)
- 다른 이름은 422 반환

충돌 정책:
- 동일 파일명 존재 시 ?overwrite=true 없으면 409 Conflict

저장 위치:
- settings.dataset_dir (기본 ./data/trainset)
- M4 운영 기준: ~/services/home-m4-api/data/trainset/
- docs/local-llm.md §10 참조

spec: docs/llm-knowledge-base-spec.md §4.1 Option B
"""
from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from ..auth import require_admin
from ..config import get_settings

router = APIRouter()

# trainset-YYYY-MM-DD.jsonl 만 허용
_FILENAME_RE = re.compile(r"^trainset-\d{4}-\d{2}-\d{2}\.jsonl$")


@router.post("/v1/dataset/upload", dependencies=[Depends(require_admin)])
async def upload_dataset(
    file: UploadFile = File(...),
    overwrite: bool = Query(default=False, description="true 이면 동일 파일명 덮어쓰기 허용"),
) -> dict:
    """JSONL 학습 데이터셋 파일 수신 후 dataset_dir 에 저장.

    Returns:
        ok, filename, size_bytes, line_count
    """
    filename = file.filename or ""

    # 파일명 패턴 검증
    if not _FILENAME_RE.match(filename):
        raise HTTPException(
            status_code=422,
            detail=(
                f"파일명 형식 오류: '{filename}'. "
                "trainset-YYYY-MM-DD.jsonl 형식이어야 합니다."
            ),
        )

    settings = get_settings()
    dest_dir = Path(settings.dataset_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_path = dest_dir / filename

    # 충돌 검사
    if dest_path.exists() and not overwrite:
        raise HTTPException(
            status_code=409,
            detail=(
                f"파일 '{filename}' 이 이미 존재합니다. "
                "덮어쓰려면 ?overwrite=true 쿼리를 추가하세요."
            ),
        )

    # 파일 읽기 및 저장
    content = await file.read()
    dest_path.write_bytes(content)

    # line_count: 빈 줄 제외한 JSONL 라인 수
    try:
        text = content.decode("utf-8", errors="replace")
        line_count = sum(1 for line in text.splitlines() if line.strip())
    except Exception:
        line_count = 0

    return {
        "ok": True,
        "filename": filename,
        "size_bytes": len(content),
        "line_count": line_count,
    }
