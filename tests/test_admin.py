"""Admin 라우트 — X-Admin-Token 보호 + 키 발급/리스트/비활성화/usage 사이클."""
from datetime import datetime, timezone


def test_admin_requires_token(client):
    r = client.post("/admin/keys", json={"project": "x"})
    assert r.status_code == 403
    assert "invalid admin token" in r.json()["detail"]


def test_admin_wrong_token_403(client):
    r = client.post(
        "/admin/keys",
        headers={"X-Admin-Token": "wrong"},
        json={"project": "x"},
    )
    assert r.status_code == 403


def test_admin_token_unconfigured_503(client, monkeypatch):
    """ADMIN_TOKEN env 비어있으면 503."""
    from app.config import get_settings

    monkeypatch.setenv("ADMIN_TOKEN", "")
    get_settings.cache_clear()

    r = client.post(
        "/admin/keys",
        headers={"X-Admin-Token": "anything"},
        json={"project": "x"},
    )
    assert r.status_code == 503
    assert "ADMIN_TOKEN" in r.json()["detail"]


def test_create_list_disable_usage_cycle(client, admin_token):
    headers = {"X-Admin-Token": admin_token}

    # 1) 발급
    r = client.post("/admin/keys", headers=headers, json={"project": "alpha", "rpm": 30, "rpd": 500})
    assert r.status_code == 200
    body = r.json()
    assert body["project"] == "alpha"
    assert body["rpm"] == 30
    assert body["rpd"] == 500
    assert body["key"].startswith("mk_")
    key = body["key"]

    # 2) 리스트 — preview만 노출, 평문 key는 없어야 함
    r = client.get("/admin/keys", headers=headers)
    assert r.status_code == 200
    keys = r.json()["keys"]
    assert len(keys) == 1
    assert keys[0]["project"] == "alpha"
    assert "key_preview" in keys[0]
    assert "..." in keys[0]["key_preview"]
    assert "key" not in keys[0]  # 전체 key 노출 금지

    # 3) usage — 호출 전이라 0
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    r = client.get(f"/admin/usage/{key}", headers=headers)
    assert r.status_code == 200
    assert r.json() == {
        "key_preview": key[:8] + "..." + key[-4:],
        "today": today,
        "calls": 0,
    }

    # 4) 비활성화
    r = client.delete(f"/admin/keys/{key}", headers=headers)
    assert r.status_code == 200
    assert r.json()["ok"] is True

    # 5) 존재하지 않는 키 비활성화 → 404
    r = client.delete("/admin/keys/mk_nonexistent", headers=headers)
    assert r.status_code == 404


def test_create_key_validates_project_length(client, admin_token):
    """project 길이 < 2 → Pydantic 422."""
    r = client.post(
        "/admin/keys",
        headers={"X-Admin-Token": admin_token},
        json={"project": "x"},
    )
    assert r.status_code == 422


# ---- task-006: compare_digest 전환 후에도 응답 규칙 그대로 ----

def test_admin_non_ascii_token_403_not_500(client):
    """compare_digest 는 비ASCII str 에 TypeError — bytes 비교로 403 을 유지해야 한다."""
    r = client.get("/admin/keys", headers={"X-Admin-Token": "t\xe9st".encode("latin-1")})
    assert r.status_code == 403


def test_admin_token_prefix_rejected(client, admin_token):
    r = client.get("/admin/keys", headers={"X-Admin-Token": admin_token[:-1]})
    assert r.status_code == 403
    r = client.get("/admin/keys", headers={"X-Admin-Token": admin_token + "x"})
    assert r.status_code == 403


def test_admin_outputs_unchanged_by_key_id(client, admin_token):
    """key_id 는 Redis 해시에만 추가 — 관리자 응답 형태는 그대로."""
    headers = {"X-Admin-Token": admin_token}
    created = client.post("/admin/keys", headers=headers, json={"project": "shape"}).json()
    assert set(created) == {"key", "project", "created_at", "rpm", "rpd", "disabled", "allowed_collections"}
    listed = client.get("/admin/keys", headers=headers).json()["keys"][0]
    assert set(listed) == {"key_preview", "project", "created_at", "rpm", "rpd", "disabled", "allowed_collections"}


def test_observer_token_rejected_on_admin_routes(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("OBSERVER_TOKEN", "observer-only-token-0123456789abcdef")
    get_settings.cache_clear()
    for headers in ({"X-Admin-Token": "observer-only-token-0123456789abcdef"}, {"X-Observer-Token": "observer-only-token-0123456789abcdef"}):
        assert client.get("/admin/keys", headers=headers).status_code == 403
        assert client.post("/admin/keys", headers=headers, json={"project": "evil"}).status_code == 403
