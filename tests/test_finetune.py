"""/v1/dataset/train 라우트 + FineTuneJobRegistry 회귀 테스트 (Phase R).

커버리지:
  1. submit 정상 — fake worker 로 라이프사이클 (queued → running → completed)
  2. dataset 미존재 → 404
  3. 잘못된 dataset_filename → 422
  4. 잘못된 output_name → 422
  5. 동시 실행 한도 초과 → 429
  6. cancel running job → SIGTERM 후 cancelled
  7. cleanup terminal job → 메타·로그 삭제
  8. running job 의 cleanup 거부

테스트 격리:
- DATASET_DIR / FINETUNE_JOBS_DIR / FINETUNE_LOG_DIR 모두 임시 경로
- M4_FINETUNE_FAKE_WORKER=1 로 echo subprocess 사용 (실제 LoRA 학습 없음)
"""
from __future__ import annotations

import io
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx as _httpx
import pytest
import respx as _respx

from app.config import get_settings
from app.routes.finetune import _reset_registry_cache


# -------------------------------------------------------------------------
# 픽스처
# -------------------------------------------------------------------------

@pytest.fixture
def trainset_paths(tmp_path, monkeypatch):
    """DATASET_DIR / FINETUNE_JOBS_DIR / FINETUNE_LOG_DIR 모두 tmp_path 하위."""
    ds_dir = tmp_path / "trainset"
    jobs_dir = tmp_path / "jobs"
    log_dir = tmp_path / "jobs" / "logs"
    ds_dir.mkdir(parents=True)
    jobs_dir.mkdir(parents=True)
    log_dir.mkdir(parents=True)

    monkeypatch.setenv("DATASET_DIR", str(ds_dir))
    monkeypatch.setenv("FINETUNE_JOBS_DIR", str(jobs_dir))
    monkeypatch.setenv("FINETUNE_LOG_DIR", str(log_dir))
    monkeypatch.setenv("FINETUNE_FAKE_WORKER", "true")
    monkeypatch.setenv("FINETUNE_MAX_CONCURRENT_JOBS", "1")
    monkeypatch.setenv("FINETUNE_MIN_DATASET_LINES", "1")  # 테스트는 1건만으로 충분
    get_settings.cache_clear()
    _reset_registry_cache()

    # 정상 trainset 파일 1개 시드 (도메인 suffix 부착)
    (ds_dir / "trainset-2026-05-01-domestic.jsonl").write_text(
        '{"messages":[],"metadata":{"signal_id":1}}\n', encoding="utf-8",
    )

    yield {"ds_dir": ds_dir, "jobs_dir": jobs_dir, "log_dir": log_dir}

    get_settings.cache_clear()
    _reset_registry_cache()


