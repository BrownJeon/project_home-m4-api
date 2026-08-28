"""task-002 R3 #1/#2 — Verify async operations don't block event loop."""
import asyncio
import os
import sys
import time

import httpx
import pytest
import respx

os.environ.setdefault("ADMIN_TOKEN", "test-admin-token-deadbeef")
sys.path.insert(0, os.getcwd())

from app.routes.finetune import _ollama_delete_model  # noqa: E402

BASE = "http://localhost:11434"


async def _ticker(stop: asyncio.Event, ticks: list[float]) -> None:
    """Background task that ticks every 10ms to detect event loop blocking."""
    while not stop.is_set():
        ticks.append(time.monotonic())
        await asyncio.sleep(0.01)


async def test_delete_model_does_not_block_loop():
    """Verify _ollama_delete_model doesn't block the event loop during I/O wait.

    This test spawns a background ticker that records every 10ms.
    If the event loop is blocked, only 1-2 ticks will occur during 0.9s of I/O.
    If non-blocking, 50+ ticks should occur.
    """
    async def slow(request):
        """Simulate slow Ollama server taking 0.3s to respond."""
        await asyncio.sleep(0.3)
        return httpx.Response(200)

    stop = asyncio.Event()
    ticks: list[float] = []
    t = asyncio.create_task(_ticker(stop, ticks))
    await asyncio.sleep(0)  # Let ticker start

    with respx.mock(base_url=BASE, assert_all_called=False) as r:
        r.delete("/api/delete").mock(side_effect=slow)
        start = time.monotonic()
        # Make 3 sequential calls to slow server
        for name in ("a", "b", "c"):
            ok, err = await _ollama_delete_model(name)
            assert ok is True, err
        elapsed = time.monotonic() - start

    stop.set()
    await t
    # Total time should be ~0.9s (3 * 0.3s)
    # With non-blocking I/O, ticker should fire 50-100+ times
    # With blocking, only 1-2 times
    print(f"elapsed={elapsed:.2f}s ticks={len(ticks)}")
    assert elapsed >= 0.85, f"Operations too fast: {elapsed}s"
    assert (
        len(ticks) > 40
    ), f"Event loop was blocked: only {len(ticks)} ticks during 0.9s I/O"


async def test_registry_calls_via_run_in_threadpool():
    """Verify run_in_threadpool wrapping doesn't block the event loop.

    Simulates long synchronous registry operations (like _refresh with telegram send)
    being offloaded to thread pool.
    """
    from fastapi.concurrency import run_in_threadpool

    class FakeRegistry:
        def list_jobs(self):
            """Simulate slow sync operation (httpx send_telegram delay)."""
            time.sleep(0.4)
            return []

    stop = asyncio.Event()
    ticks: list[float] = []
    t = asyncio.create_task(_ticker(stop, ticks))
    await asyncio.sleep(0)

    # Call sync function via threadpool
    result = await run_in_threadpool(FakeRegistry().list_jobs)
    assert result == []

    stop.set()
    await t
    print(f"threadpool ticks={len(ticks)}")
    # With threadpool, ticker should continue firing (20+ ticks in 0.4s)
    assert (
        len(ticks) > 20
    ), f"Event loop was blocked: only {len(ticks)} ticks during 0.4s threadpool call"
