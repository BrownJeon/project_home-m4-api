"""POST /v1/dataset/train — Fine-tune job 비동기 트리거 (Phase R).

라우트:
- POST   /v1/dataset/train             — 신규 job 제출 (X-Admin-Token)
- GET    /v1/dataset/train             — job 목록
- GET    /v1/dataset/train/{job_id}    — 단일 job 상태 + log_tail
- DELETE /v1/dataset/train/{job_id}    — running job 취소 또는 terminal job cleanup

상태 머신:
    queued → running → completed | failed | cancelled

데이터셋 파일 검증:
- filename 정규식: trainset-YYYY-MM-DD[-domain].jsonl (dataset.py 와 동일)
- 파일 존재 확인 (dataset_dir 내)

spec: docs/local-llm.md §10.4
"""
from __future__ import annotations

import io
import re
import shutil
import tarfile
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from .. import ollama_client
from ..auth import require_admin
from ..config import get_settings
from ..jobs import FineTuneJobRegistry

router = APIRouter()


_DATASET_FILENAME_RE = re.compile(
    r"^trainset-\d{4}-\d{2}-\d{2}(?:-(?:domestic|overseas))?\.jsonl$"
)
_OUTPUT_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
# Phase Y — archive 디렉토리 항목명 패턴: {base}.{YYYYMMDDTHHMMSSZ}
_ARCHIVED_NAME_RE = re.compile(
    r"^(?P<base>[a-z0-9][a-z0-9_-]{0,63})\.(?P<ts>\d{8}T\d{6}Z)$"
)


@lru_cache
def _registry() -> FineTuneJobRegistry:
    s = get_settings()
    return FineTuneJobRegistry(
        jobs_dir=s.finetune_jobs_dir,
        log_dir=s.finetune_log_dir,
        max_concurrent=s.finetune_max_concurrent_jobs,
        max_runtime_seconds=s.finetune_max_runtime_seconds,
        max_queued=s.finetune_max_queued,
    )


def _reset_registry_cache() -> None:
    """tests 에서 settings 변경 후 registry 재생성용."""
    _registry.cache_clear()


class TrainRequest(BaseModel):
    dataset_filename: str = Field(..., description="trainset-YYYY-MM-DD[-domain].jsonl")
    base_model:   str | None = None
    output_name:  str | None = Field(None, description="어댑터 출력 디렉토리명 (lowercase, _-)")
    lora_r:       int | None = Field(None, ge=1, le=128)
    lora_alpha:   int | None = Field(None, ge=1, le=256)
    epochs:       int | None = Field(None, ge=1, le=20)
    batch_size:   int | None = Field(None, ge=1, le=64)
    overwrite:    bool = Field(
        False,
        description="명시적 output_name 충돌 시 기존 어댑터 디렉토리 삭제 후 재학습. auto-derive 모드는 무시 (-v2 사용)",
    )


def _derive_base_name(dataset_path: Path) -> str:
    """trainset-YYYY-MM-DD-domain.jsonl → analyst-{domain}-{date}."""
    stem = dataset_path.stem  # trainset-YYYY-MM-DD-domain
    parts = stem.split("-")
    if len(parts) >= 5:
        date = "-".join(parts[1:4])
        domain = parts[4]
        return f"analyst-{domain}-{date}"
    if len(parts) >= 4:
        date = "-".join(parts[1:4])
        return f"analyst-{date}"
    return f"analyst-{stem}"


def _resolve_output_name_with_version(
    req: TrainRequest, dataset_path: Path, adapter_root: Path,
) -> tuple[str, bool]:
    """Phase U/V: 자동 버전 태그 + overwrite 옵션.

    Returns (output_name, auto_versioned).
      - 명시적 output_name → 그대로, 충돌 + overwrite=False → 409
      - 명시적 output_name + 충돌 + overwrite=True → 기존 디렉토리 삭제 후 진행
      - auto-derive → 충돌 시 `-v2`, `-v3`, ... 자동 증가 (overwrite 무시)
    """
    if req.output_name:
        if not _OUTPUT_NAME_RE.match(req.output_name):
            raise HTTPException(
                status_code=422,
                detail="output_name 형식 오류: lowercase 영문/숫자/_/- 만 허용 (1~64자).",
            )
        existing = adapter_root / req.output_name
        if existing.exists():
            if not req.overwrite:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"output_name '{req.output_name}' 이미 존재. "
                        "덮어쓰려면 overwrite=true 또는 cleanup 후 재시도."
                    ),
                )
            # overwrite=True → 기존 어댑터 디렉토리 삭제 (Ollama 모델 자체는 ollama create 가 덮어씀)
            import shutil
            shutil.rmtree(existing, ignore_errors=False)
        return req.output_name, False

    base = _derive_base_name(dataset_path)
    if not (adapter_root / base).exists():
        return base, False
    for v in range(2, 100):
        candidate = f"{base}-v{v}"
        if not (adapter_root / candidate).exists():
            return candidate, True
    raise HTTPException(
        status_code=409,
        detail=f"버전 한계 도달: '{base}-v99' 까지 사용 중. 운영자 cleanup 필요.",
    )