def _wait_terminal(client, admin_token, job_id: str, timeout: float = 5.0) -> dict:
    """fake worker 가 완료될 때까지 status 폴링."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/v1/dataset/train/{job_id}", headers={"X-Admin-Token": admin_token})
        assert r.status_code == 200, r.text
        data = r.json()
        if data["status"] in ("completed", "failed", "cancelled"):
            return data
        time.sleep(0.1)
    pytest.fail(f"job {job_id} did not reach terminal in {timeout}s — status={data['status']}")


# -------------------------------------------------------------------------
# 1. submit 정상 — fake worker 라이프사이클
# -------------------------------------------------------------------------

def test_submit_lifecycle_completed(client, admin_token, trainset_paths):
    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    job_id = body["job_id"]
    assert body["output_name"] == "analyst-domestic-2026-05-01"
    assert body["status"] in ("running", "queued")

    final = _wait_terminal(client, admin_token, job_id)
    assert final["status"] == "completed"
    assert "log_tail" in final
    assert "[fake] start dataset=" in final["log_tail"]


# -------------------------------------------------------------------------
# 2. dataset 미존재
# -------------------------------------------------------------------------

def test_submit_dataset_missing_returns_404(client, admin_token, trainset_paths):
    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-1999-12-31-overseas.jsonl"},
    )
    assert r.status_code == 404, r.text


# -------------------------------------------------------------------------
# 3. 잘못된 dataset_filename
# -------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad",
    [
        "../trainset-2026-05-01.jsonl",
        "trainset-99-1-1.jsonl",
        "trainset-2026-05-01-crypto.jsonl",
        "evilfile.jsonl",
    ],
)
def test_submit_bad_filename_returns_422(client, admin_token, trainset_paths, bad):
    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": bad},
    )
    assert r.status_code == 422, r.text


# -------------------------------------------------------------------------
# 4. 잘못된 output_name
# -------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_name",
    [
        "Analyst-V1",         # 대문자
        "../adapter",          # 경로 탐색
        "name with space",
    ],
)
def test_submit_bad_output_name_returns_422(client, admin_token, trainset_paths, bad_name):
    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={
            "dataset_filename": "trainset-2026-05-01-domestic.jsonl",
            "output_name": bad_name,
        },
    )
    assert r.status_code == 422, f"bad_name='{bad_name}' returned {r.status_code}"


# -------------------------------------------------------------------------
# 5. 동시 실행 한도 초과 → 429
# -------------------------------------------------------------------------

def test_submit_concurrent_limit_returns_429(client, admin_token, trainset_paths, monkeypatch):
    """Phase T 이후: max_queued=0 강제 시 첫 번째 running 상태에서 두 번째는 429.
    (max_queued > 0 이면 두 번째는 queued 로 진입 — Phase T 자동 큐잉 동작)"""
    (trainset_paths["ds_dir"] / "trainset-2026-05-01-overseas.jsonl").write_text(
        '{"messages":[]}\n', encoding="utf-8",
    )
    monkeypatch.setenv("FINETUNE_MAX_QUEUED", "0")
    get_settings.cache_clear()
    _reset_registry_cache()

    r1 = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"},
    )
    assert r1.status_code == 200

    r2 = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-overseas.jsonl"},
    )
    assert r2.status_code == 429, r2.text

    _wait_terminal(client, admin_token, r1.json()["job_id"])


# -------------------------------------------------------------------------
# 6. cancel running job
# -------------------------------------------------------------------------

def test_cancel_running_job(client, admin_token, trainset_paths):
    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"},
    )
    job_id = r.json()["job_id"]

    # 즉시 취소
    rd = client.delete(f"/v1/dataset/train/{job_id}", headers={"X-Admin-Token": admin_token})
    assert rd.status_code == 200, rd.text
    assert rd.json()["action"] == "cancelled"

    rg = client.get(f"/v1/dataset/train/{job_id}", headers={"X-Admin-Token": admin_token})
    assert rg.json()["status"] == "cancelled"


# -------------------------------------------------------------------------
# 7. cleanup terminal job
# -------------------------------------------------------------------------

def test_cleanup_completed_job(client, admin_token, trainset_paths):
    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"},
    )
    job_id = r.json()["job_id"]
    _wait_terminal(client, admin_token, job_id)

    # cleanup
    rd = client.delete(f"/v1/dataset/train/{job_id}", headers={"X-Admin-Token": admin_token})
    assert rd.status_code == 200
    assert rd.json()["action"] == "cleaned"

    # 이후 GET → 404
    rg = client.get(f"/v1/dataset/train/{job_id}", headers={"X-Admin-Token": admin_token})
    assert rg.status_code == 404


# -------------------------------------------------------------------------
# 8. list_jobs
# -------------------------------------------------------------------------

def test_list_jobs(client, admin_token, trainset_paths):
    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"},
    )
    job_id = r.json()["job_id"]
    _wait_terminal(client, admin_token, job_id)

    rl = client.get("/v1/dataset/train", headers={"X-Admin-Token": admin_token})
    assert rl.status_code == 200
    jobs = rl.json()["jobs"]
    assert len(jobs) >= 1
    assert any(j["job_id"] == job_id for j in jobs)


# -------------------------------------------------------------------------
# 9. 인증 — X-API-Key 거부
# -------------------------------------------------------------------------

# -------------------------------------------------------------------------
# Phase T — 자동 큐잉
# -------------------------------------------------------------------------

def test_submit_queues_when_concurrent_full(client, admin_token, trainset_paths, monkeypatch):
    """첫 번째는 running, 두 번째는 queued, 세 번째는 queued — 큐 깊이 5 이내."""
    # 데이터셋 두 개 추가
    (trainset_paths["ds_dir"] / "trainset-2026-05-01-overseas.jsonl").write_text(
        '{"messages":[]}\n', encoding="utf-8",
    )
    (trainset_paths["ds_dir"] / "trainset-2026-05-02-domestic.jsonl").write_text(
        '{"messages":[]}\n', encoding="utf-8",
    )
    monkeypatch.setenv("FINETUNE_MAX_QUEUED", "5")
    get_settings.cache_clear()
    _reset_registry_cache()

    r1 = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "running"

    r2 = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-overseas.jsonl"},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "queued"

    r3 = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-02-domestic.jsonl"},
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "queued"

    # 모든 job 완료까지 대기 (자동 큐 시작 검증)
    for r in (r1, r2, r3):
        _wait_terminal(client, admin_token, r.json()["job_id"], timeout=15.0)

    rl = client.get("/v1/dataset/train", headers={"X-Admin-Token": admin_token})
    statuses = [j["status"] for j in rl.json()["jobs"]]
    assert statuses.count("completed") == 3, statuses


def test_submit_returns_429_when_queue_full(client, admin_token, trainset_paths, monkeypatch):
    """max_queued=1 + 이미 1 running + 1 queued → 세 번째는 429."""
    for d in ("overseas", "extra1", "extra2"):
        # extra* 는 도메인 suffix 가 아니므로 unsuffixed 형식으로 시드
        pass
    (trainset_paths["ds_dir"] / "trainset-2026-05-01-overseas.jsonl").write_text(
        '{"messages":[]}\n', encoding="utf-8",
    )
    (trainset_paths["ds_dir"] / "trainset-2026-05-02-domestic.jsonl").write_text(
        '{"messages":[]}\n', encoding="utf-8",
    )
    monkeypatch.setenv("FINETUNE_MAX_QUEUED", "1")
    get_settings.cache_clear()
    _reset_registry_cache()

    r1 = client.post("/v1/dataset/train", headers={"X-Admin-Token": admin_token},
                     json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"})
    r2 = client.post("/v1/dataset/train", headers={"X-Admin-Token": admin_token},
                     json={"dataset_filename": "trainset-2026-05-01-overseas.jsonl"})
    r3 = client.post("/v1/dataset/train", headers={"X-Admin-Token": admin_token},
                     json={"dataset_filename": "trainset-2026-05-02-domestic.jsonl"})

    assert r1.status_code == 200 and r1.json()["status"] == "running"
    assert r2.status_code == 200 and r2.json()["status"] == "queued"
    assert r3.status_code == 429, r3.text

    _wait_terminal(client, admin_token, r1.json()["job_id"], timeout=15.0)
    _wait_terminal(client, admin_token, r2.json()["job_id"], timeout=15.0)


def test_cancel_queued_job_immediate(client, admin_token, trainset_paths, monkeypatch):
    """queued 상태 job 은 PID 없이 바로 cancelled."""
    (trainset_paths["ds_dir"] / "trainset-2026-05-01-overseas.jsonl").write_text(
        '{"messages":[]}\n', encoding="utf-8",
    )
    monkeypatch.setenv("FINETUNE_MAX_QUEUED", "5")
    get_settings.cache_clear()
    _reset_registry_cache()

    r1 = client.post("/v1/dataset/train", headers={"X-Admin-Token": admin_token},
                     json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"})
    r2 = client.post("/v1/dataset/train", headers={"X-Admin-Token": admin_token},
                     json={"dataset_filename": "trainset-2026-05-01-overseas.jsonl"})
    assert r2.json()["status"] == "queued"

    # queued 즉시 취소
    rd = client.delete(f"/v1/dataset/train/{r2.json()['job_id']}",
                       headers={"X-Admin-Token": admin_token})
    assert rd.status_code == 200
    assert rd.json()["action"] == "cancelled"

    rg = client.get(f"/v1/dataset/train/{r2.json()['job_id']}",
                    headers={"X-Admin-Token": admin_token})
    assert rg.json()["status"] == "cancelled"
    assert rg.json().get("pid") is None  # 워커 미시작 → PID 없음

    _wait_terminal(client, admin_token, r1.json()["job_id"], timeout=15.0)


def test_cancel_running_starts_next_queued(client, admin_token, trainset_paths, monkeypatch):
    """running cancel 후 큐 풀려서 다음 queued 자동 시작."""
    (trainset_paths["ds_dir"] / "trainset-2026-05-01-overseas.jsonl").write_text(
        '{"messages":[]}\n', encoding="utf-8",
    )
    monkeypatch.setenv("FINETUNE_MAX_QUEUED", "5")
    get_settings.cache_clear()
    _reset_registry_cache()

    r1 = client.post("/v1/dataset/train", headers={"X-Admin-Token": admin_token},
                     json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"})
    r2 = client.post("/v1/dataset/train", headers={"X-Admin-Token": admin_token},
                     json={"dataset_filename": "trainset-2026-05-01-overseas.jsonl"})
    assert r2.json()["status"] == "queued"

    client.delete(f"/v1/dataset/train/{r1.json()['job_id']}",
                  headers={"X-Admin-Token": admin_token})

    # 두 번째 job 이 자동으로 running → completed
    _wait_terminal(client, admin_token, r2.json()["job_id"], timeout=15.0)
    rg = client.get(f"/v1/dataset/train/{r2.json()['job_id']}",
                    headers={"X-Admin-Token": admin_token})
    assert rg.json()["status"] == "completed"


# -------------------------------------------------------------------------
# Phase U — 코퍼스 가드 + 자동 버전
# -------------------------------------------------------------------------

def test_min_lines_guard_returns_422(client, admin_token, trainset_paths, monkeypatch):
    """라인 수 < min 이면 422, 학습 시작 안 됨."""
    monkeypatch.setenv("FINETUNE_MIN_DATASET_LINES", "10")
    get_settings.cache_clear()
    _reset_registry_cache()
    # 5건짜리 dataset 시드 (min=10 미만)
    small = trainset_paths["ds_dir"] / "trainset-2026-05-02-domestic.jsonl"
    small.write_text("\n".join('{"messages":[]}' for _ in range(5)) + "\n",
                     encoding="utf-8")

    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-02-domestic.jsonl"},
    )
    assert r.status_code == 422, r.text
    assert "라인 수 부족" in r.json()["detail"]


def test_min_lines_guard_passes_at_threshold(client, admin_token, trainset_paths, monkeypatch):
    """min=2, 라인 2건 이면 통과."""
    monkeypatch.setenv("FINETUNE_MIN_DATASET_LINES", "2")
    get_settings.cache_clear()
    _reset_registry_cache()
    big = trainset_paths["ds_dir"] / "trainset-2026-05-03-domestic.jsonl"
    big.write_text('{"messages":[]}\n{"messages":[]}\n', encoding="utf-8")

    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-03-domestic.jsonl"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["dataset_lines"] == 2
    _wait_terminal(client, admin_token, r.json()["job_id"], timeout=15.0)


def test_auto_version_on_collision(client, admin_token, trainset_paths):
    """같은 base 두 번 → 첫 번째 base, 두 번째 -v2."""
    r1 = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"},
    )
    assert r1.status_code == 200
    body1 = r1.json()
    assert body1["output_name"] == "analyst-domestic-2026-05-01"
    assert body1["auto_versioned"] is False
    _wait_terminal(client, admin_token, body1["job_id"], timeout=15.0)

    # adapter_dir 가 디스크에 생긴 척 — fake worker 는 실제 디렉토리 안 만듦.
    # output_root = ds_dir.parent / 'models'
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    adapter_root.mkdir(parents=True, exist_ok=True)
    (adapter_root / "analyst-domestic-2026-05-01").mkdir(exist_ok=True)

    r2 = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"},
    )
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2["output_name"] == "analyst-domestic-2026-05-01-v2"
    assert body2["auto_versioned"] is True
    _wait_terminal(client, admin_token, body2["job_id"], timeout=15.0)


def test_explicit_output_name_collision_returns_409(client, admin_token, trainset_paths):
    """명시적 output_name 충돌 시 409 (자동 버전 안 함)."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    adapter_root.mkdir(parents=True, exist_ok=True)
    (adapter_root / "my-custom-adapter").mkdir(exist_ok=True)

    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={
            "dataset_filename": "trainset-2026-05-01-domestic.jsonl",
            "output_name": "my-custom-adapter",
        },
    )
    assert r.status_code == 409, r.text
    assert "이미 존재" in r.json()["detail"]


