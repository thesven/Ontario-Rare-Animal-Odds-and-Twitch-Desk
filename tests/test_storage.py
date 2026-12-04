"""Unit tests for the D1 SQLite storage adapter."""

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from twitch_desk.models import (
    BoardAlert,
    FieldBriefing,
    ScoringFactor,
    WeatherContext,
)
from twitch_desk.storage import load_previous_alert_states, persist_pipeline_state

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


class SqliteD1Statement:
    """In-memory sqlite3 statement mimicking Cloudflare D1 prepared statements."""

    def __init__(self, conn: sqlite3.Connection, sql: str) -> None:
        self._conn = conn
        self._sql = sql
        self._params: tuple[Any, ...] = ()

    def bind(self, *values: Any) -> SqliteD1Statement:
        self._params = values
        return self

    async def all(self) -> SimpleNamespace:
        cur = self._conn.execute(self._sql, self._params)
        cols = [desc[0] for desc in (cur.description or [])]
        rows = [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]
        return SimpleNamespace(results=rows)


class SqliteD1Database:
    """In-memory sqlite3 database mimicking Cloudflare D1 prepare/batch."""

    def __init__(self) -> None:
        self.conn = sqlite3.connect(":memory:")
        for mig in sorted(MIGRATIONS_DIR.glob("*.sql")):
            self.conn.executescript(mig.read_text(encoding="utf-8"))
        self.read_calls = 0
        self.batch_calls = 0
        self.last_batch_type: type[Any] | None = None

    def prepare(self, query: str) -> SqliteD1Statement:
        stmt = SqliteD1Statement(self.conn, query)
        if query.lstrip().upper().startswith("SELECT"):
            self.read_calls += 1
        return stmt

    async def batch(self, statements: list[SqliteD1Statement]) -> list[SimpleNamespace]:
        self.batch_calls += 1
        self.last_batch_type = type(statements)
        assert isinstance(statements, list), "db.batch() must receive a Python list, not a tuple"
        results: list[SimpleNamespace] = []
        with self.conn:
            for stmt in statements:
                cur = self.conn.execute(stmt._sql, stmt._params)
                cols = [desc[0] for desc in (cur.description or [])]
                rows = [dict(zip(cols, row, strict=True)) for row in cur.fetchall()]
                results.append(SimpleNamespace(results=rows))
        return results


def _make_alert(
    *,
    alert_id: str = "snwowl1:L123456",
    prob: float = 0.78,
    is_fallback: bool = False,
) -> BoardAlert:
    return BoardAlert(
        alert_id=alert_id,
        species_code="snwowl1",
        common_name="Snowy Owl",
        scientific_name="Bubo scandiacus",
        hotspot_id="L123456",
        hotspot_name="Tommy Thompson Park",
        county_name="Toronto",
        ontario_region="Greater Toronto Area / York Region",
        lat=43.6215,
        lng=-79.3365,
        is_private_location=False,
        rarity_tier="irruptive",
        first_seen_at="2026-12-03T11:15:00+00:00",
        last_seen_at="2026-12-03T13:50:00+00:00",
        confirmation_count=3,
        observer_count=2,
        refind_probability=prob,
        implied_odds="-355",
        trend_direction="new",
        probability_delta=0.0,
        scoring_factors=(ScoringFactor("Seen 40m ago", 0.30),),
        weather=WeatherContext(-1.5, 22.0, 38.0, "NW", 0.0, "Clear"),
        briefing=FieldBriefing(
            headline="Owl active on the spit.",
            odds_rationale="Confirmed across 3 checklists.",
            weather_and_habitat_notes="NW gusts 38 km/h.",
            field_considerations="Stay on gravel trail.",
            generated_at="2026-12-03T14:30:00+00:00",
            is_fallback=is_fallback,
            model_name="deterministic-fallback" if is_fallback else "gpt-4.1-mini",
        ),
    )


async def test_persist_and_load_round_trip_with_sqlite_migrations() -> None:
    db = SqliteD1Database()
    alert = _make_alert()

    stmt_count = await persist_pipeline_state(
        db,
        active_alerts=[alert],
        updated_briefing_ids={alert.alert_id},
        previously_active_ids=frozenset(),
        now_iso="2026-12-03T14:30:00+00:00",
    )
    assert stmt_count == 5
    assert db.batch_calls == 1
    assert db.last_batch_type is list

    # Seed an old (>14d) snapshot and a dropped active alert to verify pruning & deactivation
    with db.conn:
        db.conn.execute(
            """
            INSERT INTO sightings_alerts (
                alert_id, species_code, common_name, scientific_name, hotspot_id,
                hotspot_name, ontario_region, lat, lng, last_seen_at, confirmation_count,
                refind_probability, trend_direction, last_checked_at, updated_at, is_active
            ) VALUES (
                'old:L9', 'old', 'Old Bird', 'Oldus', 'L9',
                'Old Park', 'Greater Toronto Area / York Region', 43.6, -79.3,
                '2026-11-29T10:00:00+00:00', 1, 0.25, 'fading',
                '2026-12-03T14:00:00+00:00', '2026-12-03T14:00:00+00:00', 1
            )
            """
        )
        db.conn.execute(
            """
            INSERT INTO probability_snapshots (
                alert_id, recorded_at, refind_probability, confirmation_count
            ) VALUES ('snwowl1:L123456', '2026-11-10T00:00:00+00:00', 0.40, 1)
            """
        )

    states, previously_active = await load_previous_alert_states(db)
    assert db.read_calls == 2
    assert previously_active == frozenset({"snwowl1:L123456", "old:L9"})
    loaded = states["snwowl1:L123456"]
    assert loaded.refind_probability == 0.78
    assert loaded.cached_briefing is not None
    assert loaded.cached_briefing.headline == "Owl active on the spit."
    assert len(loaded.probability_history) == 2

    # Second run drops old:L9 and prunes the 2026-11-10 snapshot
    await persist_pipeline_state(
        db,
        active_alerts=[alert],
        updated_briefing_ids=set(),
        previously_active_ids=previously_active,
        now_iso="2026-12-03T15:00:00+00:00",
    )

    old_active = db.conn.execute(
        "SELECT is_active FROM sightings_alerts WHERE alert_id = 'old:L9'"
    ).fetchone()
    assert old_active == (0,)

    remaining_old_snaps = db.conn.execute(
        "SELECT COUNT(*) FROM probability_snapshots WHERE recorded_at < '2026-11-19T00:00:00+00:00'"
    ).fetchone()
    assert remaining_old_snaps == (0,)

    stored_weather = db.conn.execute(
        "SELECT weather_json FROM sightings_alerts WHERE alert_id = 'snwowl1:L123456'"
    ).fetchone()
    assert stored_weather is not None
    assert json.loads(stored_weather[0])["wind_cardinal"] == "NW"