def _count_jsonl_lines(path: Path) -> int:
    """JSONL 유효 라인 수 (공백 라인 제외). 파일 읽기 실패 시 0."""
    try:
        n = 0
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    n += 1
        return n
    except OSError:
        return 0


@router.post("/v1/dataset/train", dependencies=[Depends(require_admin)])
async def submit_train(req: TrainRequest) -> dict:
    settings = get_settings()
    # 1. 파일명 검증 + 경로 탐색 차단
    if not _DATASET_FILENAME_RE.match(req.dataset_filename):
        raise HTTPException(
            status_code=422,
            detail=(
                f"dataset_filename 형식 오류: '{req.dataset_filename}'. "
                "trainset-YYYY-MM-DD[-domestic|-overseas].jsonl 형식이어야 합니다."
            ),
        )
    dataset_path = Path(settings.dataset_dir) / req.dataset_filename
    if not dataset_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"데이터셋 파일 없음: '{req.dataset_filename}'",
        )

    # Phase U: 코퍼스 최소 크기 가드
    line_count = _count_jsonl_lines(dataset_path)
    if line_count < settings.finetune_min_dataset_lines:
        raise HTTPException(
            status_code=422,
            detail=(
                f"dataset 라인 수 부족: {line_count} "
                f"< min={settings.finetune_min_dataset_lines}. "
                "학습 코퍼스가 너무 작아 over-fitting 위험. 누적 데이터 추가 후 재시도."
            ),
        )

    # 2. 자동 버전 태그 (Phase U)
    output_root = Path(settings.dataset_dir).parent / "models"
    output_name, auto_versioned = _resolve_output_name_with_version(
        req, dataset_path, output_root,
    )

    # 3. registry 제출
    reg = _registry()
    finetune_script = Path(__file__).resolve().parents[2] / "jobs" / "finetune.py"

    # task-002 R3-#2: registry 호출은 동기 파일 I/O + 상태 전이 훅(_on_status_change →
    # notify.send_telegram, 동기 httpx 5초)을 탄다. --workers 1 이라 async 라우트에서
    # 그대로 부르면 이벤트 루프가 멈춘다. 스레드풀로 밀어낸다.
    try:
        meta = await run_in_threadpool(
            reg.submit,
            dataset_path=dataset_path,
            base_model=req.base_model or settings.finetune_default_base_model,
            output_name=output_name,
            lora_r=req.lora_r or settings.finetune_default_lora_r,
            lora_alpha=req.lora_alpha or settings.finetune_default_lora_alpha,
            epochs=req.epochs or settings.finetune_default_epochs,
            batch_size=req.batch_size or settings.finetune_default_batch_size,
            finetune_script=finetune_script,
            output_root=output_root,
            fake_worker=settings.finetune_fake_worker,
            dataset_lines=line_count,
        )
    except RuntimeError as e:
        raise HTTPException(status_code=429, detail=str(e)) from e

    return {
        "ok": True,
        "job_id": meta["job_id"],
        "status": meta["status"],
        "output_name": output_name,
        "auto_versioned": auto_versioned,
        "dataset_lines": line_count,
        "submitted_at": meta["submitted_at"],
    }


@router.get("/v1/dataset/train", dependencies=[Depends(require_admin)])
async def list_jobs() -> dict:
    return {"jobs": await run_in_threadpool(_registry().list_jobs)}


@router.get("/v1/dataset/train/{job_id}", dependencies=[Depends(require_admin)])
async def get_job(job_id: str) -> dict:
    if not re.match(r"^[a-f0-9]{6,32}$", job_id):
        raise HTTPException(status_code=422, detail="job_id 형식 오류")
    data = await run_in_threadpool(_registry().get_with_log_tail, job_id)
    if not data:
        raise HTTPException(status_code=404, detail=f"job '{job_id}' 없음")
    return data


