"""Unit tests for the end-to-end scheduled ingestion pipeline."""

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from twitch_desk.config import BOARD_SNAPSHOT_KV_KEY, ONTARIO_REGIONS, SHAREABLE_BOARD_KV_KEY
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
    assert len(fetch_urls) == 7
    assert [key for key, _ in kv.puts] == [BOARD_SNAPSHOT_KV_KEY, SHAREABLE_BOARD_KV_KEY]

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


async def test_hard_to_find_animals_get_the_weather_check_first() -> None:
    duck = next(
        record
        for record in json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        if record["speciesCode"] == "harduc"
    )
    owl = {
        **duck,
        "speciesCode": "nswowl",
        "comName": "Northern Saw-whet Owl",
        "sciName": "Aegolius acadicus",
        "locId": "L42",
        "lat": 42.3,
        "lng": -82.6,
        "subId": "S42",
    }
    weather_urls: list[str] = []

    async def mock_fetch_json(url: str, headers: dict[str, str]) -> Any:
        if "api.ebird.org" in url:
            return [*({**duck, "subId": f"S{n}"} for n in range(6)), owl]
        weather_urls.append(url)
        return []

    async def mock_post_json(url: str, headers: dict[str, str], body: Any, timeout_s: float) -> Any:
        raise AssertionError("no AI call without a key")

    await run_ingestion_pipeline(
        ebird_api_key="ebird-test-key",
        openai_api_key=None,
        db=_LocalSqliteD1(),
        board_kv=StubKV(),
        fetch_json=mock_fetch_json,
        post_json=mock_post_json,
        now_utc=datetime(2026, 12, 3, 14, 30, tzinfo=UTC),
        include_inaturalist=False,
        weather_max_cells=1,
    )

    assert len(weather_urls) == 1
    assert "latitude=42.3&" in weather_urls[0]


def _inat_row(obs_id: int, *, iconic: str, lat: float, lng: float, observed: str) -> dict[str, Any]:
    return {
        "id": obs_id,
        "quality_grade": "research",
        "captive": False,
        "mappable": True,
        "obscured": False,
        "geoprivacy": "open",
        "taxon_geoprivacy": "open",
        "time_observed_at": observed,
        "observed_on": observed[:10],
        "place_guess": "Ontario, Canada",
        "geojson": {"type": "Point", "coordinates": [lng, lat]},
        "uri": f"https://www.inaturalist.org/observations/{obs_id}",
        "user": {"login": f"observer{obs_id}"},
        "photos": [
            {
                "url": f"https://inaturalist-open-data.s3.amazonaws.com/photos/{obs_id}/square.jpg",
                "attribution": "(c) Observer",
            }
        ],
        "taxon": {
            "id": 100_000 + obs_id,
            "name": f"Genus{obs_id} species",
            "preferred_common_name": f"Species {obs_id}",
            "iconic_taxon_name": iconic,
            "rank_level": 10,
            "threatened": False,
            "observations_count": 50_000 + obs_id,
        },
    }


def _make_inat_fetch(rows_by_iconic: dict[str, list[dict[str, Any]]]) -> Any:
    async def mock_fetch_json(url: str, headers: dict[str, str]) -> Any:
        if "api.ebird.org" in url:
            return []
        if "api.inaturalist.org" in url:
            if "threatened=true" in url:
                return {"results": []}
            iconic = url.split("iconic_taxa=")[1].split("&")[0]
            return {"results": rows_by_iconic.get(iconic, [])}
        if "api.open-meteo.com" in url:
            lat_count = len(url.split("latitude=")[1].split("&")[0].split(","))
            return [
                {
                    "current": {
                        "temperature_2m": 8.0,
                        "precipitation": 0.0,
                        "wind_speed_10m": 10.0,
                        "wind_direction_10m": 270.0,
                        "wind_gusts_10m": 15.0,
                        "weather_code": 1,
                    }
                }
                for _ in range(lat_count)
            ]
        raise AssertionError(f"Unexpected GET URL: {url}")

    return mock_fetch_json


