"""Tests for the Cloudflare Worker entrypoint."""

import json
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

if "workers" not in sys.modules:
    _stub_workers = ModuleType("workers")

    class _StubResponse:
        def __init__(
            self,
            body: str = "",
            *,
            status: int = 200,
            headers: dict[str, str] | None = None,
        ) -> None:
            self.body = body
            self.status = status
            self.headers = headers or {}

    class _StubWorkerEntrypoint:
        env: Any

    _stub_workers.Response = _StubResponse  # type: ignore[attr-defined]
    _stub_workers.WorkerEntrypoint = _StubWorkerEntrypoint  # type: ignore[attr-defined]
    sys.modules["workers"] = _stub_workers

from entry import Default
from twitch_desk.config import BOARD_SNAPSHOT_KV_KEY, REGION_CODE


class _StubKV:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values = values or {}

    async def get(self, key: str) -> str | None:
        return self._values.get(key)


def _make_worker(env: object) -> Default:
    worker = Default.__new__(Default)
    worker.env = env
    return worker


async def test_health_endpoint() -> None:
    worker = _make_worker(SimpleNamespace())
    response = await worker.fetch(SimpleNamespace(url="https://example.test/api/health"))
    assert response.status == 200
    assert json.loads(response.body) == {"status": "ok", "region": REGION_CODE}


async def test_board_endpoint_empty_fallback() -> None:
    worker = _make_worker(SimpleNamespace(BOARD_KV=_StubKV()))
    response = await worker.fetch(SimpleNamespace(url="https://example.test/api/board"))
    assert response.status == 200
    payload = json.loads(response.body)
    assert payload["schema_version"] == 1
    assert payload["region"] == REGION_CODE
    assert payload["status"] == "quiet"
    assert payload["alerts"] == []


async def test_board_endpoint_returns_cached_kv_snapshot() -> None:
    cached = json.dumps({"region": REGION_CODE, "status": "live", "alerts": [{"id": "a1"}]})
    worker = _make_worker(SimpleNamespace(BOARD_KV=_StubKV({BOARD_SNAPSHOT_KV_KEY: cached})))
    response = await worker.fetch(SimpleNamespace(url="https://example.test/api/board"))
    assert response.status == 200
    assert json.loads(response.body)["status"] == "live"
    assert response.headers["cache-control"] == "public, max-age=60"


async def test_scheduled_handler_runs() -> None:
    worker = _make_worker(SimpleNamespace())
    await worker.scheduled(
        SimpleNamespace(cron="*/30 * * * *"),
        SimpleNamespace(),
        SimpleNamespace(),
    )
