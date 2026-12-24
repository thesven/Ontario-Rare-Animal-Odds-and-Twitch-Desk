"""Unit tests for saving each morning's odds and recording what was reported next."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from test_storage import SqliteD1Database, _make_alert, _query_plan
from twitch_desk.config import BOARD_SNAPSHOT_KV_KEY, GRADE_OPEN_DAYS, SCORING_VERSION
from twitch_desk.ebird import normalize_ebird_observations
from twitch_desk.grades import (
    _RECORD_FIRST_REPORTS_SQL,
    _SAVE_MORNING_LINES_SQL,
    record_odds_grades,
)
from twitch_desk.inaturalist import InaturalistIngestResult
from twitch_desk.merge import merge_wildlife_observations, union_inat_carry_forward
from twitch_desk.models import BoardAlert, NormalizedObservation
from twitch_desk.pipeline import PipelineRunResult, run_ingestion_pipeline
from twitch_desk.storage import persist_pipeline_state

OWL = _make_alert(alert_id="sheowl:L1", prob=0.24)
GULL = _make_alert(alert_id="slbgul:L2", prob=0.62)
SIX_AM = datetime(2026, 12, 3, 11, 0, tzinfo=UTC)  # 6:00 AM in Ontario, standard time

EBIRD_ROW: dict[str, Any] = {
    "speciesCode": "sheowl",
    "comName": "Short-eared Owl",
    "sciName": "Asio flammeus",
    "locId": "L1",
    "locName": "Marsh",
    "lat": 43.6,
    "lng": -79.3,
    "locationPrivate": False,
    "subnational2Code": "CA-ON-TO",
}


def _obs(alert: BoardAlert, *times: str) -> NormalizedObservation:
    """Build an observation of ``alert`` reported at each of ``times``."""
    ordered = sorted(times)
    return NormalizedObservation(
        alert_id=alert.alert_id,
        species_code=alert.species_code,
        common_name=alert.common_name,
        scientific_name=alert.scientific_name,
        hotspot_id=alert.hotspot_id,
        hotspot_name=alert.hotspot_name,
        county_name=alert.county_name,
        ontario_region=alert.ontario_region,
        lat=alert.lat,
        lng=alert.lng,
        is_private_location=False,
        first_seen_at=ordered[0],
        last_seen_at=ordered[-1],
        report_times=tuple(ordered),
    )


async def _persist(db: SqliteD1Database, *alerts: BoardAlert, now: datetime) -> None:
    await persist_pipeline_state(
        db,
        active_alerts=alerts,
        updated_briefing_ids=set(),
        previously_active_ids=frozenset(),
        now_iso=now.isoformat(timespec="seconds"),
    )


def _rows(db: SqliteD1Database, columns: str) -> list[tuple[Any, ...]]:
    return db.conn.execute(
        f"SELECT {columns} FROM odds_grades ORDER BY line_date, alert_id"
    ).fetchall()


async def test_first_morning_run_saves_one_line_per_active_alert() -> None:
    db = SqliteD1Database()
    await _persist(db, OWL, GULL, now=SIX_AM)
    await record_odds_grades(db, [], now_utc=SIX_AM)

    # A second run the same morning, with moved odds and a new alert, changes nothing.
    later = SIX_AM + timedelta(minutes=15)
    await _persist(
        db, replace(OWL, refind_probability=0.9), GULL, _make_alert(alert_id="new:L3"), now=later
    )
    await record_odds_grades(db, [], now_utc=later)

    assert _rows(db, "line_date, alert_id, line_at, refind_probability, next_seen_at") == [
        ("2026-12-03", "sheowl:L1", "2026-12-03T11:00:00+00:00", 0.24, None),
        ("2026-12-03", "slbgul:L2", "2026-12-03T11:00:00+00:00", 0.62, None),
    ]
    assert _rows(db, "DISTINCT scoring_version, scoring_factors_json") == [
        (SCORING_VERSION, '[{"label": "Seen 40m ago", "impact": 0.3}]')
    ]


async def test_inactive_alerts_get_no_line() -> None:
    db = SqliteD1Database()
    await _persist(db, OWL, GULL, now=SIX_AM)
    db.conn.execute("UPDATE sightings_alerts SET is_active = 0 WHERE alert_id = 'slbgul:L2'")
    await record_odds_grades(db, [], now_utc=SIX_AM)
    assert _rows(db, "alert_id") == [("sheowl:L1",)]


@pytest.mark.parametrize(
    ("now", "line_date"),
    [
        (datetime(2026, 12, 3, 10, 59, tzinfo=UTC), None),  # 5:59 AM EST
        (datetime(2026, 12, 3, 13, 59, tzinfo=UTC), "2026-12-03"),  # 8:59 AM EST
        (datetime(2026, 12, 3, 14, 0, tzinfo=UTC), None),  # 9:00 AM EST
        (datetime(2027, 7, 1, 9, 59, tzinfo=UTC), None),  # 5:59 AM EDT
        (datetime(2027, 7, 1, 10, 0, tzinfo=UTC), "2027-07-01"),  # 6:00 AM EDT
        (datetime(2027, 3, 14, 10, 0, tzinfo=UTC), "2027-03-14"),  # clocks go forward
        (datetime(2027, 11, 7, 10, 30, tzinfo=UTC), None),  # clocks go back: 5:30 AM EST
        (datetime(2027, 11, 7, 11, 0, tzinfo=UTC), "2027-11-07"),
    ],
)
async def test_lines_are_saved_only_in_the_ontario_morning(
    now: datetime, line_date: str | None
) -> None:
    db = SqliteD1Database()
    last_seen = (now - timedelta(hours=1)).isoformat(timespec="seconds")
    await _persist(db, replace(OWL, last_seen_at=last_seen), now=now)
    await record_odds_grades(db, [], now_utc=now)
    assert _rows(db, "line_date") == ([] if line_date is None else [(line_date,)])


async def test_next_report_is_the_first_one_after_the_line() -> None:
    db = SqliteD1Database()
    await _persist(db, OWL, GULL, now=SIX_AM)
    await record_odds_grades(db, [], now_utc=SIX_AM)

    # Seen before the line, exactly at it, then twice after it.
    seen = _obs(
        OWL,
        "2026-12-03T10:00:00+00:00",
        "2026-12-03T11:00:00+00:00",
        "2026-12-03T15:00:00+00:00",
        "2026-12-03T19:00:00+00:00",
    )
    old_only = _obs(GULL, "2026-12-03T10:30:00+00:00")
    await record_odds_grades(db, [seen, old_only], now_utc=SIX_AM + timedelta(days=1))
    assert _rows(db, "line_date, alert_id, next_seen_at") == [
        ("2026-12-03", "sheowl:L1", "2026-12-03T15:00:00+00:00"),
        ("2026-12-03", "slbgul:L2", None),
        ("2026-12-04", "sheowl:L1", None),
        ("2026-12-04", "slbgul:L2", None),
    ]


async def test_late_upload_replaces_a_later_report_but_not_an_earlier_one() -> None:
    db = SqliteD1Database()
    await _persist(db, OWL, now=SIX_AM)
    await record_odds_grades(db, [], now_utc=SIX_AM)

    for days, report, expected in (
        (1, "2026-12-04T10:00:00+00:00", "2026-12-04T10:00:00+00:00"),
        (2, "2026-12-03T16:00:00+00:00", "2026-12-03T16:00:00+00:00"),
        (3, "2026-12-05T12:00:00+00:00", "2026-12-03T16:00:00+00:00"),
    ):
        await record_odds_grades(db, [_obs(OWL, report)], now_utc=SIX_AM + timedelta(days=days))
        assert _rows(db, "next_seen_at")[0] == (expected,)


async def test_one_report_settles_every_open_line_and_closed_lines_stay_put() -> None:
    db = SqliteD1Database()
    for day in range(6):
        now = SIX_AM + timedelta(days=day)
        last_seen = (now - timedelta(hours=1)).isoformat(timespec="seconds")
        await _persist(db, replace(OWL, last_seen_at=last_seen), now=now)
        await record_odds_grades(db, [], now_utc=now)

    report = "2026-12-08T20:00:00+00:00"
    await record_odds_grades(db, [_obs(OWL, report)], now_utc=SIX_AM + timedelta(days=6))
    assert GRADE_OPEN_DAYS == 4
    assert _rows(db, "line_date, next_seen_at") == [
        ("2026-12-03", None),
        ("2026-12-04", None),
        ("2026-12-05", report),
        ("2026-12-06", report),
        ("2026-12-07", report),
        ("2026-12-08", report),
        ("2026-12-09", None),
    ]


async def test_other_hours_do_not_touch_the_database() -> None:
    db = SqliteD1Database()
    await _persist(db, OWL, now=SIX_AM)
    batches = db.batch_calls
    await record_odds_grades(db, [], now_utc=SIX_AM + timedelta(hours=12))
    assert db.batch_calls == batches


async def test_grades_outlive_the_alert_and_snapshot_pruning() -> None:
    db = SqliteD1Database()
    db.conn.execute("PRAGMA foreign_keys = ON")
    await _persist(db, OWL, now=SIX_AM)
    await record_odds_grades(db, [], now_utc=SIX_AM)

    for days in (10, 40):
        await _persist(db, now=SIX_AM + timedelta(days=days))

    assert db.conn.execute("SELECT COUNT(*) FROM sightings_alerts").fetchone() == (0,)
    assert db.conn.execute("SELECT COUNT(*) FROM probability_snapshots").fetchone() == (0,)
    assert _rows(db, "alert_id") == [("sheowl:L1",)]


async def test_missing_database_is_a_no_op() -> None:
    await record_odds_grades(None, [], now_utc=SIX_AM)


def test_grade_queries_use_indexes() -> None:
    db = SqliteD1Database()
    reports = _query_plan(db, _RECORD_FIRST_REPORTS_SQL, ("[]", "2026-12-01"))
    lines = _query_plan(db, _SAVE_MORNING_LINES_SQL, ("d", "t", 1, "d"))
    for step in (*reports, *lines):
        assert not step.startswith(("SCAN g", "SCAN odds_grades", "SCAN sightings_alerts")), step


def test_every_report_time_survives_normalizing_and_merging() -> None:
    times = ("2026-12-03 08:00", "2026-12-02 16:00", "2026-12-03 08:00", "2026-12-01 09:30")
    ebird = normalize_ebird_observations(
        [{**EBIRD_ROW, "obsDt": obs_dt, "subId": f"S{i}"} for i, obs_dt in enumerate(times)]
    ).observations
    expected = (
        "2026-12-01T14:30:00+00:00",
        "2026-12-02T21:00:00+00:00",
        "2026-12-03T13:00:00+00:00",
    )
    assert ebird[0].report_times == expected

    # A carried-forward iNaturalist alert stores only its first and last times.
    inat_times = ("2026-12-02T09:00:00+00:00", "2026-12-03T20:00:00+00:00")
    carried = replace(
        ebird[0],
        alert_id="inat:1:43.60:-79.30",
        data_source="inaturalist",
        first_seen_at=inat_times[0],
        last_seen_at=inat_times[1],
        report_times=(),
    )
    (merged,), _ = merge_wildlife_observations(ebird, [carried])
    assert merged.report_times == tuple(sorted({*expected, *inat_times}))

    fresh = replace(carried, first_seen_at=inat_times[1], report_times=(inat_times[1],))
    (union,) = union_inat_carry_forward([fresh], [carried])
    assert union.report_times == inat_times


async def _run_pipeline(
    db: SqliteD1Database, ebird_rows: list[dict[str, Any]], *, now: datetime
) -> tuple[PipelineRunResult, list[str]]:
    """Run the pipeline on eBird rows alone and return its result and the KV keys written."""
    published: list[str] = []

    class _KV:
        async def put(self, key: str, _value: str) -> None:
            published.append(key)

    async def fetch_json(url: str, _headers: dict[str, str]) -> Any:
        return ebird_rows if "api.ebird.org" in url else {}

    async def post_json(*_args: Any) -> Any:
        raise AssertionError("no OpenAI call expected without a key")

    result = await run_ingestion_pipeline(
        ebird_api_key="key",
        openai_api_key=None,
        db=db,
        board_kv=_KV(),
        fetch_json=fetch_json,
        post_json=post_json,
        now_utc=now,
        inat_result_override=InaturalistIngestResult((), 0, 0),
    )
    return result, published


async def test_pipeline_saves_the_published_odds_and_the_next_report() -> None:
    db = SqliteD1Database()
    before = {**EBIRD_ROW, "obsDt": "2026-12-03 05:00", "subId": "S1"}
    after = {**EBIRD_ROW, "obsDt": "2026-12-03 14:00", "subId": "S2"}

    first, _ = await _run_pipeline(db, [before], now=SIX_AM)
    await _run_pipeline(db, [before, after], now=SIX_AM + timedelta(hours=10))
    last, _ = await _run_pipeline(db, [before, after], now=SIX_AM + timedelta(days=1))

    assert first.grades_error is None and last.grades_error is None
    assert _rows(db, "line_date, refind_probability, next_seen_at") == [
        ("2026-12-03", first.snapshot.alerts[0].refind_probability, "2026-12-03T19:00:00+00:00"),
        ("2026-12-04", last.snapshot.alerts[0].refind_probability, None),
    ]


async def test_a_grading_failure_still_publishes_the_board() -> None:
    db = SqliteD1Database()
    db.conn.execute("DROP TABLE odds_grades")  # as if the migration had not been applied
    result, published = await _run_pipeline(db, [], now=SIX_AM)
    assert BOARD_SNAPSHOT_KV_KEY in published
    assert result.grades_error is not None
    assert "odds_grades" in result.grades_error
