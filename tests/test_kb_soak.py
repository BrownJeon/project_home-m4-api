"""task-002 MEDIUM-1 — Qdrant connection pool resilience (requires remote mode)."""
import pytest

# MEDIUM-1 requires verifying HTTP connection pool behavior under repeated asyncio.wait_for
# cancellations. This can only be tested with a *remote* AsyncQdrantClient (url="...") that
# uses actual HTTP transport. The local :memory: mode is an in-process QdrantLocal instance
# with no REST connection pool, so timeout cancellations don't exercise pool behavior at all.
#
# Attempting to verify pool resilience with :memory: mode produces false green: the test
# passes (no exception) but proves nothing about the real HTTP pool in production.
#
# Status: Skip until remote Qdrant + mocked HTTP transport is available for testing.


@pytest.mark.skip(
    reason="MEDIUM-1 pool resilience requires remote AsyncQdrantClient(url='...'): "
    "The :memory: mode has no REST HTTP pool, so asyncio.wait_for cancellations "
    "cannot reproduce connection pool exhaustion. Unverifiable locally. "
    "Requires production validation or remote client mock with HTTP transport."
)
async def test_qdrant_connection_resilience_under_repeated_timeouts():
    """MEDIUM-1: Qdrant pool resilience — unverifiable with :memory: client.

    This scenario requires testing the actual REST HTTP connection pool behavior
    when asyncio.wait_for(5s) is called repeatedly on a remote Qdrant client.
    The :memory: mode bypasses HTTP entirely, so the test cannot detect pool issues.
    """
    pass
