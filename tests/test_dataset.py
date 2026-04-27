"""/v1/dataset/upload 라우트 회귀 테스트 — Phase 2 수신 인프라.

커버리지:
  1. 정상 업로드: 올바른 파일명 + admin 토큰 → 200 + {ok, filename, size_bytes, line_count}
  2. 인증 거부: X-API-Key 로 접근 시 403
  3. 파일명 거부: 잘못된 패턴 → 422
  4. 충돌 처리: 동일 파일명 재업로드 시 409 / ?overwrite=true 이면 200
"""
from __future__ import annotations

import io
import os
import tempfile

import pytest

from app.config import get_settings


# -------------------------------------------------------------------------
# 픽스처
# -------------------------------------------------------------------------

@pytest.fixture
def dataset_dir(tmp_path, monkeypatch):
    """각 테스트마다 격리된 임시 dataset_dir 사용."""
    monkeypatch.setenv("DATASET_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _jsonl_file(content: str = "") -> tuple[str, bytes, str]:
    """(filename, file_bytes, content_type) 튜플 반환."""
    if not content:
        content = (
            '{"instruction":"RSI 30 매수","input":"","output":"{\\"selectedIndices\\":[0]}"}\n'
            '{"instruction":"RSI 80 매도","input":"","output":"{\\"selectedIndices\\":[0]}"}\n'
            "\n"  # 빈 줄 — line_count 에서 제외돼야 함
        )
    return content.encode("utf-8")


# -------------------------------------------------------------------------
# 테스트 1: 정상 업로드
# -------------------------------------------------------------------------

def test_upload_success(client, admin_token, dataset_dir):
    """올바른 파일명 + admin 토큰 → 200 응답 + 메타데이터 정확."""
    filename = "trainset-2026-04-26.jsonl"
    content = _jsonl_file()

    r = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["filename"] == filename
    assert body["size_bytes"] == len(content)
    # 빈 줄 제외 2줄
    assert body["line_count"] == 2

    # 파일이 실제로 저장됐는지
    assert (dataset_dir / filename).exists()


# -------------------------------------------------------------------------
# 테스트 2: 인증 거부 — X-API-Key 로 접근
# -------------------------------------------------------------------------

def test_upload_rejected_with_api_key(client, issued_key, dataset_dir):
    """일반 X-API-Key 로는 dataset upload 불가 — 403."""
    filename = "trainset-2026-04-26.jsonl"
    content = b'{"instruction":"test","input":"","output":"{}"}\n'

    r = client.post(
        "/v1/dataset/upload",
        headers={"X-API-Key": issued_key["key"]},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )

    assert r.status_code == 403, r.text


# -------------------------------------------------------------------------
# 테스트 3: 파일명 거부
# -------------------------------------------------------------------------

@pytest.mark.parametrize(
    "bad_filename",
    [
        "dataset-2026-04-26.jsonl",        # 접두어 오류
        "trainset-2026-04-26.json",         # 확장자 오류
        "trainset-26-04-2026.jsonl",        # 날짜 순서 오류
        "trainset-2026-4-26.jsonl",         # 월 1자리
        "trainset-2026-04-26.jsonl.bak",    # 이중 확장자
        "../trainset-2026-04-26.jsonl",     # 경로 탐색 시도
    ],
)
def test_upload_bad_filename(client, admin_token, dataset_dir, bad_filename):
    """잘못된 파일명 패턴 → 422."""
    content = b'{"instruction":"test","input":"","output":"{}"}\n'

    r = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (bad_filename, io.BytesIO(content), "application/octet-stream")},
    )

    # 422 (Unprocessable Entity) 기대
    assert r.status_code == 422, f"파일명 '{bad_filename}' 는 422 기대, 실제: {r.status_code} / {r.text}"


# -------------------------------------------------------------------------
# 테스트 4: 충돌 처리
# -------------------------------------------------------------------------

def test_upload_conflict_without_overwrite(client, admin_token, dataset_dir):
    """동일 파일명 두 번째 업로드 시 ?overwrite=true 없으면 409."""
    filename = "trainset-2026-04-26.jsonl"
    content = b'{"instruction":"test","input":"","output":"{}"}\n'

    # 첫 번째 업로드 — 성공
    r1 = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )
    assert r1.status_code == 200

    # 두 번째 업로드 — 충돌
    r2 = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )
    assert r2.status_code == 409, r2.text


def test_upload_conflict_with_overwrite(client, admin_token, dataset_dir):
    """?overwrite=true 이면 동일 파일명도 200."""
    filename = "trainset-2026-04-26.jsonl"
    content = b'{"instruction":"test","input":"","output":"{}"}\n'

    # 첫 업로드
    client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )

    # 두 번째 — overwrite=true
    new_content = (
        b'{"instruction":"RSI 30 overwrite","input":"","output":"{}"}\n'
        b'{"instruction":"overwrite 2","input":"","output":"{}"}\n'
    )
    r = client.post(
        "/v1/dataset/upload?overwrite=true",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(new_content), "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    assert r.json()["line_count"] == 2
