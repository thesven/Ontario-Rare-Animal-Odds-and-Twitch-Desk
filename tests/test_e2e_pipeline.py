"""End-to-end Free-Tier budget & contract tests from ingestion through /api/board."""

import json
import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path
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

        async def text(self) -> str:
            return self.body

    class _StubWorkerEntrypoint:
        env: Any

    async def _stub_fetch(*args: Any, **kwargs: Any) -> _StubResponse:
        raise RuntimeError("Unexpected unpatched workers.fetch call")

    _stub_workers.Response = _StubResponse  # type: ignore[attr-defined]
    _stub_workers.WorkerEntrypoint = _StubWorkerEntrypoint  # type: ignore[attr-defined]
    _stub_workers.fetch = _stub_fetch  # type: ignore[attr-defined]
    sys.modules["workers"] = _stub_workers

from entry import Default
from twitch_desk.config import (
    BOARD_SCHEMA_VERSION,
    BOARD_SNAPSHOT_KV_KEY,
    ONTARIO_REGIONS,
    SHAREABLE_BOARD_KV_KEY,
)
from twitch_desk.pipeline import run_ingestion_pipeline

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


class _BudgetD1:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        for mig in sorted(MIGRATIONS_DIR.glob("*.sql")):
            self.conn.executescript(mig.read_text(encoding="utf-8"))
        self.read_round_trips = 0
        self.batch_round_trips = 0

    def prepare(self, query: str) -> Any:
        conn = self.conn
        if query.lstrip().upper().startswith("SELECT"):
            self.read_round_trips += 1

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
        self.batch_round_trips += 1
        with self.conn:
            for stmt in statements:
                stmt.exec_with()
        return []

    @property
    def total_round_trips(self) -> int:
        return self.read_round_trips + self.batch_round_trips


class _BudgetKV:
    def __init__(self) -> None:
        self.puts: list[str] = []
        self.gets: list[str] = []
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        self.gets.append(key)
        return self.store.get(key)

    async def put(self, key: str, value: str) -> None:
        self.puts.append(key)
        self.store[key] = value


def _build_25_ontario_records() -> list[dict[str, Any]]:
    county_pairs = [
        ("CA-ON-TO", "Toronto", 43.62, -79.34),
        ("CA-ON-NI", "Niagara", 43.15, -79.24),
        ("CA-ON-ES", "Essex", 41.95, -82.52),
        ("CA-ON-BC", "Bruce", 45.19, -81.58),
        ("CA-ON-NP", "Nipissing", 45.59, -78.37),
        ("CA-ON-LA", "Lennox and Addington", 44.15, -76.66),
        ("CA-ON-OT", "Ottawa", 45.37, -75.89),
        ("CA-ON-CO", "Cochrane", 51.27, -80.64),
        ("CA-ON-TB", "Thunder Bay", 48.35, -89.22),
    ]
    records: list[dict[str, Any]] = []
    for i in range(25):
        code, name, lat, lng = county_pairs[i % len(county_pairs)]
        records.append(
            {
                "speciesCode": f"sp{i:02d}",
                "comName": f"Ontario Rare Bird {i}",
                "sciName": f"Avis rara {i}",
                "locId": f"L{1000 + i}",
                "locName": f"Ontario Hotspot {i}",
                "obsDt": f"2026-12-03 {8 + (i % 6):02d}:15",
                "howMany": 1,
                "lat": lat + (i * 0.01),
                "lng": lng + (i * 0.01),
                "obsValid": True,
                "obsReviewed": i % 2 == 0,
                "locationPrivate": i == 24,
                "subId": f"S3000{i}",
                "subnational2Code": code,
                "subnational2Name": name,
                "userDisplayName": f"Observer {i}",
            }
        )
    return records


