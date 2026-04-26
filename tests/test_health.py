"""기동 sanity 테스트. Redis/Ollama 없이도 root + /health는 응답해야 함."""
from fastapi.testclient import TestClient

from app.main import app


def test_root():
    with TestClient(app) as c:
        r = c.get("/")
        assert r.status_code == 200
        assert r.json()["service"] == "home-m4-api"


def test_health():
    with TestClient(app) as c:
        r = c.get("/health")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}
