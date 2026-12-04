"""Unit tests for the end-to-end scheduled ingestion pipeline."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from twitch_desk.config import BOARD_SNAPSHOT_KV_KEY, ONTARIO_REGIONS
from twitch_desk.pipeline import build_seed_board_snapshot, run_ingestion_pipeline

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "ebird_ca_on_sample.json"
MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


class _LocalSqliteD1:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        for mig in sorted(MIGRATIONS_DIR.glob("*.sql")):
            self.conn.executescript(mig.read_text(encoding="utf-8"))

    def prepare(self, query: str) -> Any:
        conn = self.conn

        class _Stmt:
            def __init__(self) -> None:
                self._params: tuple[Any, ...] = ()

            def bind(self, *values: Any) -> _Stmt:
                self._params = values
                return self

            async def all(self) -> SimpleNamespace:
                cur = conn.execute(query, self._params)
                cols = [d[0] for d in (cur.description or [])]
                return SimpleNamespace(
                    results=[dict(zip(cols, row, strict=True)) for row in cur.fetchall()]
                )

            def exec_with(self) -> None:
                conn.execute(query, self._params)

        return _Stmt()

    async def batch(self, statements: list[Any]) -> list[SimpleNamespace]:
        with self.conn:
            for stmt in statements:
                stmt.exec_with()
        return []


class StubKV:
    def __init__(self) -> None:
        self.puts: list[tuple[str, str]] = []
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def put(self, key: str, value: str) -> None:
        self.puts.append((key, value))
        self.store[key] = value


async def test_run_ingestion_pipeline_gates_openai_on_repeat_run() -> None:
    sample_records = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    db = _LocalSqliteD1()
    kv = StubKV()
    fetch_urls: list[str] = []
    openai_calls: list[str] = []

    async def mock_fetch_json(url: str, headers: dict[str, str]) -> Any:
        fetch_urls.append(url)
        if "api.ebird.org" in url:
            return sample_records
        if "api.inaturalist.org" in url:
            return {"results": []}
        if "api.open-meteo.com" in url:
            lat_count = len(url.split("latitude=")[1].split("&")[0].split(","))
            return [
                {
                    "current": {
                        "temperature_2m": -1.0,
                        "precipitation": 0.0,
                        "wind_speed_10m": 14.0,
                        "wind_direction_10m": 315.0,
                        "wind_gusts_10m": 22.0,
                        "weather_code": 2,
                    }
                }
                for _ in range(lat_count)
            ]
        raise AssertionError(f"Unexpected GET URL: {url}")

    async def mock_post_json(
        url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        alert_id = json.loads(body["input"])["alert_id"]
        openai_calls.append(alert_id)
        return {
            "output_text": json.dumps(
                {
                    "headline": f"Live analyst briefing for {alert_id}",
                    "odds_rationale": "Recent Ontario confirmation.",
                    "weather_and_habitat_notes": "NW wind 14 km/h.",
                    "field_considerations": "Follow Ontario birding ethics.",
                }
            )
        }

    run1 = await run_ingestion_pipeline(
        ebird_api_key="ebird-test-key",
        openai_api_key="openai-test-key",
        db=db,
        board_kv=kv,
        fetch_json=mock_fetch_json,
        post_json=mock_post_json,
        now_utc=datetime(2026, 12, 3, 14, 30, tzinfo=UTC),
    )

    assert run1.fetched_raw == len(sample_records)
    assert run1.active_alerts == 9
    assert run1.openai_calls == 5
    assert run1.fallback_briefings == 4
    assert len(fetch_urls) == 6
    assert len(kv.puts) == 1
    assert kv.puts[0][0] == BOARD_SNAPSHOT_KV_KEY

    published = json.loads(kv.store[BOARD_SNAPSHOT_KV_KEY])
    assert published["status"] == "live"
    assert published["regions"] == list(ONTARIO_REGIONS)
    assert len(published["alerts"]) == 9

    # Second run 30m later: fallback alerts haven't hit 6h retry, and no prob shifted >= 0.15
    run2 = await run_ingestion_pipeline(
        ebird_api_key="ebird-test-key",
        openai_api_key="openai-test-key",
        db=db,
        board_kv=kv,
        fetch_json=mock_fetch_json,
        post_json=mock_post_json,
        now_utc=datetime(2026, 12, 3, 15, 0, tzinfo=UTC),
    )
    assert run2.openai_calls == 0
    assert run2.cached_briefings == 9
    assert len(openai_calls) == 5


def test_build_seed_board_snapshot_from_fixture() -> None:
    sample_records = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    snapshot = build_seed_board_snapshot(
        sample_records,
        now_utc=datetime(2026, 12, 3, 14, 30, tzinfo=UTC),
    )
    assert snapshot.status == "live"
    assert len(snapshot.alerts) == 9
    assert all(
        alert.briefing is not None and alert.briefing.is_fallback for alert in snapshot.alerts
    )
