"""Rate limit 검증 — fakeredis 카운터를 사전에 채워서 임계 초과 상황 재현.

키는 admin 라우트로 발급하지만, rpm/rpd 한도는 store에 직접 hset으로 낮춰서 테스트
시간 단축 (60회 호출하지 않아도 됨).
"""
import pytest

from app import store


async def _set_limits(key: str, rpm: int, rpd: int) -> None:
    r = store.get_redis()
    await r.hset(f"apikey:{key}", mapping={"rpm": str(rpm), "rpd": str(rpd)})


@pytest.mark.asyncio
async def test_rpm_exceeded_returns_429(client, issued_key, respx_mock_ollama):
    key = issued_key["key"]
    await _set_limits(key, rpm=2, rpd=100)

    # 2회는 통과
    for _ in range(2):
        r = client.post("/v1/embed", headers={"X-API-Key": key}, json={"text": "x"})
        assert r.status_code == 200, r.text

    # 3회차는 429 + Retry-After
    r = client.post("/v1/embed", headers={"X-API-Key": key}, json={"text": "x"})
    assert r.status_code == 429
    assert "rate limit" in r.json()["detail"]
    assert "retry-after" in {h.lower() for h in r.headers.keys()}
    retry = int(r.headers["retry-after"])
    assert 0 <= retry <= 60


@pytest.mark.asyncio
async def test_rpd_exceeded_returns_429(client, issued_key, respx_mock_ollama):
    """일별 한도 초과 — fakeredis 카운터를 한도-1까지 미리 올려놓고 1회 호출."""
    from datetime import datetime, timezone

    key = issued_key["key"]
    await _set_limits(key, rpm=1000, rpd=3)

    # 일별 카운터 사전 주입 (3회 이미 호출한 상태)
    day = datetime.now(timezone.utc).strftime("%Y%m%d")
    r_redis = store.get_redis()
    await r_redis.set(f"rl:day:{key}:{day}", 3, ex=60 * 60 * 25)

    # 4회차 시도 → 429
    r = client.post("/v1/embed", headers={"X-API-Key": key}, json={"text": "x"})
    assert r.status_code == 429
    assert "rate limit" in r.json()["detail"]
    retry = int(r.headers["retry-after"])
    assert retry > 0