def _parse_modelfile_labels(modelfile_path: Path) -> dict[str, str]:
    """Modelfile 의 LABEL key=value 라인 파싱. 실패 시 빈 dict."""
    labels: dict[str, str] = {}
    try:
        for line in modelfile_path.read_text(encoding="utf-8").splitlines():
            if not line.startswith("LABEL "):
                continue
            kv = line[6:].strip()
            if "=" not in kv:
                continue
            key, value = kv.split("=", 1)
            labels[key.strip()] = value.strip()
    except OSError:
        pass
    return labels


@router.get("/v1/dataset/adapters", dependencies=[Depends(require_admin)])
async def list_adapters(
    older_than_days: int | None = Query(
        None, ge=0, le=3650,
        description="설정 시 mtime 이 이 일수 이상 지난 어댑터만 반환 (cleanup 후보 추출용).",
    ),
) -> dict:
    """디스크에 학습된 어댑터 목록 + Modelfile LABEL 메타.

    Phase V — 운영자가 SSH 없이 가용 어댑터·버전을 조회.
    Phase W — `older_than_days` 필터 + 응답에 `age_days` 필드.
    """
    settings = get_settings()
    root = Path(settings.dataset_dir).parent / "models"
    if not root.exists():
        return {"adapters": []}

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=older_than_days) if older_than_days is not None else None

    out = []
    for d in sorted(root.iterdir()):
        if not d.is_dir():
            continue
        if d.name == "archive":
            continue  # Phase X — archive 디렉토리는 list 에서 제외
        modelfile = d / "Modelfile"
        labels = _parse_modelfile_labels(modelfile) if modelfile.exists() else {}
        try:
            mtime_dt = datetime.fromtimestamp(d.stat().st_mtime, tz=timezone.utc)
        except OSError:
            mtime_dt = None
        # 노후 필터 (older_than_days 설정 시 너무 새 것 제외)
        if cutoff is not None and (mtime_dt is None or mtime_dt > cutoff):
            continue
        age_days = (now - mtime_dt).days if mtime_dt else None
        out.append({
            "name": d.name,
            "path": str(d),
            "modified_at": mtime_dt.isoformat() if mtime_dt else None,
            "age_days": age_days,
            "has_modelfile": modelfile.exists(),
            "modelfile_labels": labels,
        })
    return {"adapters": out}


async def _ollama_delete_model(model_name: str) -> tuple[bool, str | None]:
    """Ollama HTTP API 로 모델 태그 삭제. (success, error_msg).

    404 (이미 없음) 도 성공으로 간주.
    timeout/네트워크 실패 시 graceful — (False, 메시지) 반환, 호출부가 디스크는 진행.

    task-002 R3-#1: 원래 동기 httpx.Client 를 async 라우트(delete_adapter,
    bulk_cleanup_adapters) 안에서 호출했다. uvicorn 이 --workers 1 이라 이 대기가
    이벤트 루프 전체를 멈춰 세웠고, bulk cleanup 은 어댑터 수만큼 이를 반복했다
    (10개면 최대 100초 동안 게이트웨이 전체 정지). ollama_client 의 공용
    AsyncClient 경유로 바꿔 await 로 양보하게 한다. graceful 계약은 그대로.
    """
    try:
        status_code, body = await ollama_client.delete_model(model_name)
    except (httpx.HTTPError, OSError) as e:
        return False, str(e)
    if status_code in (200, 404):
        return True, None
    return False, f"HTTP {status_code}: {body[:200]}"


# =============================================================================
# Phase Y — Archive 목록 + Restore
# =============================================================================

class RestoreRequest(BaseModel):
    archived_name: str = Field(
        ...,
        description="archive 항목명 (예: analyst-domestic-2026-05-01.20260501T141503Z)",
    )
    target_name: str | None = Field(
        None,
        description="복구 후 어댑터 이름. 미지정 시 archive 의 base name 사용.",
    )
    overwrite: bool = Field(
        False,
        description="대상 active 슬롯 충돌 시 기존 어댑터 덮어쓰기.",
    )