async def _unused_post_json(
    url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
) -> dict[str, Any]:
    raise AssertionError("OpenAI must not be called without an API key")


async def test_inat_alerts_missing_from_next_feed_are_carried_forward_until_stale() -> None:
    db = _LocalSqliteD1()
    kv = StubKV()
    salamander = _inat_row(
        1, iconic="Amphibia", lat=45.58, lng=-78.37, observed="2026-12-03T12:00:00Z"
    )
    lynx = _inat_row(2, iconic="Mammalia", lat=46.30, lng=-79.45, observed="2026-12-03T11:00:00Z")
    monarch = _inat_row(3, iconic="Insecta", lat=42.05, lng=-82.50, observed="2026-12-03T10:00:00Z")

    async def run(rows: dict[str, list[dict[str, Any]]], now: datetime) -> Any:
        return await run_ingestion_pipeline(
            ebird_api_key="ebird-test-key",
            openai_api_key=None,
            db=db,
            board_kv=kv,
            fetch_json=_make_inat_fetch(rows),
            post_json=_unused_post_json,
            now_utc=now,
        )

    def published_ids() -> set[str]:
        return {a["alert_id"] for a in json.loads(kv.store[BOARD_SNAPSHOT_KV_KEY])["alerts"]}

    run1 = await run(
        {"Amphibia": [salamander], "Mammalia": [lynx], "Insecta": [monarch]},
        datetime(2026, 12, 3, 14, 30, tzinfo=UTC),
    )
    assert run1.active_alerts == 3
    first_ids = published_ids()

    # The next feed page only holds the salamander; the other two are still recent.
    run2 = await run({"Amphibia": [salamander]}, datetime(2026, 12, 3, 15, 0, tzinfo=UTC))
    assert run2.active_alerts == 3
    assert run2.inat_carried_forward == 2
    assert published_ids() == first_ids
    active_rows = db.conn.execute(
        "SELECT COUNT(*) FROM sightings_alerts WHERE is_active = 1"
    ).fetchone()
    assert active_rows == (3,)

    # Past ALERT_STALE_HOURS every carried alert retires.
    run3 = await run({}, datetime(2026, 12, 7, 12, 0, tzinfo=UTC))
    assert run3.active_alerts == 0
    assert db.conn.execute(
        "SELECT COUNT(*) FROM sightings_alerts WHERE is_active = 1"
    ).fetchone() == (0,)


async def test_inat_volume_is_capped_within_free_tier_write_budget() -> None:
    db = _LocalSqliteD1()
    kv = StubKV()
    rows_by_iconic: dict[str, list[dict[str, Any]]] = {}
    for taxon_idx, iconic in enumerate(("Aves", "Mammalia", "Amphibia", "Insecta")):
        rows_by_iconic[iconic] = [
            _inat_row(
                taxon_idx * 1000 + i + 1,
                iconic=iconic,
                lat=43.0 + (i % 20) * 0.1,
                lng=-80.0 + (i // 20) * 0.1 + taxon_idx * 0.02,
                observed="2026-12-03T12:00:00Z",
            )
            for i in range(200)
        ]

    async def run(now: datetime) -> Any:
        return await run_ingestion_pipeline(
            ebird_api_key="ebird-test-key",
            openai_api_key=None,
            db=db,
            board_kv=kv,
            fetch_json=_make_inat_fetch(rows_by_iconic),
            post_json=_unused_post_json,
            now_utc=now,
        )

    run1 = await run(datetime(2026, 12, 3, 14, 30, tzinfo=UTC))
    assert run1.inat_fetched_raw == 800
    assert run1.active_alerts == 100
    assert run1.inat_capped == 700
    assert run1.estimated_rows_written <= 1_000

    run2 = await run(datetime(2026, 12, 3, 15, 0, tzinfo=UTC))
    assert run2.active_alerts == 100
    assert run2.estimated_rows_written < run1.estimated_rows_written
    # Daily projection at 48 cron runs stays under the Workers Free 100K rows/day limit.
    assert run1.estimated_rows_written * 48 < 100_000
