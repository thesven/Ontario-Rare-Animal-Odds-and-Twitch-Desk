"""Unit tests for the D1 SQLite storage adapter."""

import json
import sqlite3
from dataclasses import replace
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

    persisted = await persist_pipeline_state(
        db,
        active_alerts=[alert],
        updated_briefing_ids={alert.alert_id},
        previously_active_ids=frozenset(),
        now_iso="2026-12-03T14:30:00+00:00",
    )
    # upsert + snapshot + briefing + stale deactivation + 4 prune statements
    assert persisted.statements == 8
    assert persisted.estimated_rows_written == 2 + 2 + 1 + 5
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

    previous = await load_previous_alert_states(db)
    states, previously_active = previous.states, previous.previously_active_ids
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


async def test_unchanged_alert_skips_upsert_and_snapshot_writes() -> None:
    db = SqliteD1Database()
    alert = _make_alert()
    await persist_pipeline_state(
        db,
        active_alerts=[alert],
        updated_briefing_ids={alert.alert_id},
        previously_active_ids=frozenset(),
        now_iso="2026-12-03T14:30:00+00:00",
    )

    previous = await load_previous_alert_states(db, now_iso="2026-12-03T15:00:00+00:00")
    unchanged = await persist_pipeline_state(
        db,
        active_alerts=[alert],
        updated_briefing_ids=set(),
        previously_active_ids=previous.previously_active_ids,
        now_iso="2026-12-03T15:00:00+00:00",
        fingerprints=previous.fingerprints,
    )
    assert unchanged.statements == 5  # maintenance statements only
    assert unchanged.estimated_rows_written == 5

    moved = replace(alert, refind_probability=0.61, implied_odds="-156")
    previous = await load_previous_alert_states(db, now_iso="2026-12-03T15:30:00+00:00")
    changed = await persist_pipeline_state(
        db,
        active_alerts=[moved],
        updated_briefing_ids=set(),
        previously_active_ids=previous.previously_active_ids,
        now_iso="2026-12-03T15:30:00+00:00",
        fingerprints=previous.fingerprints,
    )
    assert changed.statements == 7  # upsert + snapshot + maintenance
    snapshot_probs = [
        row[0]
        for row in db.conn.execute(
            "SELECT refind_probability FROM probability_snapshots ORDER BY recorded_at"
        )
    ]
    assert snapshot_probs == [0.78, 0.61]


async def test_active_inat_alert_is_returned_for_carry_forward() -> None:
    db = SqliteD1Database()
    inat_alert = replace(
        _make_alert(alert_id="inat:26790:45.58:-78.37"),
        species_code="inat-26790",
        common_name="Spotted Salamander",
        scientific_name="Ambystoma maculatum",
        hotspot_id=None,
        hotspot_name="Algonquin Park, ON, Canada",
        taxon_group="amphibians",
        data_source="inaturalist",
        is_threatened=True,
        is_reviewed_valid=True,
        global_obs_count=1200,
        photo_url="https://inaturalist-open-data.s3.amazonaws.com/photos/1/medium.jpg",
        photo_attribution="(c) Observer",
        external_url="https://www.inaturalist.org/observations/1",
    )
    await persist_pipeline_state(
        db,
        active_alerts=[inat_alert, _make_alert()],
        updated_briefing_ids=set(),
        previously_active_ids=frozenset(),
        now_iso="2026-12-03T14:30:00+00:00",
    )

    previous = await load_previous_alert_states(db, now_iso="2026-12-03T15:00:00+00:00")

    (carried,) = previous.carry_forward
    assert carried.alert_id == inat_alert.alert_id
    assert carried.data_source == "inaturalist"
    assert carried.taxon_group == "amphibians"
    assert carried.is_reviewed_valid is True
    assert carried.is_threatened is True
    assert carried.global_obs_count == 1200
    assert carried.first_seen_at == inat_alert.first_seen_at
    assert carried.last_seen_at == inat_alert.last_seen_at
    assert carried.confirmation_count == inat_alert.confirmation_count
    assert carried.photo_url == inat_alert.photo_url


async def test_load_skips_old_inactive_rows_and_persist_prunes_them() -> None:
    db = SqliteD1Database()
    with db.conn:
        for alert_id, last_seen in (
            ("gone:L1", "2026-11-10T10:00:00+00:00"),
            ("recent:L2", "2026-12-02T10:00:00+00:00"),
        ):
            db.conn.execute(
                """
                INSERT INTO sightings_alerts (
                    alert_id, species_code, common_name, scientific_name, hotspot_id,
                    hotspot_name, ontario_region, lat, lng, last_seen_at, confirmation_count,
                    refind_probability, trend_direction, last_checked_at, updated_at, is_active
                ) VALUES (
                    ?, 'sp', 'Bird', 'Avis', 'L1', 'Park',
                    'Greater Toronto Area / York Region', 43.6, -79.3, ?, 1, 0.3, 'fading',
                    ?, ?, 0
                )
                """,
                (alert_id, last_seen, last_seen, last_seen),
            )
        db.conn.execute(
            """
            INSERT INTO probability_snapshots (
                alert_id, recorded_at, refind_probability, confirmation_count
            ) VALUES ('gone:L1', '2026-11-12T00:00:00+00:00', 0.3, 1)
            """
        )
        db.conn.execute(
            """
            INSERT INTO ai_briefings (
                alert_id, headline, odds_rationale, weather_and_habitat_notes,
                field_considerations, probability_at_generation, model_name, generated_at
            ) VALUES ('gone:L1', 'h', 'o', 'w', 'f', 0.3, 'm', '2026-11-10T10:00:00+00:00')
            """
        )

    previous = await load_previous_alert_states(db, now_iso="2026-12-03T15:00:00+00:00")
    assert set(previous.states) == {"recent:L2"}
    assert previous.previously_active_ids == frozenset()

    db.conn.execute("PRAGMA foreign_keys = ON")
    await persist_pipeline_state(
        db,
        active_alerts=[],
        updated_briefing_ids=set(),
        previously_active_ids=frozenset(),
        now_iso="2026-12-03T15:00:00+00:00",
    )

    remaining = {row[0] for row in db.conn.execute("SELECT alert_id FROM sightings_alerts")}
    assert remaining == {"recent:L2"}
    assert db.conn.execute(
        "SELECT COUNT(*) FROM ai_briefings WHERE alert_id = 'gone:L1'"
    ).fetchone() == (0,)