# -------------------------------------------------------------------------
# Phase V — overwrite 옵션 + Modelfile LABEL + 어댑터 목록
# -------------------------------------------------------------------------

def test_overwrite_true_recreates_existing_adapter(client, admin_token, trainset_paths):
    """명시적 output_name 충돌 + overwrite=true → 기존 디렉토리 삭제 후 재학습."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    adapter_root.mkdir(parents=True, exist_ok=True)
    target = adapter_root / "my-custom-adapter"
    target.mkdir(exist_ok=True)
    (target / "stale.txt").write_text("old", encoding="utf-8")

    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={
            "dataset_filename": "trainset-2026-05-01-domestic.jsonl",
            "output_name": "my-custom-adapter",
            "overwrite": True,
        },
    )
    assert r.status_code == 200, r.text
    # 기존 stale.txt 삭제됐는지 — overwrite 가 디렉토리 통째로 제거
    assert not (target / "stale.txt").exists()
    _wait_terminal(client, admin_token, r.json()["job_id"], timeout=15.0)


def test_overwrite_false_default_returns_409(client, admin_token, trainset_paths):
    """overwrite 미지정(=false) + 충돌 → 409 (Phase U 동작 유지)."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    adapter_root.mkdir(parents=True, exist_ok=True)
    (adapter_root / "my-adapter").mkdir(exist_ok=True)

    r = client.post(
        "/v1/dataset/train",
        headers={"X-Admin-Token": admin_token},
        json={
            "dataset_filename": "trainset-2026-05-01-domestic.jsonl",
            "output_name": "my-adapter",
        },
    )
    assert r.status_code == 409, r.text


