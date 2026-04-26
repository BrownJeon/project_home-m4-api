"""기동 sanity 테스트. Redis/Ollama/Qdrant 의 일부가 없어도 root + /health는 응답해야 함."""


def test_root(client):
    r = client.get("/")
    assert r.status_code == 200
    body = r.json()
    assert body["service"] == "home-m4-api"
    assert "qdrant_url" in body


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_health_deep_includes_qdrant(client, respx_mock_ollama):
    """/health/deep 은 ollama/redis/qdrant 3종 모두 검사하고 boolean 반환."""
    r = client.get("/health/deep")
    assert r.status_code == 200
    body = r.json()
    assert set(body.keys()) == {"ollama", "redis", "qdrant"}
    # fakeredis + qdrant in-memory + ollama mock 환경 → 모두 true
    assert body["redis"] is True
    assert body["ollama"] is True
    assert body["qdrant"] is True
