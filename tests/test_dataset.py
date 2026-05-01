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


# -------------------------------------------------------------------------
# Phase 2.1 — 안전장치 (B-7 검토 시 추가, 2026-04-27)
# -------------------------------------------------------------------------

def test_upload_too_large_returns_413(client, admin_token, dataset_dir, monkeypatch):
    """파일 크기 한도 초과 시 413."""
    monkeypatch.setenv("DATASET_MAX_SIZE_MB", "1")  # 1MB로 제한
    get_settings.cache_clear()

    filename = "trainset-2026-04-26.jsonl"
    # 2MB짜리 valid JSONL (한 줄당 ~50 bytes × 50000줄)
    line = b'{"instruction":"x","input":"","output":"{}"}\n'
    content = line * 50000  # ~2.3MB

    r = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )
    assert r.status_code == 413, r.text
    assert "한도" in r.json()["detail"]


def test_upload_invalid_jsonl_returns_422(client, admin_token, dataset_dir):
    """라인 중 invalid JSON 발견 시 422 + 라인 번호."""
    filename = "trainset-2026-04-26.jsonl"
    content = (
        b'{"instruction":"valid","input":"","output":"{}"}\n'
        b'this is not json\n'
        b'{"instruction":"valid2","input":"","output":"{}"}\n'
    )
    r = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )
    assert r.status_code == 422
    assert "라인 2" in r.json()["detail"]


def test_upload_empty_jsonl_returns_422(client, admin_token, dataset_dir):
    """완전히 빈 / 공백만 있는 파일은 422."""
    filename = "trainset-2026-04-26.jsonl"
    content = b'\n\n   \n'
    r = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )
    assert r.status_code == 422
    assert "유효한 라인이 없습니다" in r.json()["detail"]


def test_upload_bad_content_type_returns_415(client, admin_token, dataset_dir):
    """화이트리스트 외 content-type → 415."""
    filename = "trainset-2026-04-26.jsonl"
    content = b'{"instruction":"x","input":"","output":"{}"}\n'
    r = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "image/png")},  # 명백히 잘못된 type
    )
    assert r.status_code == 415, r.text
    assert "content-type" in r.json()["detail"]


def test_upload_atomic_write_no_partial_on_failure(client, admin_token, dataset_dir):
    """invalid JSONL 거부 시 dest 파일 생성 안 됨 (atomic write 핵심)."""
    filename = "trainset-2026-04-26.jsonl"
    content = b'not json at all\n'
    r = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )
    assert r.status_code == 422
    # dest_path 가 생기지 않아야 함
    assert not (dataset_dir / filename).exists()
    # 임시 파일도 정리됐는지
    leftovers = [p.name for p in dataset_dir.iterdir() if p.name.startswith(".")]
    assert leftovers == [], f"임시 파일 잔존: {leftovers}"


# -------------------------------------------------------------------------
# Phase 2.1 — list / get / delete 라우트
# -------------------------------------------------------------------------

def _seed(client, admin_token, filename: str, content: bytes = b'{"instruction":"x","input":"","output":"{}"}\n'):
    return client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )


def test_list_datasets_empty(client, admin_token, dataset_dir):
    r = client.get("/v1/dataset", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 200
    assert r.json() == {"files": []}


def test_list_datasets_returns_meta(client, admin_token, dataset_dir):
    _seed(client, admin_token, "trainset-2026-04-26.jsonl")
    _seed(client, admin_token, "trainset-2026-04-25.jsonl")

    r = client.get("/v1/dataset", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 200
    files = r.json()["files"]
    assert len(files) == 2
    names = sorted(f["filename"] for f in files)
    assert names == ["trainset-2026-04-25.jsonl", "trainset-2026-04-26.jsonl"]
    for f in files:
        assert f["size_bytes"] > 0
        assert "T" in f["modified_at"]  # ISO format


def test_get_dataset_returns_meta(client, admin_token, dataset_dir):
    _seed(client, admin_token, "trainset-2026-04-26.jsonl")
    r = client.get(
        "/v1/dataset/trainset-2026-04-26.jsonl",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["filename"] == "trainset-2026-04-26.jsonl"
    assert body["line_count"] == 1
    assert body["size_bytes"] > 0


def test_get_dataset_404(client, admin_token, dataset_dir):
    r = client.get(
        "/v1/dataset/trainset-2026-04-26.jsonl",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 404


def test_get_dataset_invalid_name_returns_422(client, admin_token, dataset_dir):
    """경로 탐색 차단 — 정규식 위반은 422."""
    r = client.get(
        "/v1/dataset/..%2Fetc%2Fpasswd",
        headers={"X-Admin-Token": admin_token},
    )
    # FastAPI 가 path traversal 을 자동 디코드하면 _validate_filename 에서 422
    # 또는 라우터가 url match 안 되면 404. 어느쪽이든 200 아니어야 함
    assert r.status_code in (404, 422)


def test_delete_dataset(client, admin_token, dataset_dir):
    _seed(client, admin_token, "trainset-2026-04-26.jsonl")
    assert (dataset_dir / "trainset-2026-04-26.jsonl").exists()

    r = client.delete(
        "/v1/dataset/trainset-2026-04-26.jsonl",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200
    assert r.json()["deleted"] == "trainset-2026-04-26.jsonl"
    assert not (dataset_dir / "trainset-2026-04-26.jsonl").exists()


def test_delete_dataset_404(client, admin_token, dataset_dir):
    r = client.delete(
        "/v1/dataset/trainset-2026-04-26.jsonl",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 404


# -------------------------------------------------------------------------
# Phase P — 도메인 suffix (-domestic / -overseas) 지원 검증
# -------------------------------------------------------------------------

@pytest.mark.parametrize(
    "filename,expected_domain",
    [
        ("trainset-2026-05-01-domestic.jsonl", "domestic"),
        ("trainset-2026-05-01-overseas.jsonl", "overseas"),
        ("trainset-2026-05-01.jsonl",          None),       # 하위 호환: suffix 없음
    ],
)
def test_upload_with_domain_suffix(client, admin_token, dataset_dir, filename, expected_domain):
    """도메인 suffix 부착·미부착 파일 모두 업로드 200 + domain 메타 반환."""
    content = b'{"instruction":"test","input":"","output":"{}"}\n'
    r = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (filename, io.BytesIO(content), "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["filename"] == filename
    assert body["domain"] == expected_domain


@pytest.mark.parametrize(
    "bad_filename",
    [
        "trainset-2026-05-01-crypto.jsonl",     # 허용되지 않은 도메인
        "trainset-2026-05-01-DOMESTIC.jsonl",   # 대문자 (정규식 lowercase only)
        "trainset-2026-05-01-domestic-v2.jsonl",
    ],
)
def test_upload_bad_domain_suffix(client, admin_token, dataset_dir, bad_filename):
    """잘못된 도메인 suffix → 422."""
    content = b'{"instruction":"test","input":"","output":"{}"}\n'
    r = client.post(
        "/v1/dataset/upload",
        headers={"X-Admin-Token": admin_token},
        files={"file": (bad_filename, io.BytesIO(content), "application/octet-stream")},
    )
    assert r.status_code == 422, r.text


def test_list_datasets_includes_domain(client, admin_token, dataset_dir):
    """목록 조회 응답에 domain 필드 포함."""
    _seed(client, admin_token, "trainset-2026-05-01-domestic.jsonl")
    _seed(client, admin_token, "trainset-2026-05-01-overseas.jsonl")
    _seed(client, admin_token, "trainset-2026-05-01.jsonl")

    r = client.get("/v1/dataset", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 200
    by_name = {f["filename"]: f for f in r.json()["files"]}
    assert by_name["trainset-2026-05-01-domestic.jsonl"]["domain"] == "domestic"
    assert by_name["trainset-2026-05-01-overseas.jsonl"]["domain"] == "overseas"
    assert by_name["trainset-2026-05-01.jsonl"]["domain"] is None


def test_get_dataset_includes_domain(client, admin_token, dataset_dir):
    """단일 파일 메타 응답에 domain 포함."""
    _seed(client, admin_token, "trainset-2026-05-01-domestic.jsonl")
    r = client.get(
        "/v1/dataset/trainset-2026-05-01-domestic.jsonl",
        headers={"X-Admin-Token": admin_token},
    )
    assert r.status_code == 200
    assert r.json()["domain"] == "domestic"


def test_dataset_routes_require_admin(client, issued_key, dataset_dir):
    """list / get / delete 모두 X-API-Key 로는 접근 불가 (admin only)."""
    headers = {"X-API-Key": issued_key["key"]}

    r1 = client.get("/v1/dataset", headers=headers)
    assert r1.status_code == 403

    r2 = client.get("/v1/dataset/trainset-2026-04-26.jsonl", headers=headers)
    assert r2.status_code == 403

    r3 = client.delete("/v1/dataset/trainset-2026-04-26.jsonl", headers=headers)
    assert r3.status_code == 403