async def test_25_alert_e2e_enforces_cloudflare_free_tier_budgets() -> None:
    raw_records = _build_25_ontario_records()
    db = _BudgetD1()
    kv = _BudgetKV()

    ebird_calls = 0
    inat_calls = 0
    meteo_calls = 0
    openai_calls = 0

    async def mock_fetch_json(url: str, headers: dict[str, str]) -> Any:
        nonlocal ebird_calls, inat_calls, meteo_calls
        if "api.ebird.org" in url:
            ebird_calls += 1
            return raw_records
        if "api.inaturalist.org" in url:
            inat_calls += 1
            if "iconic_taxa=Amphibia" in url:
                return {
                    "results": [
                        {
                            "id": 9001,
                            "quality_grade": "research",
                            "captive": False,
                            "mappable": True,
                            "obscured": True,
                            "taxon_geoprivacy": "obscured",
                            "time_observed_at": "2026-12-03T13:00:00-05:00",
                            "geojson": {"type": "Point", "coordinates": [-78.37, 45.58]},
                            "uri": "https://www.inaturalist.org/observations/9001",
                            "user": {"login": "herper1"},
                            "photos": [
                                {
                                    "url": "https://inaturalist-open-data.s3.amazonaws.com/photos/9001/square.jpg",
                                    "attribution": "(c) herper1, CC BY",
                                    "hidden": False,
                                }
                            ],
                            "taxon": {
                                "id": 26790,
                                "name": "Ambystoma jeffersonianum",
                                "preferred_common_name": "Jefferson Salamander",
                                "iconic_taxon_name": "Amphibia",
                                "rank_level": 10,
                                "threatened": True,
                            },
                        }
                    ]
                }
            return {"results": []}
        if "api.open-meteo.com" in url:
            meteo_calls += 1
            lat_count = len(url.split("latitude=")[1].split("&")[0].split(","))
            return [
                {
                    "current": {
                        "temperature_2m": -2.0,
                        "precipitation": 0.0,
                        "wind_speed_10m": 15.0,
                        "wind_direction_10m": 300.0,
                        "wind_gusts_10m": 25.0,
                        "weather_code": 1,
                    }
                }
                for _ in range(lat_count)
            ]
        raise AssertionError(f"Unexpected GET URL: {url}")

    async def mock_post_json(
        url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        nonlocal openai_calls
        openai_calls += 1
        return {
            "output_text": json.dumps(
                {
                    "headline": "E2E analyst briefing.",
                    "odds_rationale": "Verified checklist presence.",
                    "weather_and_habitat_notes": "NW wind 15 km/h.",
                    "field_considerations": "Respect Ontario birding ethics.",
                }
            )
        }

    run1 = await run_ingestion_pipeline(
        ebird_api_key="ebird-key",
        openai_api_key="openai-key",
        db=db,
        board_kv=kv,
        fetch_json=mock_fetch_json,
        post_json=mock_post_json,
        now_utc=datetime(2026, 12, 3, 14, 30, tzinfo=UTC),
    )

    assert ebird_calls == 1
    assert inat_calls == 5
    assert meteo_calls == 1
    assert openai_calls == 5
    assert ebird_calls + inat_calls + meteo_calls + openai_calls <= 12
    assert db.total_round_trips == 3
    assert db.total_round_trips <= 4
    assert kv.puts == [BOARD_SNAPSHOT_KV_KEY, SHAREABLE_BOARD_KV_KEY]
    assert run1.active_alerts == 26

    # Serve via WorkerEntrypoint.fetch() and verify 0 D1 reads and 304 ETag caching
    d1_reads_before_fetch = db.read_round_trips
    worker = Default.__new__(Default)
    worker.env = SimpleNamespace(DB=db, BOARD_KV=kv)

    board_resp = await worker.fetch(SimpleNamespace(url="https://example.test/api/board"))
    assert board_resp.status == 200
    assert db.read_round_trips == d1_reads_before_fetch
    payload = json.loads(board_resp.body)
    assert payload["schema_version"] == BOARD_SCHEMA_VERSION
    assert payload["regions"] == list(ONTARIO_REGIONS)
    assert len(payload["alerts"]) == 26

    etag_resp = await worker.fetch(
        SimpleNamespace(
            url="https://example.test/api/board",
            headers={"If-None-Match": board_resp.headers["etag"]},
        )
    )
    assert etag_resp.status == 304
