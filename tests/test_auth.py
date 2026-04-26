"""X-API-Key 인증 의존성 검증.

엔드포인트 예시로 /v1/models (인증 X) vs /v1/embed (인증 O) 사용 — chat/embed 라우트는
ollama 호출이 들어가므로 키 검증 단계에서 401이 떨어지는지만 본다 (Ollama 호출 도달 전).
"""
import pytest


def test_missing_api_key_returns_401(client):
    r = client.post("/v1/embed", json={"text": "hi"})
    assert r.status_code == 401
    assert "X-API-Key" in r.json()["detail"]


def test_invalid_api_key_returns_401(client):
    r = client.post(
        "/v1/embed",
        headers={"X-API-Key": "mk_does_not_exist"},
        json={"text": "hi"},
    )
    assert r.status_code == 401
    assert "invalid or disabled" in r.json()["detail"]


@pytest.mark.asyncio
async def test_disabled_key_returns_401(client, issued_key, admin_token):
    """발급 후 즉시 비활성화하면 다음 호출은 401."""
    key = issued_key["key"]
    # 비활성화
    r = client.delete(f"/admin/keys/{key}", headers={"X-Admin-Token": admin_token})
    assert r.status_code == 200
    # 사용 시도
    r = client.post("/v1/embed", headers={"X-API-Key": key}, json={"text": "hi"})
    assert r.status_code == 401
    assert "invalid or disabled" in r.json()["detail"]


def test_valid_key_passes_auth_layer(client, issued_key, respx_mock_ollama):
    """키 유효하면 인증층은 통과 → ollama 응답이 정상 반환되는지 확인."""
    r = client.post(
        "/v1/embed",
        headers={"X-API-Key": issued_key["key"]},
        json={"text": "hi"},
    )
    assert r.status_code == 200
    assert r.json()["dim"] == 3