def _insert_alert(db: SqliteD1Database, alert_id: str, *, last_seen: str, is_active: int) -> None:
    db.conn.execute(
        """
        INSERT INTO sightings_alerts (
            alert_id, species_code, common_name, scientific_name, hotspot_id,
            hotspot_name, ontario_region, lat, lng, last_seen_at, confirmation_count,
            refind_probability, trend_direction, last_checked_at, updated_at, is_active
        ) VALUES (
            ?, 'sp', 'Bird', 'Avis', 'L1', 'Park',
            'Greater Toronto Area / York Region', 43.6, -79.3, ?, 1, 0.5, 'steady',
            ?, ?, ?
        )
        """,
        (alert_id, last_seen, last_seen, last_seen, is_active),
    )


async def test_load_returns_newest_history_points_oldest_first_for_loaded_alerts_only() -> None:
    db = SqliteD1Database()
    with db.conn:
        _insert_alert(db, "live:L1", last_seen="2026-12-03T13:00:00+00:00", is_active=1)
        _insert_alert(db, "stale:L2", last_seen="2026-11-20T13:00:00+00:00", is_active=0)
        # Inserted newest-first so the result order cannot come from insertion order.
        for hour in range(5, -1, -1):
            db.conn.execute(
                """
                INSERT INTO probability_snapshots (
                    alert_id, recorded_at, refind_probability, confirmation_count
                ) VALUES ('live:L1', ?, ?, 1)
                """,
                (f"2026-12-03T0{hour}:00:00+00:00", hour / 10),
            )
        db.conn.execute(
            """
            INSERT INTO probability_snapshots (
                alert_id, recorded_at, refind_probability, confirmation_count
            ) VALUES ('stale:L2', '2026-11-20T13:00:00+00:00', 0.2, 1)
            """
        )

    previous = await load_previous_alert_states(
        db, now_iso="2026-12-03T15:00:00+00:00", history_limit=3
    )

    assert set(previous.states) == {"live:L1"}
    history = previous.states["live:L1"].probability_history
    assert [point.recorded_at for point in history] == [
        "2026-12-03T03:00:00+00:00",
        "2026-12-03T04:00:00+00:00",
        "2026-12-03T05:00:00+00:00",
    ]
    assert [point.refind_probability for point in history] == [0.3, 0.4, 0.5]
    # The oldest price is known even though the history above no longer holds it.
    assert previous.states["live:L1"].on_board_since == "2026-12-03T00:00:00+00:00"


def _query_plan(db: SqliteD1Database, sql: str, params: tuple[Any, ...]) -> list[str]:
    return [row[3] for row in db.conn.execute(f"EXPLAIN QUERY PLAN {sql}", params)]


def test_history_load_walks_the_alert_time_index_instead_of_scanning_snapshots() -> None:
    from twitch_desk.storage import _LOAD_RECENT_SNAPSHOTS_SQL

    plan = _query_plan(db=SqliteD1Database(), sql=_LOAD_RECENT_SNAPSHOTS_SQL, params=(12, ""))

    assert any("idx_probability_snapshots_alert_time" in step for step in plan)
    assert not any(step.startswith("SCAN p") or step.startswith("SCAN q") for step in plan)
    assert not any("TEMP B-TREE" in step for step in plan)


def test_oldest_price_lookup_uses_the_alert_time_index() -> None:
    from twitch_desk.storage import _LOAD_ALERTS_AND_BRIEFINGS_SQL

    plan = _query_plan(db=SqliteD1Database(), sql=_LOAD_ALERTS_AND_BRIEFINGS_SQL, params=("",))

    assert any("SEARCH q USING COVERING INDEX" in step for step in plan)
    assert not any(step.startswith("SCAN q") for step in plan)


def test_snapshot_retention_prune_uses_the_recorded_at_index() -> None:
    from twitch_desk.storage import _PRUNE_OLD_SNAPSHOTS_SQL

    plan = _query_plan(
        db=SqliteD1Database(),
        sql=_PRUNE_OLD_SNAPSHOTS_SQL,
        params=("2026-11-20T00:00:00+00:00",),
    )

    assert any("idx_probability_snapshots_recorded_at" in step for step in plan)
    assert not any(step.startswith("SCAN") for step in plan)
