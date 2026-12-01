"""Regression coverage for concurrent profile requests sharing a small pool."""

import asyncio
from unittest.mock import MagicMock

import httpx2
from fastapi import FastAPI, status

from src.api.deps import CursorDep

REQUEST_COUNT = 8


def test_requests_wait_for_cursor() -> None:
    """Serve a burst of requests without exceeding the pool's capacity."""
    asyncio.run(_exercise_pool())


async def _exercise_pool() -> None:
    app = FastAPI()
    pool = MagicMock()
    app.state.db_pool = pool
    app.state.connection_slots = asyncio.Semaphore(1)

    @app.get("/")
    async def hold_cursor(_cursor: CursorDep) -> bool:
        """Allow another request to arrive while the cursor is checked out."""
        await asyncio.sleep(0)
        return pool.getconn.call_count == pool.putconn.call_count + 1

    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport,
        base_url="http://test",
    ) as client:
        responses = await asyncio.gather(
            *(client.get("/") for _ in range(REQUEST_COUNT)),
        )
    for response in responses:
        assert response.status_code == status.HTTP_200_OK
        assert response.json() is True
    assert pool.putconn.call_count == REQUEST_COUNT
