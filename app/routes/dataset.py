"""POST /v1/dataset/upload — Fine-tune 학습 데이터셋 수신 + 운영 라우트.

접근 제어:
- 모든 라우트가 X-Admin-Token 필수 (require_admin). 일반 X-API-Key 로는 접근 불가.

라우트:
- POST   /v1/dataset/upload          — JSONL 파일 업로드 (검증 + atomic write)
- GET    /v1/dataset                 — 적재된 trainset 파일 목록 (메타)
- GET    /v1/dataset/{filename}      — 단일 파일 메타 (경로 보호)
- DELETE /v1/dataset/{filename}      — 파일 삭제

파일명 규칙:
- 패턴: trainset-YYYY-MM-DD.jsonl (정규식 검증)
- 다른 이름은 422 반환. 경로 탐색(`../`) 자동 차단.

업로드 안전장치 (Phase 2.1, B-7 검토 시 추가):
- 파일 크기 상한 (settings.dataset_max_size_mb) 초과 시 413
- content-type 화이트리스트 (settings.dataset_allowed_content_types) 위반 시 415
- JSONL 라인별 json.loads 검증 — invalid 발견 시 422 + 라인 번호
- atomic write: tempfile → fsync → rename. partial 파일 잔존 방지

저장 위치:
- settings.dataset_dir (기본 ./data/trainset)
- M4 운영 기준: ~/services/home-m4-api/data/trainset/

spec: docs/llm-knowledge-base-spec.md §4.1 Option B
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from ..auth import require_admin
from ..config import get_settings

router = APIRouter()

# trainset-YYYY-MM-DD[-domain].jsonl 만 허용 (domain ∈ {'domestic', 'overseas'} 선택적)
# 도메인 suffix는 StockInvest 측 국내·해외 분리 export 도입 시 추가 (Phase P).
# Suffix 미부착 파일은 기존 통합 export 파일 → 하위 호환 유지.
_FILENAME_RE = re.compile(
    r"^trainset-\d{4}-\d{2}-\d{2}(?:-(?P<domain>domestic|overseas))?\.jsonl$"
)


def _validate_filename(filename: str) -> None:
    """422 if filename invalid. 경로 탐색·확장자·날짜 형식 모두 차단."""
    if not _FILENAME_RE.match(filename):
        raise HTTPException(
            status_code=422,
            detail=(
                f"파일명 형식 오류: '{filename}'. "
                "trainset-YYYY-MM-DD.jsonl 또는 trainset-YYYY-MM-DD-{domestic|overseas}.jsonl "
                "형식이어야 합니다."
            ),
        )


def _domain_from_filename(filename: str) -> str | None:
    """파일명에서 domain suffix 추출. suffix 없으면 None."""
    m = _FILENAME_RE.match(filename)
    if not m:
        return None
    return m.group("domain")


def _resolve_dataset_path(filename: str) -> Path:
    """filename → dest_dir/filename. 정규식 통과한 이름이라 경로 탐색 안전."""
    _validate_filename(filename)
    settings = get_settings()
    dest_dir = Path(settings.dataset_dir)
    return dest_dir / filename


def _validate_jsonl_content(content: bytes) -> int:
    """각 라인이 valid JSON 인지 검증. 실패 시 422 + 라인 번호.

    Returns: 빈 줄 제외 valid JSON 라인 수
    """
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError as e:
        raise HTTPException(
            status_code=422, detail=f"파일이 UTF-8로 디코드 불가: {e}",
        ) from e

    line_count = 0
    for lineno, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            json.loads(raw)
        except json.JSONDecodeError as e:
            raise HTTPException(
                status_code=422,
                detail=f"라인 {lineno} JSON parse 실패: {e.msg} (col {e.colno})",
            ) from e
        line_count += 1
    if line_count == 0:
        raise HTTPException(status_code=422, detail="JSONL 파일에 유효한 라인이 없습니다.")
    return line_count


def _atomic_write(dest_path: Path, content: bytes) -> None:
    """tempfile에 쓰고 fsync → os.rename. POSIX rename은 atomic.

    실패 시 임시 파일 정리. dest_path가 존재하지 않거나 overwrite 모드 둘 다 안전.
    """
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        prefix=f".{dest_path.name}.", suffix=".tmp", dir=str(dest_path.parent),
    )
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, dest_path)  # atomic on POSIX
    except Exception:
        # 실패 시 임시 파일 정리
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


@router.post("/v1/dataset/upload", dependencies=[Depends(require_admin)])
async def upload_dataset(
    file: UploadFile = File(...),
    overwrite: bool = Query(default=False, description="true 이면 동일 파일명 덮어쓰기 허용"),
) -> dict:
    """JSONL 학습 데이터셋 파일 수신 후 dataset_dir 에 atomic 저장.

    검증 순서: 파일명 → content-type → 크기 → JSONL parse → atomic write.

    Returns: {ok, filename, size_bytes, line_count}
    """
    filename = file.filename or ""
    _validate_filename(filename)

    settings = get_settings()

    # content-type 검증 (화이트리스트가 비어있지 않으면)
    allowed_types = settings.dataset_allowed_content_types_set
    if allowed_types and (file.content_type or "") not in allowed_types:
        raise HTTPException(
            status_code=415,
            detail=(
                f"지원하지 않는 content-type: '{file.content_type}'. "
                f"허용: {sorted(t for t in allowed_types if t)}"
            ),
        )

    dest_path = Path(settings.dataset_dir) / filename
    if dest_path.exists() and not overwrite:
        raise HTTPException(
            status_code=409,
            detail=(
                f"파일 '{filename}' 이 이미 존재합니다. "
                "덮어쓰려면 ?overwrite=true 쿼리를 추가하세요."
            ),
        )

    # 본문 읽기 + 크기 검증
    content = await file.read()
    max_bytes = settings.dataset_max_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=(
                f"파일 크기 {len(content)} bytes 가 한도 "
                f"{settings.dataset_max_size_mb}MB ({max_bytes} bytes) 를 초과합니다."
            ),
        )

    # JSONL 형식 검증 (라인별 json.loads)
    line_count = _validate_jsonl_content(content)

    # Atomic write
    _atomic_write(dest_path, content)

    return {
        "ok": True,
        "filename": filename,
        "domain": _domain_from_filename(filename),
        "size_bytes": len(content),
        "line_count": line_count,
    }


@router.get("/v1/dataset", dependencies=[Depends(require_admin)])
async def list_datasets() -> dict:
    """dataset_dir 안의 trainset-*.jsonl 파일 목록 + 메타."""
    settings = get_settings()
    dest_dir = Path(settings.dataset_dir)
    if not dest_dir.exists():
        return {"files": []}
    files = []
    for p in sorted(dest_dir.iterdir()):
        if not p.is_file():
            continue
        if not _FILENAME_RE.match(p.name):
            continue  # 외부 파일 무시
        stat = p.stat()
        files.append({
            "filename": p.name,
            "domain": _domain_from_filename(p.name),
            "size_bytes": stat.st_size,
            "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        })
    return {"files": files}


@router.get("/v1/dataset/{filename}", dependencies=[Depends(require_admin)])
async def get_dataset(filename: str) -> dict:
    """단일 파일 메타 (다운로드 X — 본문은 finetune 워커가 직접 디스크에서 읽음)."""
    dest_path = _resolve_dataset_path(filename)
    if not dest_path.exists():
        raise HTTPException(status_code=404, detail=f"파일 '{filename}' 없음")
    stat = dest_path.stat()
    # line_count 재계산 — 디스크에서 다시 검증
    try:
        line_count = sum(
            1 for line in dest_path.read_text(encoding="utf-8").splitlines() if line.strip()
        )
    except Exception:
        line_count = None
    return {
        "filename": filename,
        "domain": _domain_from_filename(filename),
        "size_bytes": stat.st_size,
        "line_count": line_count,
        "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
    }


@router.delete("/v1/dataset/{filename}", dependencies=[Depends(require_admin)])
async def delete_dataset(filename: str) -> dict:
    dest_path = _resolve_dataset_path(filename)
    if not dest_path.exists():
        raise HTTPException(status_code=404, detail=f"파일 '{filename}' 없음")
    dest_path.unlink()
    return {"ok": True, "deleted": filename}