@router.get("/v1/dataset/adapters/archive", dependencies=[Depends(require_admin)])
async def list_archived_adapters() -> dict:
    """archive 디렉토리 항목 목록 (Phase Y).

    각 항목: archived_name, original_name, archived_at, age_days, path,
             has_modelfile, modelfile_labels.
    형식 외 항목(`{base}.{TS}` 미일치)은 silent skip.
    """
    settings = get_settings()
    archive_root = Path(settings.dataset_dir).parent / "models" / "archive"
    if not archive_root.exists():
        return {"archived": []}

    now = datetime.now(timezone.utc)
    out = []
    for d in sorted(archive_root.iterdir()):
        if not d.is_dir():
            continue
        m = _ARCHIVED_NAME_RE.match(d.name)
        if not m:
            continue
        try:
            archived_at = datetime.strptime(m.group("ts"), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        modelfile = d / "Modelfile"
        labels = _parse_modelfile_labels(modelfile) if modelfile.exists() else {}
        out.append({
            "archived_name":    d.name,
            "original_name":    m.group("base"),
            "archived_at":      archived_at.isoformat(),
            "age_days":         (now - archived_at).days,
            "path":             str(d),
            "has_modelfile":    modelfile.exists(),
            "modelfile_labels": labels,
        })
    return {"archived": out}


def _rewrite_modelfile_output_name(modelfile_path: Path, new_name: str) -> bool:
    """Modelfile 의 `LABEL output_name=...` 라인을 new_name 으로 갱신 (Phase Z-4).

    Returns: True if 변경됨, False if 미존재 또는 변경 불필요.
    다른 LABEL 라인은 영향 없음 — 정확 prefix 매칭.
    """
    if not modelfile_path.exists():
        return False
    try:
        text = modelfile_path.read_text(encoding="utf-8")
    except OSError:
        return False
    new_text = re.sub(
        r"^LABEL\s+output_name=.*$",
        f"LABEL output_name={new_name}",
        text,
        flags=re.MULTILINE,
    )
    if new_text == text:
        return False
    try:
        modelfile_path.write_text(new_text, encoding="utf-8")
        return True
    except OSError:
        return False


@router.post("/v1/dataset/adapters/restore", dependencies=[Depends(require_admin)])
async def restore_archived_adapter(req: RestoreRequest) -> dict:
    """archive 항목을 active 모델 풀로 복구 (Phase Y).

    동작:
      1. archived_name 검증 (정규식 + 디렉토리 존재)
      2. target_name 결정 (기본=base) + 정규식 검증
      3. dest 충돌 시 overwrite=true 면 rmtree, false 면 409
      4. archive/{archived_name} → models/{target} rename

    Ollama 태그는 본 라우트에서 복구 안 함 — 운영자가 `ollama create` 재실행 필요
    (응답 `note` 로 안내).
    """
    m = _ARCHIVED_NAME_RE.match(req.archived_name)
    if not m:
        raise HTTPException(
            status_code=422,
            detail="archived_name 형식 오류 ({base}.{YYYYMMDDTHHMMSSZ}).",
        )
    settings = get_settings()
    archive_root = Path(settings.dataset_dir).parent / "models" / "archive"
    src = archive_root / req.archived_name
    if not src.exists() or not src.is_dir():
        raise HTTPException(status_code=404, detail=f"archive 항목 '{req.archived_name}' 없음")

    target = req.target_name or m.group("base")
    if not _OUTPUT_NAME_RE.match(target):
        raise HTTPException(
            status_code=422,
            detail="target_name 형식 오류 (lowercase 영문/숫자/_/-, 1~64자).",
        )

    models_root = Path(settings.dataset_dir).parent / "models"
    dest = models_root / target
    if dest.exists():
        if not req.overwrite:
            raise HTTPException(
                status_code=409,
                detail=(
                    f"target '{target}' 이미 존재. overwrite=true 또는 다른 target_name 으로 재시도."
                ),
            )
        shutil.rmtree(dest)

    src.rename(dest)

    # Phase Z-4: target_name 이 archive base 와 다르면 Modelfile LABEL output_name 갱신
    label_rewritten = False
    if target != m.group("base"):
        label_rewritten = _rewrite_modelfile_output_name(dest / "Modelfile", target)

    return {
        "ok": True,
        "archived_name":  req.archived_name,
        "restored_to":    target,
        "path":           str(dest),
        "label_rewritten": label_rewritten,
        "note":           "Ollama 모델 태그는 별도 'ollama create <name> -f Modelfile' 재실행 필요",
    }


@router.delete("/v1/dataset/adapters/{name}", dependencies=[Depends(require_admin)])
async def delete_adapter(
    name: str,
    archive: bool = Query(
        False,
        description="True면 data/models/archive/{name}.{timestamp} 으로 이동 (복구 가능). False(기본)면 완전 삭제.",
    ),
    delete_ollama: bool = Query(
        True,
        description="Ollama HTTP API 로 모델 태그 자동 삭제 (DELETE /api/delete).",
    ),
) -> dict:
    """어댑터 디렉토리 정리 (Phase W) + archive·Ollama 자동 삭제 (Phase X).

    동작:
      1. archive=False → shutil.rmtree (완전 삭제, 복구 불가)
      2. archive=True  → data/models/archive/{name}.{ISO_TS} 로 이동 (운영자 mv 로 복구 가능)
      3. delete_ollama=True → Ollama API DELETE 호출 (실패해도 디스크 동작은 진행)
    """
    if not _OUTPUT_NAME_RE.match(name):
        raise HTTPException(status_code=422, detail="name 형식 오류 (lowercase 영문/숫자/_/-, 1~64자).")
    settings = get_settings()
    models_root = Path(settings.dataset_dir).parent / "models"
    target = models_root / name
    if not target.exists():
        raise HTTPException(status_code=404, detail=f"어댑터 '{name}' 없음")
    if not target.is_dir():
        raise HTTPException(status_code=409, detail=f"'{name}' 은 디렉토리가 아님")

    # 1. 디스크 정리 (archive vs rmtree)
    archived_path: str | None = None
    if archive:
        archive_root = models_root / "archive"
        archive_root.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        dest = archive_root / f"{name}.{ts}"
        target.rename(dest)
        action = "archived"
        archived_path = str(dest)
    else:
        shutil.rmtree(target)
        action = "deleted"

    # 2. Ollama 태그 정리 (옵셔널)
    ollama_status: dict | None = None
    if delete_ollama:
        ok, err = await _ollama_delete_model(name)
        ollama_status = {"deleted": ok, "error": err}

    return {
        "ok": True,
        "name": name,
        "action": action,
        "path": str(target),
        "archived_path": archived_path,
        "ollama_status": ollama_status,
    }


@router.delete("/v1/dataset/train/{job_id}", dependencies=[Depends(require_admin)])
async def delete_job(job_id: str) -> dict:
    if not re.match(r"^[a-f0-9]{6,32}$", job_id):
        raise HTTPException(status_code=422, detail="job_id 형식 오류")
    reg = _registry()
    data = await run_in_threadpool(reg.get, job_id)
    if not data:
        raise HTTPException(status_code=404, detail=f"job '{job_id}' 없음")

    # running/queued 이면 cancel, 그 외는 cleanup
    if data["status"] in ("queued", "running"):
        cancelled = await run_in_threadpool(reg.cancel, job_id)
        return {"ok": True, "job_id": job_id, "action": "cancelled", "data": cancelled}

    deleted = await run_in_threadpool(reg.cleanup, job_id)
    if not deleted:
        raise HTTPException(status_code=409, detail="cleanup 실패")
    return {"ok": True, "job_id": job_id, "action": "cleaned"}


# =============================================================================
# Phase Z — Bulk cleanup, archive cleanup, download
# =============================================================================

# 다운로드 한도 — 200MB 초과 어댑터는 SSH/scp 권장 (메모리 압박 방지)
_DOWNLOAD_MAX_BYTES = 200 * 1024 * 1024


class CleanupRequest(BaseModel):
    older_than_days: int = Field(..., ge=0, le=3650)
    action:          str = Field("archive", pattern="^(archive|delete)$")
    delete_ollama:   bool = Field(True, description="각 항목 정리 시 Ollama 태그도 자동 삭제")


class ArchiveCleanupRequest(BaseModel):
    older_than_days: int = Field(60, ge=0, le=3650)


@router.post("/v1/dataset/adapters/cleanup", dependencies=[Depends(require_admin)])
async def bulk_cleanup_adapters(req: CleanupRequest) -> dict:
    """older_than_days 초과 활성 어댑터 일괄 archive 또는 delete (Phase Z-1).

    cron 친화적 — 단일 호출로 여러 어댑터 처리.
    각 항목 처리 결과를 results 리스트로 반환 — 일부 실패해도 다른 항목 계속 진행.
    """
    settings = get_settings()
    models_root = Path(settings.dataset_dir).parent / "models"
    if not models_root.exists():
        return {"processed": 0, "results": []}

    cutoff = datetime.now(timezone.utc) - timedelta(days=req.older_than_days)
    targets = []
    for d in sorted(models_root.iterdir()):
        if not d.is_dir() or d.name == "archive":
            continue
        try:
            mtime_dt = datetime.fromtimestamp(d.stat().st_mtime, tz=timezone.utc)
        except OSError:
            continue
        if mtime_dt > cutoff:
            continue
        targets.append(d)

    results = []
    for d in targets:
        entry: dict = {"name": d.name, "action": req.action, "ok": False, "error": None}
        try:
            if req.action == "archive":
                archive_root = models_root / "archive"
                archive_root.mkdir(parents=True, exist_ok=True)
                ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
                dest = archive_root / f"{d.name}.{ts}"
                d.rename(dest)
                entry["archived_path"] = str(dest)
            else:  # delete
                shutil.rmtree(d)
            if req.delete_ollama:
                ok, err = await _ollama_delete_model(d.name)
                entry["ollama_status"] = {"deleted": ok, "error": err}
            entry["ok"] = True
        except Exception as e:  # noqa: BLE001 — graceful per-item
            entry["error"] = str(e)
        results.append(entry)

    return {"processed": len(results), "results": results}


@router.post("/v1/dataset/adapters/archive/cleanup", dependencies=[Depends(require_admin)])
async def cleanup_archive(req: ArchiveCleanupRequest) -> dict:
    """archive 디렉토리에서 archived_at 이 N일 이전인 항목 영구 삭제 (Phase Z-2).

    archive 무한 누적 방지. 운영자가 cron 으로 주기 호출 권장.
    """
    settings = get_settings()
    archive_root = Path(settings.dataset_dir).parent / "models" / "archive"
    if not archive_root.exists():
        return {"processed": 0, "results": []}

    cutoff = datetime.now(timezone.utc) - timedelta(days=req.older_than_days)
    results = []
    for d in sorted(archive_root.iterdir()):
        if not d.is_dir():
            continue
        m = _ARCHIVED_NAME_RE.match(d.name)
        if not m:
            continue
        try:
            archived_at = datetime.strptime(m.group("ts"), "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
        except ValueError:
            continue
        if archived_at > cutoff:
            continue
        entry = {"archived_name": d.name, "ok": False, "error": None}
        try:
            shutil.rmtree(d)
            entry["ok"] = True
        except Exception as e:  # noqa: BLE001
            entry["error"] = str(e)
        results.append(entry)

    return {"processed": len(results), "results": results}


def _build_tar_gz_bytes(adapter_dir: Path, max_bytes: int) -> bytes:
    """adapter_dir 을 tar.gz 으로 in-memory 압축. max_bytes 초과 시 ValueError."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(adapter_dir, arcname=adapter_dir.name)
    data = buf.getvalue()
    if len(data) > max_bytes:
        raise ValueError(f"archive size {len(data)} > limit {max_bytes}")
    return data


@router.get("/v1/dataset/adapters/{name}/download", dependencies=[Depends(require_admin)])
async def download_adapter(name: str):
    """어댑터 디렉토리를 tar.gz 으로 스트리밍 (Phase Z-3).

    백업·운영 인계용. 200MB 초과 어댑터는 SSH/scp 권장 (메모리 보호).
    """
    if not _OUTPUT_NAME_RE.match(name):
        raise HTTPException(status_code=422, detail="name 형식 오류")
    settings = get_settings()
    target = Path(settings.dataset_dir).parent / "models" / name
    if not target.exists() or not target.is_dir():
        raise HTTPException(status_code=404, detail=f"어댑터 '{name}' 없음")

    try:
        data = _build_tar_gz_bytes(target, _DOWNLOAD_MAX_BYTES)
    except ValueError as e:
        raise HTTPException(
            status_code=413,
            detail=f"어댑터 크기 초과: {e}. SSH/scp 사용 권장.",
        ) from e

    return StreamingResponse(
        io.BytesIO(data),
        media_type="application/gzip",
        headers={
            "Content-Disposition": f'attachment; filename="{name}.tar.gz"',
            "Content-Length": str(len(data)),
        },
    )
