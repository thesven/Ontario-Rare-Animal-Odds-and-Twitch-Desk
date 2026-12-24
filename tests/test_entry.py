"""Tests for the Cloudflare Worker entrypoint."""

import json
import sqlite3
import sys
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

import entry
from entry import Default
from twitch_desk.config import (
    BOARD_SCHEMA_VERSION,
    BOARD_SNAPSHOT_KV_KEY,
    REGION_CODE,
    SHAREABLE_BOARD_KV_KEY,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "ebird_ca_on_sample.json"
MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


class _LocalEntryD1:
    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        for mig in sorted(MIGRATIONS_DIR.glob("*.sql")):
            self.conn.executescript(mig.read_text(encoding="utf-8"))
        self.read_calls = 0
        self.batch_calls = 0

    def prepare(self, query: str) -> Any:
        conn = self.conn
        if query.lstrip().upper().startswith("SELECT"):
            self.read_calls += 1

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
        self.batch_calls += 1
        with self.conn:
            for stmt in statements:
                stmt.exec_with()
        return []


class _StubKV:
    def __init__(self, values: dict[str, str] | None = None) -> None:
        self._values = values or {}
        self.puts: list[tuple[str, str]] = []

    async def get(self, key: str) -> str | None:
        return self._values.get(key)

    async def put(self, key: str, value: str) -> None:
        self._values[key] = value
        self.puts.append((key, value))


def _make_worker(env: object) -> Default:
    worker = Default.__new__(Default)
    worker.env = env
    return worker


async def test_health_endpoint() -> None:
    worker = _make_worker(SimpleNamespace())
    response = await worker.fetch(SimpleNamespace(url="https://example.test/api/health"))
    assert response.status == 200
    assert json.loads(response.body) == {
        "status": "ok",
        "region": REGION_CODE,
        "schema_version": BOARD_SCHEMA_VERSION,
    }
    assert response.headers["x-content-type-options"] == "nosniff"


async def test_api_rejects_non_get_methods_with_405() -> None:
    worker = _make_worker(SimpleNamespace())
    response = await worker.fetch(
        SimpleNamespace(url="https://example.test/api/board", method="POST")
    )
    assert response.status == 405
    assert response.headers["allow"] == "GET, HEAD"


async def test_board_endpoint_empty_fallback() -> None:
    worker = _make_worker(SimpleNamespace(BOARD_KV=_StubKV()))
    response = await worker.fetch(SimpleNamespace(url="https://example.test/api/board"))
    assert response.status == 200
    payload = json.loads(response.body)
    assert payload["schema_version"] == 2
    assert payload["region"] == REGION_CODE
    assert payload["status"] == "quiet"
    assert payload["alerts"] == []


async def test_board_endpoint_returns_cached_kv_snapshot_and_supports_etag_304() -> None:
    cached = json.dumps({"region": REGION_CODE, "status": "live", "alerts": [{"id": "a1"}]})
    db = _LocalEntryD1()
    worker = _make_worker(SimpleNamespace(BOARD_KV=_StubKV({BOARD_SNAPSHOT_KV_KEY: cached}), DB=db))

    response = await worker.fetch(SimpleNamespace(url="https://example.test/api/board"))
    assert response.status == 200
    assert json.loads(response.body)["status"] == "live"
    assert "max-age=60" in response.headers["cache-control"]
    assert response.headers["etag"].startswith('W/"')
    assert db.read_calls == 0
    assert db.batch_calls == 0

    not_modified = await worker.fetch(
        SimpleNamespace(
            url="https://example.test/api/board",
            headers={"If-None-Match": response.headers["etag"]},
        )
    )
    assert not_modified.status == 304
    assert not_modified.body == ""

    head_resp = await worker.fetch(
        SimpleNamespace(url="https://example.test/api/board", method="HEAD")
    )
    assert head_resp.status == 200
    assert head_resp.body == ""


async def test_scheduled_handler_skips_gracefully_without_ebird_key(capsys: Any) -> None:
    worker = _make_worker(SimpleNamespace())
    await worker.scheduled(
        SimpleNamespace(cron="*/30 * * * *"),
        SimpleNamespace(),
        SimpleNamespace(),
    )
    logged = json.loads(capsys.readouterr().out.strip())
    assert logged["event"] == "cron_skipped"
    assert logged["reason"] == "missing_ebird_api_key"


async def test_scheduled_handler_runs_full_pipeline_and_writes_d1_and_kv(
    monkeypatch: Any,
    capsys: Any,
) -> None:
    sample_records = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    db = _LocalEntryD1()
    kv = _StubKV()

    class _FakeResp:
        def __init__(self, payload: Any, status: int = 200) -> None:
            self._text = json.dumps(payload)
            self.status = status

        async def text(self) -> str:
            return self._text

    async def fake_worker_fetch(url: str, **kwargs: Any) -> _FakeResp:
        if "api.ebird.org" in url:
            return _FakeResp(sample_records)
        if "api.inaturalist.org" in url:
            return _FakeResp({"results": []})
        if "api.open-meteo.com" in url:
            lat_count = len(url.split("latitude=")[1].split("&")[0].split(","))
            return _FakeResp(
                [
                    {
                        "current": {
                            "temperature_2m": 0.5,
                            "precipitation": 0.0,
                            "wind_speed_10m": 12.0,
                            "wind_direction_10m": 270.0,
                            "wind_gusts_10m": 18.0,
                            "weather_code": 1,
                        }
                    }
                    for _ in range(lat_count)
                ]
            )
        if "api.openai.com" in url:
            return _FakeResp(
                {
                    "output_text": json.dumps(
                        {
                            "headline": "Mocked worker briefing.",
                            "odds_rationale": "Confirmed in fixture.",
                            "weather_and_habitat_notes": "Calm W wind.",
                            "field_considerations": "Respect public trails.",
                        }
                    )
                }
            )
        raise AssertionError(f"Unexpected fetch URL: {url}")

    # Grading depends on the time of day, and this handler reads the real clock.
    graded_runs: list[Any] = []

    async def fake_record_odds_grades(grades_db: Any, *_args: Any, **_kwargs: Any) -> None:
        graded_runs.append(grades_db)

    monkeypatch.setattr(entry, "fetch", fake_worker_fetch)
    monkeypatch.setattr("twitch_desk.pipeline.record_odds_grades", fake_record_odds_grades)

    worker = _make_worker(
        SimpleNamespace(
            EBIRD_API_KEY="ebird-secret",
            OPENAI_API_KEY="openai-secret",
            OPENAI_MODEL="gpt-4.1-mini",
            PROBABILITY_SHIFT_THRESHOLD="0.15",
            DB=db,
            BOARD_KV=kv,
        )
    )
    await worker.scheduled(
        SimpleNamespace(cron="*/30 * * * *"),
        SimpleNamespace(),
        SimpleNamespace(),
    )

    logged = json.loads(capsys.readouterr().out.strip())
    assert logged["event"] == "cron_complete"
    assert logged["openai_calls"] <= 5
    assert logged["grades_error"] is None
    assert graded_runs == [db]
    assert db.batch_calls == 1
    assert [key for key, _ in kv.puts] == [BOARD_SNAPSHOT_KV_KEY, SHAREABLE_BOARD_KV_KEY]


async def test_unknown_api_route_returns_404_json() -> None:
    worker = _make_worker(SimpleNamespace())
    response = await worker.fetch(SimpleNamespace(url="https://example.test/api/unknown"))
    assert response.status == 404
    assert json.loads(response.body) == {"error": "Not Found"}


async def test_scheduled_handler_logs_cron_error_on_upstream_failure(
    monkeypatch: Any,
    capsys: Any,
) -> None:
    async def failing_fetch(url: str, **kwargs: Any) -> Any:
        raise RuntimeError("eBird upstream 503")

    monkeypatch.setattr(entry, "fetch", failing_fetch)
    kv = _StubKV({BOARD_SNAPSHOT_KV_KEY: '{"status": "live"}'})
    worker = _make_worker(SimpleNamespace(EBIRD_API_KEY="ebird-secret", BOARD_KV=kv))

    await worker.scheduled(
        SimpleNamespace(cron="*/30 * * * *"),
        SimpleNamespace(),
        SimpleNamespace(),
    )

    logged = json.loads(capsys.readouterr().out.strip())
    assert logged["event"] == "cron_error"
    assert "eBird upstream 503" in logged["error"]
    assert kv.puts == []


async def test_config_endpoint_returns_ga_measurement_id() -> None:
    empty_worker = _make_worker(SimpleNamespace())
    empty_resp = await empty_worker.fetch(SimpleNamespace(url="https://example.test/api/config"))
    assert empty_resp.status == 200
    assert json.loads(empty_resp.body) == {"ga_measurement_id": ""}
    assert "max-age=300" in empty_resp.headers["cache-control"]

    configured_worker = _make_worker(SimpleNamespace(GA_MEASUREMENT_ID=" G-TEST12345 "))
    configured_resp = await configured_worker.fetch(
        SimpleNamespace(url="https://example.test/api/config")
    )
    assert configured_resp.status == 200
    assert json.loads(configured_resp.body) == {"ga_measurement_id": "G-TEST12345"}

    head_resp = await configured_worker.fetch(
        SimpleNamespace(url="https://example.test/api/config", method="HEAD")
    )
    assert head_resp.status == 200
    assert head_resp.body == ""


async def test_ingest_inat_auth_and_success(monkeypatch: Any) -> None:
    from datetime import UTC, datetime

    worker_unconfigured = _make_worker(SimpleNamespace())
    get_resp = await worker_unconfigured.fetch(
        SimpleNamespace(url="https://example.test/api/ingest-inat", method="GET")
    )
    assert get_resp.status == 405

    unconfigured_resp = await worker_unconfigured.fetch(
        SimpleNamespace(url="https://example.test/api/ingest-inat", method="POST")
    )
    assert unconfigured_resp.status == 503

    worker = _make_worker(
        SimpleNamespace(
            INGEST_SECRET="relay-secret",
            EBIRD_API_KEY="ebird-secret",
            DB=_LocalEntryD1(),
            BOARD_KV=_StubKV(),
        )
    )
    bad_auth = await worker.fetch(
        SimpleNamespace(
            url="https://example.test/api/ingest-inat",
            method="POST",
            headers={"authorization": "Bearer wrong"},
        )
    )
    assert bad_auth.status == 401

    today_iso = datetime.now(UTC).isoformat(timespec="seconds")

    async def fake_fetch(url: str, **kwargs: Any) -> Any:
        if "ebird.org" in url:
            return SimpleNamespace(status=200, text=lambda: _async_str("[]"))
        return SimpleNamespace(status=200, text=lambda: _async_str("{}"))

    async def _async_str(val: str) -> str:
        return val

    monkeypatch.setattr(entry, "fetch", fake_fetch)

    payload = json.dumps(
        {
            "observations": [
                {
                    "id": 999111,
                    "species_guess": "Red Fox",
                    "observed_on": today_iso[:10],
                    "time_observed_at": today_iso,
                    "place_guess": "Algonquin Park, ON, CA",
                    "geojson": {"coordinates": [-78.36, 45.55]},
                    "captive": False,
                    "mappable": True,
                    "obscured": False,
                    "quality_grade": "research",
                    "uri": "https://www.inaturalist.org/observations/999111",
                    "user": {"login": "ontario_birder"},
                    "taxon": {
                        "id": 42069,
                        "name": "Vulpes vulpes",
                        "preferred_common_name": "Red Fox",
                        "iconic_taxon_name": "Mammalia",
                        "rank_level": 10,
                        "threatened": False,
                        "observations_count": 50000,
                    },
                    "photos": [
                        {
                            "url": "https://static.inaturalist.org/photos/1/square.jpg",
                            "attribution": "(c) test",
                            "hidden": False,
                        }
                    ],
                }
            ]
        }
    )

    async def _body_text() -> str:
        return payload

    ok_resp = await worker.fetch(
        SimpleNamespace(
            url="https://example.test/api/ingest-inat",
            method="POST",
            headers={"authorization": "Bearer relay-secret"},
            text=_body_text,
        )
    )
    assert ok_resp.status == 200
    body = json.loads(ok_resp.body)
    assert body["status"] == "ok"
    assert body["active_alerts"] == 1
    assert body["inat_fetched"] == 1
    snapshot = json.loads(worker.env.BOARD_KV._values[BOARD_SNAPSHOT_KV_KEY])
    assert snapshot["alerts"][0]["taxon_group"] == "mammals"
    assert snapshot["alerts"][0]["common_name"] == "Red Fox"