def test_adapters_empty_returns_empty_list(client, admin_token, trainset_paths):
    """models/ 디렉토리 없거나 비어 있으면 []."""
    r = client.get("/v1/dataset/adapters", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 200
    assert r.json()["adapters"] == []


def test_adapters_with_modelfile_labels(client, admin_token, trainset_paths):
    """어댑터 디렉토리 + Modelfile LABEL 파싱."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    a = adapter_root / "analyst-domestic-2026-05-01"
    a.mkdir(parents=True, exist_ok=True)
    (a / "Modelfile").write_text(
        "FROM qwen2.5:14b\n"
        "ADAPTER /tmp/x\n"
        "LABEL trained_at=2026-05-01T03:15:42Z\n"
        "LABEL dataset_lines=547\n"
        "LABEL base_model=qwen2.5:14b\n"
        "LABEL output_name=analyst-domestic-2026-05-01\n",
        encoding="utf-8",
    )

    r = client.get("/v1/dataset/adapters", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 200
    items = r.json()["adapters"]
    assert len(items) == 1
    item = items[0]
    assert item["name"] == "analyst-domestic-2026-05-01"
    assert item["has_modelfile"] is True
    labels = item["modelfile_labels"]
    assert labels["trained_at"] == "2026-05-01T03:15:42Z"
    assert labels["dataset_lines"] == "547"
    assert labels["base_model"] == "qwen2.5:14b"


def test_adapters_without_modelfile(client, admin_token, trainset_paths):
    """Modelfile 없는 어댑터도 목록에 포함 (has_modelfile=false)."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    (adapter_root / "incomplete-adapter").mkdir(parents=True, exist_ok=True)

    r = client.get("/v1/dataset/adapters", headers={"X-Admin-Token": admin_token})
    items = r.json()["adapters"]
    assert any(i["name"] == "incomplete-adapter" and i["has_modelfile"] is False for i in items)


def test_adapters_route_requires_admin(client, issued_key, trainset_paths):
    r = client.get("/v1/dataset/adapters", headers={"X-API-Key": issued_key["key"]})
    assert r.status_code == 403


# -------------------------------------------------------------------------
# Phase W — 어댑터 cleanup + 노후 필터
# -------------------------------------------------------------------------

def _seed_adapter(adapter_root: Path, name: str, mtime_days_ago: int | None = None) -> Path:
    """테스트용 어댑터 디렉토리 시드 + Modelfile + mtime 조정."""
    adapter_root.mkdir(parents=True, exist_ok=True)
    d = adapter_root / name
    d.mkdir(exist_ok=True)
    (d / "Modelfile").write_text(
        f"FROM qwen2.5:14b\nADAPTER /tmp/x\nLABEL output_name={name}\n",
        encoding="utf-8",
    )
    if mtime_days_ago is not None:
        import os, time
        target = time.time() - mtime_days_ago * 86400
        os.utime(d, (target, target))
    return d


def test_delete_adapter_removes_directory(client, admin_token, trainset_paths):
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    d = _seed_adapter(adapter_root, "analyst-domestic-2026-01-01")
    assert d.exists()

    # Phase X 이후 — Ollama API 호출 mock (delete_ollama=true 기본)
    with _respx.mock(base_url="http://localhost:11434", assert_all_called=False) as mock:
        mock.delete("/api/delete").mock(return_value=_httpx.Response(200, json={"status": "ok"}))
        r = client.delete(
            "/v1/dataset/adapters/analyst-domestic-2026-01-01",
            headers={"X-Admin-Token": admin_token},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["name"] == "analyst-domestic-2026-01-01"
    assert body["action"] == "deleted"
    assert not d.exists()


def test_delete_adapter_404_when_missing(client, admin_token, trainset_paths):
    r = client.delete(
        "/v1/dataset/adapters/analyst-domestic-2026-01-01",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 404


def test_delete_adapter_bad_name_returns_422(client, admin_token, trainset_paths):
    r = client.delete(
        "/v1/dataset/adapters/Bad Name!",
        headers={"X-Admin-Token": admin_token},
    )
    # FastAPI 가 path parsing 시 spaces 등 처리 — 422 또는 404 (라우트 매치 실패)
    assert r.status_code in (404, 422)


def test_adapters_age_days_field(client, admin_token, trainset_paths):
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_adapter(adapter_root, "analyst-domestic-recent", mtime_days_ago=2)
    _seed_adapter(adapter_root, "analyst-domestic-old", mtime_days_ago=45)

    r = client.get("/v1/dataset/adapters", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 200
    by_name = {a["name"]: a for a in r.json()["adapters"]}
    assert by_name["analyst-domestic-recent"]["age_days"] in (1, 2, 3)
    assert by_name["analyst-domestic-old"]["age_days"] in (44, 45, 46)


def test_adapters_older_than_days_filter(client, admin_token, trainset_paths):
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_adapter(adapter_root, "analyst-domestic-recent", mtime_days_ago=2)
    _seed_adapter(adapter_root, "analyst-domestic-old", mtime_days_ago=45)

    r = client.get(
        "/v1/dataset/adapters?older_than_days=30",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200
    names = [a["name"] for a in r.json()["adapters"]]
    assert "analyst-domestic-old" in names
    assert "analyst-domestic-recent" not in names


def test_delete_adapter_requires_admin(client, issued_key, trainset_paths):
    r = client.delete(
        "/v1/dataset/adapters/foo",
        headers={"X-API-Key": issued_key["key"]},
    )
    assert r.status_code == 403


# -------------------------------------------------------------------------
# Phase X — Archive 옵션 + Ollama 태그 자동 삭제
# -------------------------------------------------------------------------

def test_delete_adapter_archive_moves_to_archive_dir(client, admin_token, trainset_paths):
    """archive=true → data/models/archive/{name}.{ts} 로 이동, 원본 사라짐."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    d = _seed_adapter(adapter_root, "analyst-domestic-2026-01-01")

    with _respx.mock(base_url="http://localhost:11434", assert_all_called=False) as mock:
        mock.delete("/api/delete").mock(return_value=_httpx.Response(200, json={"status": "ok"}))
        r = client.delete(
            "/v1/dataset/adapters/analyst-domestic-2026-01-01?archive=true",
            headers={"X-Admin-Token": admin_token},
        )

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["action"] == "archived"
    assert body["archived_path"] is not None
    assert "archive/" in body["archived_path"]
    assert not d.exists()  # 원본 디렉토리 사라짐
    # archive 디렉토리에 이동된 파일 존재
    archive_root = adapter_root / "archive"
    archived = list(archive_root.glob("analyst-domestic-2026-01-01.*"))
    assert len(archived) == 1


def test_delete_adapter_calls_ollama_api(client, admin_token, trainset_paths):
    """delete_ollama=true (기본값) → Ollama DELETE /api/delete 호출."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_adapter(adapter_root, "analyst-test-ollama")

    with _respx.mock(base_url="http://localhost:11434", assert_all_called=False) as mock:
        route = mock.delete("/api/delete").mock(return_value=_httpx.Response(200, json={"status": "ok"}))
        r = client.delete(
            "/v1/dataset/adapters/analyst-test-ollama",
            headers={"X-Admin-Token": admin_token},
        )

    assert r.status_code == 200, r.text
    assert route.called
    assert r.json()["ollama_status"]["deleted"] is True
    assert r.json()["ollama_status"]["error"] is None


def test_delete_adapter_skip_ollama_when_disabled(client, admin_token, trainset_paths):
    """delete_ollama=false → Ollama API 호출 안 함."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_adapter(adapter_root, "analyst-skip-ollama")

    with _respx.mock(base_url="http://localhost:11434", assert_all_called=False) as mock:
        route = mock.delete("/api/delete").mock(return_value=_httpx.Response(200))
        r = client.delete(
            "/v1/dataset/adapters/analyst-skip-ollama?delete_ollama=false",
            headers={"X-Admin-Token": admin_token},
        )

    assert r.status_code == 200
    assert not route.called
    assert r.json()["ollama_status"] is None


def test_delete_adapter_ollama_failure_graceful(client, admin_token, trainset_paths):
    """Ollama API 실패해도 디스크 삭제는 진행 + ollama_status.error 채워짐."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    d = _seed_adapter(adapter_root, "analyst-ollama-fail")

    with _respx.mock(base_url="http://localhost:11434", assert_all_called=False) as mock:
        mock.delete("/api/delete").mock(side_effect=_httpx.ConnectError("boom"))
        r = client.delete(
            "/v1/dataset/adapters/analyst-ollama-fail",
            headers={"X-Admin-Token": admin_token},
        )

    assert r.status_code == 200, r.text
    assert not d.exists()  # 디스크는 삭제됨
    assert r.json()["ollama_status"]["deleted"] is False
    assert "boom" in r.json()["ollama_status"]["error"]


def test_delete_adapter_ollama_404_treated_as_success(client, admin_token, trainset_paths):
    """Ollama 가 404 (이미 없음) 반환 → success 처리."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_adapter(adapter_root, "analyst-already-gone")

    with _respx.mock(base_url="http://localhost:11434", assert_all_called=False) as mock:
        mock.delete("/api/delete").mock(return_value=_httpx.Response(404, text="not found"))
        r = client.delete(
            "/v1/dataset/adapters/analyst-already-gone",
            headers={"X-Admin-Token": admin_token},
        )

    assert r.status_code == 200
    assert r.json()["ollama_status"]["deleted"] is True


def test_list_adapters_excludes_archive_dir(client, admin_token, trainset_paths):
    """archive/ 디렉토리는 list_adapters 응답에 포함 안 됨."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_adapter(adapter_root, "analyst-active")
    archive_root = adapter_root / "archive"
    archive_root.mkdir(parents=True, exist_ok=True)
    (archive_root / "analyst-old.20251201T000000Z").mkdir()  # 가짜 archive 항목

    r = client.get("/v1/dataset/adapters", headers={"X-Admin-Token": admin_token})
    names = [a["name"] for a in r.json()["adapters"]]
    assert "analyst-active" in names
    assert "archive" not in names


# -------------------------------------------------------------------------
# Phase Y — Archive 목록 + Restore
# -------------------------------------------------------------------------

def _seed_archive(adapter_root: Path, base: str, ts: str = "20260501T141503Z") -> Path:
    """archive/{base}.{ts} 디렉토리 + Modelfile 시드."""
    archive_root = adapter_root / "archive"
    archive_root.mkdir(parents=True, exist_ok=True)
    d = archive_root / f"{base}.{ts}"
    d.mkdir(exist_ok=True)
    (d / "Modelfile").write_text(
        f"FROM qwen2.5:14b\nADAPTER /tmp/x\nLABEL output_name={base}\n"
        f"LABEL trained_at=2026-04-30T03:00:00Z\n",
        encoding="utf-8",
    )
    return d


def test_list_archived_empty(client, admin_token, trainset_paths):
    r = client.get(
        "/v1/dataset/adapters/archive",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200
    assert r.json() == {"archived": []}


def test_list_archived_returns_meta(client, admin_token, trainset_paths):
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_archive(adapter_root, "analyst-domestic-2026-05-01", "20260501T030000Z")
    _seed_archive(adapter_root, "analyst-overseas-2026-05-01", "20260501T040000Z")

    r = client.get(
        "/v1/dataset/adapters/archive",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200
    items = r.json()["archived"]
    assert len(items) == 2
    by_orig = {a["original_name"]: a for a in items}
    dom = by_orig["analyst-domestic-2026-05-01"]
    assert dom["archived_name"] == "analyst-domestic-2026-05-01.20260501T030000Z"
    assert dom["modelfile_labels"]["output_name"] == "analyst-domestic-2026-05-01"
    assert dom["age_days"] >= 0


def test_list_archived_skips_invalid_names(client, admin_token, trainset_paths):
    """archive 안의 형식 외 디렉토리는 무시."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    archive_root = adapter_root / "archive"
    archive_root.mkdir(parents=True, exist_ok=True)
    (archive_root / "random-folder").mkdir()        # ts 없음
    (archive_root / "analyst.bad-ts-format").mkdir()  # 형식 외 ts
    _seed_archive(adapter_root, "analyst-valid", "20260501T030000Z")

    r = client.get(
        "/v1/dataset/adapters/archive",
        headers={"X-Admin-Token": admin_token},
    )
    items = r.json()["archived"]
    names = [a["original_name"] for a in items]
    assert names == ["analyst-valid"]


def test_restore_basic(client, admin_token, trainset_paths):
    """archive 항목을 active 로 이동, original_name 으로 복원."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    archived = _seed_archive(adapter_root, "analyst-domestic-2026-05-01", "20260501T030000Z")
    assert archived.exists()

    r = client.post(
        "/v1/dataset/adapters/restore",
        headers={"X-Admin-Token": admin_token},
        json={"archived_name": "analyst-domestic-2026-05-01.20260501T030000Z"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["restored_to"] == "analyst-domestic-2026-05-01"
    assert (adapter_root / "analyst-domestic-2026-05-01").is_dir()
    assert not archived.exists()  # archive 에서 제거


def test_restore_with_target_name(client, admin_token, trainset_paths):
    """target_name 명시 → 새 이름으로 복원."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_archive(adapter_root, "analyst-domestic-2026-05-01", "20260501T030000Z")

    r = client.post(
        "/v1/dataset/adapters/restore",
        headers={"X-Admin-Token": admin_token},
        json={
            "archived_name": "analyst-domestic-2026-05-01.20260501T030000Z",
            "target_name":   "analyst-domestic-restored",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["restored_to"] == "analyst-domestic-restored"
    assert (adapter_root / "analyst-domestic-restored").is_dir()


def test_restore_collision_returns_409(client, admin_token, trainset_paths):
    """target 충돌 + overwrite=false → 409."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_archive(adapter_root, "analyst-domestic-2026-05-01", "20260501T030000Z")
    _seed_adapter(adapter_root, "analyst-domestic-2026-05-01")  # active 슬롯 점유

    r = client.post(
        "/v1/dataset/adapters/restore",
        headers={"X-Admin-Token": admin_token},
        json={"archived_name": "analyst-domestic-2026-05-01.20260501T030000Z"},
    )
    assert r.status_code == 409, r.text


def test_restore_overwrite_true_replaces_existing(client, admin_token, trainset_paths):
    """overwrite=true → 기존 active 삭제 후 archive 항목 복원."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_archive(adapter_root, "analyst-domestic-2026-05-01", "20260501T030000Z")
    active = _seed_adapter(adapter_root, "analyst-domestic-2026-05-01")
    (active / "marker.txt").write_text("old", encoding="utf-8")

    r = client.post(
        "/v1/dataset/adapters/restore",
        headers={"X-Admin-Token": admin_token},
        json={
            "archived_name": "analyst-domestic-2026-05-01.20260501T030000Z",
            "overwrite":     True,
        },
    )
    assert r.status_code == 200, r.text
    # 기존 active 삭제됨 (marker.txt 사라짐, archive Modelfile 으로 교체)
    assert not (adapter_root / "analyst-domestic-2026-05-01" / "marker.txt").exists()
    assert (adapter_root / "analyst-domestic-2026-05-01" / "Modelfile").exists()


def test_restore_404_when_archived_not_found(client, admin_token, trainset_paths):
    r = client.post(
        "/v1/dataset/adapters/restore",
        headers={"X-Admin-Token": admin_token},
        json={"archived_name": "analyst-domestic-2026-05-01.20260501T030000Z"},
    )
    assert r.status_code == 404


def test_restore_bad_archived_name_returns_422(client, admin_token, trainset_paths):
    r = client.post(
        "/v1/dataset/adapters/restore",
        headers={"X-Admin-Token": admin_token},
        json={"archived_name": "not-an-archive-format"},
    )
    assert r.status_code == 422


def test_archive_restore_routes_require_admin(client, issued_key, trainset_paths):
    headers = {"X-API-Key": issued_key["key"]}
    r1 = client.get("/v1/dataset/adapters/archive", headers=headers)
    assert r1.status_code == 403
    r2 = client.post(
        "/v1/dataset/adapters/restore",
        headers=headers,
        json={"archived_name": "x.20260501T030000Z"},
    )
    assert r2.status_code == 403


# -------------------------------------------------------------------------
# Phase Z — Bulk cleanup, archive cleanup, download, LABEL rewrite
# -------------------------------------------------------------------------

import tarfile as _tarfile
import io as _io


def test_bulk_cleanup_archive_action(client, admin_token, trainset_paths):
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_adapter(adapter_root, "analyst-old-1", mtime_days_ago=45)
    _seed_adapter(adapter_root, "analyst-old-2", mtime_days_ago=60)
    _seed_adapter(adapter_root, "analyst-recent", mtime_days_ago=5)

    with _respx.mock(base_url="http://localhost:11434", assert_all_called=False) as mock:
        mock.delete("/api/delete").mock(return_value=_httpx.Response(200))
        r = client.post(
            "/v1/dataset/adapters/cleanup",
            headers={"X-Admin-Token": admin_token},
            json={"older_than_days": 30, "action": "archive"},
        )

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["processed"] == 2
    names = sorted(e["name"] for e in body["results"])
    assert names == ["analyst-old-1", "analyst-old-2"]
    # archive 디렉토리에 이동됨
    archived = list((adapter_root / "archive").glob("analyst-old-*.*"))
    assert len(archived) == 2
    # recent 는 보존
    assert (adapter_root / "analyst-recent").exists()


def test_bulk_cleanup_delete_action(client, admin_token, trainset_paths):
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_adapter(adapter_root, "analyst-stale", mtime_days_ago=90)

    with _respx.mock(base_url="http://localhost:11434", assert_all_called=False) as mock:
        mock.delete("/api/delete").mock(return_value=_httpx.Response(200))
        r = client.post(
            "/v1/dataset/adapters/cleanup",
            headers={"X-Admin-Token": admin_token},
            json={"older_than_days": 30, "action": "delete", "delete_ollama": True},
        )

    assert r.status_code == 200
    assert r.json()["processed"] == 1
    assert not (adapter_root / "analyst-stale").exists()


def test_bulk_cleanup_no_targets(client, admin_token, trainset_paths):
    """매칭 어댑터 없으면 빈 results."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_adapter(adapter_root, "analyst-recent", mtime_days_ago=2)

    r = client.post(
        "/v1/dataset/adapters/cleanup",
        headers={"X-Admin-Token": admin_token},
        json={"older_than_days": 30, "action": "archive"},
    )
    assert r.status_code == 200
    assert r.json() == {"processed": 0, "results": []}


def test_bulk_cleanup_invalid_action_returns_422(client, admin_token, trainset_paths):
    r = client.post(
        "/v1/dataset/adapters/cleanup",
        headers={"X-Admin-Token": admin_token},
        json={"older_than_days": 30, "action": "purge"},
    )
    assert r.status_code == 422


def test_archive_cleanup_removes_old_entries(client, admin_token, trainset_paths):
    """archive 안에서 60일+ 항목 영구 삭제."""
    import os, time
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    archive_root = adapter_root / "archive"
    archive_root.mkdir(parents=True, exist_ok=True)
    # archived_at 70일 전 (timestamp suffix 기반)
    old_ts = (datetime.now(timezone.utc) - timedelta(days=70)).strftime("%Y%m%dT%H%M%SZ")
    new_ts = (datetime.now(timezone.utc) - timedelta(days=10)).strftime("%Y%m%dT%H%M%SZ")
    old_dir = archive_root / f"analyst-old.{old_ts}"
    new_dir = archive_root / f"analyst-new.{new_ts}"
    old_dir.mkdir(); new_dir.mkdir()

    r = client.post(
        "/v1/dataset/adapters/archive/cleanup",
        headers={"X-Admin-Token": admin_token},
        json={"older_than_days": 60},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["processed"] == 1
    assert body["results"][0]["archived_name"] == f"analyst-old.{old_ts}"
    assert not old_dir.exists()
    assert new_dir.exists()


def test_archive_cleanup_no_archive_dir(client, admin_token, trainset_paths):
    """archive 디렉토리 미존재 → 빈 결과."""
    r = client.post(
        "/v1/dataset/adapters/archive/cleanup",
        headers={"X-Admin-Token": admin_token},
        json={"older_than_days": 60},
    )
    assert r.status_code == 200
    assert r.json() == {"processed": 0, "results": []}


def test_download_adapter_returns_tar_gz(client, admin_token, trainset_paths):
    """다운로드 → tar.gz 정상 응답, 내부에 Modelfile 포함."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    d = _seed_adapter(adapter_root, "analyst-download")
    (d / "extra.txt").write_text("hello", encoding="utf-8")

    r = client.get(
        "/v1/dataset/adapters/analyst-download/download",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-type"] == "application/gzip"
    assert "analyst-download.tar.gz" in r.headers["content-disposition"]

    # tar 내용 검증
    with _tarfile.open(fileobj=_io.BytesIO(r.content), mode="r:gz") as tf:
        names = tf.getnames()
        assert any("Modelfile" in n for n in names)
        assert any("extra.txt" in n for n in names)


def test_download_missing_returns_404(client, admin_token, trainset_paths):
    r = client.get(
        "/v1/dataset/adapters/missing-adapter/download",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 404


def test_download_bad_name_returns_422(client, admin_token, trainset_paths):
    r = client.get(
        "/v1/dataset/adapters/Bad Name/download",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code in (404, 422)


def test_restore_label_rewrite_when_target_differs(client, admin_token, trainset_paths):
    """target_name 이 archive base 와 다르면 Modelfile LABEL output_name 갱신."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_archive(adapter_root, "analyst-domestic-2026-05-01", "20260501T030000Z")

    r = client.post(
        "/v1/dataset/adapters/restore",
        headers={"X-Admin-Token": admin_token},
        json={
            "archived_name": "analyst-domestic-2026-05-01.20260501T030000Z",
            "target_name":   "analyst-domestic-rollback",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["label_rewritten"] is True
    modelfile_text = (adapter_root / "analyst-domestic-rollback" / "Modelfile").read_text()
    assert "LABEL output_name=analyst-domestic-rollback" in modelfile_text
    assert "LABEL output_name=analyst-domestic-2026-05-01" not in modelfile_text


def test_restore_label_not_rewritten_when_target_same(client, admin_token, trainset_paths):
    """target_name 미지정 → 원본 base 유지 → LABEL 그대로."""
    adapter_root = trainset_paths["ds_dir"].parent / "models"
    _seed_archive(adapter_root, "analyst-domestic-2026-05-01", "20260501T030000Z")

    r = client.post(
        "/v1/dataset/adapters/restore",
        headers={"X-Admin-Token": admin_token},
        json={"archived_name": "analyst-domestic-2026-05-01.20260501T030000Z"},
    )
    assert r.status_code == 200
    assert r.json()["label_rewritten"] is False


def test_phase_z_routes_require_admin(client, issued_key, trainset_paths):
    """bulk cleanup / archive cleanup / download 모두 X-API-Key 거부."""
    headers = {"X-API-Key": issued_key["key"]}
    r1 = client.post("/v1/dataset/adapters/cleanup", headers=headers, json={"older_than_days": 30})
    assert r1.status_code == 403
    r2 = client.post("/v1/dataset/adapters/archive/cleanup", headers=headers, json={})
    assert r2.status_code == 403
    r3 = client.get("/v1/dataset/adapters/foo/download", headers=headers)
    assert r3.status_code == 403


def test_train_routes_require_admin(client, issued_key, trainset_paths):
    headers = {"X-API-Key": issued_key["key"]}

    r1 = client.post(
        "/v1/dataset/train",
        headers=headers,
        json={"dataset_filename": "trainset-2026-05-01-domestic.jsonl"},
    )
    assert r1.status_code == 403

    r2 = client.get("/v1/dataset/train", headers=headers)
    assert r2.status_code == 403

    r3 = client.get("/v1/dataset/train/abc123", headers=headers)
    assert r3.status_code == 403

    r4 = client.delete("/v1/dataset/train/abc123", headers=headers)
    assert r4.status_code == 403
