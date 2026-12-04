"""D1 SQLite storage adapter for normalized alerts, probability history, and briefings."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from twitch_desk.config import (
    ALERT_STALE_HOURS,
    MAX_PROBABILITY_HISTORY_POINTS,
    SNAPSHOT_RETENTION_DAYS,
)
from twitch_desk.models import BoardAlert, FieldBriefing, ProbabilityPoint
from twitch_desk.scoring import PreviousAlertState

_LOAD_ALERTS_AND_BRIEFINGS_SQL = """
SELECT
    s.alert_id,
    s.refind_probability,
    s.is_active,
    b.headline,
    b.odds_rationale,
    b.weather_and_habitat_notes,
    b.field_considerations,
    b.probability_at_generation,
    b.model_name,
    b.generated_at,
    b.is_fallback
FROM sightings_alerts AS s
LEFT JOIN ai_briefings AS b
    ON b.alert_id = s.alert_id
""".strip()

_LOAD_RECENT_SNAPSHOTS_SQL = """
SELECT alert_id, recorded_at, refind_probability
FROM (
    SELECT
        alert_id,
        recorded_at,
        refind_probability,
        ROW_NUMBER() OVER (
            PARTITION BY alert_id
            ORDER BY recorded_at DESC, id DESC
        ) AS rn
    FROM probability_snapshots
)
WHERE rn <= ?
ORDER BY alert_id ASC, recorded_at ASC
""".strip()

_UPSERT_ALERT_SQL = """
INSERT INTO sightings_alerts (
    alert_id,
    species_code,
    common_name,
    scientific_name,
    hotspot_id,
    hotspot_name,
    ontario_region,
    lat,
    lng,
    last_seen_at,
    confirmation_count,
    refind_probability,
    trend_direction,
    last_checked_at,
    updated_at,
    county_name,
    first_seen_at,
    observer_count,
    is_private_location,
    rarity_tier,
    scoring_factors_json,
    weather_json,
    taxon_group,
    data_source,
    is_threatened,
    photo_url,
    photo_attribution,
    external_url,
    is_active
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
ON CONFLICT(alert_id) DO UPDATE SET
    species_code = excluded.species_code,
    common_name = excluded.common_name,
    scientific_name = excluded.scientific_name,
    hotspot_id = excluded.hotspot_id,
    hotspot_name = excluded.hotspot_name,
    ontario_region = excluded.ontario_region,
    lat = excluded.lat,
    lng = excluded.lng,
    last_seen_at = excluded.last_seen_at,
    confirmation_count = excluded.confirmation_count,
    refind_probability = excluded.refind_probability,
    trend_direction = excluded.trend_direction,
    last_checked_at = excluded.last_checked_at,
    updated_at = excluded.updated_at,
    county_name = excluded.county_name,
    first_seen_at = excluded.first_seen_at,
    observer_count = excluded.observer_count,
    is_private_location = excluded.is_private_location,
    rarity_tier = excluded.rarity_tier,
    scoring_factors_json = excluded.scoring_factors_json,
    weather_json = excluded.weather_json,
    taxon_group = excluded.taxon_group,
    data_source = excluded.data_source,
    is_threatened = excluded.is_threatened,
    photo_url = excluded.photo_url,
    photo_attribution = excluded.photo_attribution,
    external_url = excluded.external_url,
    is_active = 1
""".strip()

_INSERT_SNAPSHOT_SQL = """
INSERT INTO probability_snapshots (
    alert_id,
    recorded_at,
    refind_probability,
    confirmation_count
)
VALUES (?, ?, ?, ?)
""".strip()

_UPSERT_BRIEFING_SQL = """
INSERT INTO ai_briefings (
    alert_id,
    headline,
    odds_rationale,
    weather_and_habitat_notes,
    field_considerations,
    probability_at_generation,
    model_name,
    generated_at,
    is_fallback
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT(alert_id) DO UPDATE SET
    headline = excluded.headline,
    odds_rationale = excluded.odds_rationale,
    weather_and_habitat_notes = excluded.weather_and_habitat_notes,
    field_considerations = excluded.field_considerations,
    probability_at_generation = excluded.probability_at_generation,
    model_name = excluded.model_name,
    generated_at = excluded.generated_at,
    is_fallback = excluded.is_fallback
""".strip()

_DEACTIVATE_STALE_ALERTS_SQL = """
UPDATE sightings_alerts
SET is_active = 0, last_checked_at = ?, updated_at = ?
WHERE is_active = 1 AND last_seen_at < ?
""".strip()

_DEACTIVATE_ALERT_BY_ID_SQL = """
UPDATE sightings_alerts
SET is_active = 0, last_checked_at = ?, updated_at = ?
WHERE alert_id = ?
""".strip()

_PRUNE_OLD_SNAPSHOTS_SQL = """
DELETE FROM probability_snapshots
WHERE recorded_at < ?
""".strip()


def _extract_rows(query_result: Any) -> list[dict[str, Any]]:
    """Normalize D1 query results whether returned as dict, JsDict, or stub object."""
    if query_result is None:
        return []
    raw_results: Any
    if isinstance(query_result, Mapping):
        raw_results = query_result.get("results", [])
    elif hasattr(query_result, "results"):
        raw_results = query_result.results
    elif isinstance(query_result, Sequence) and not isinstance(query_result, (str, bytes)):
        raw_results = query_result
    else:
        return []

    if raw_results is None:
        return []
    rows: list[dict[str, Any]] = []
    for item in raw_results:
        if isinstance(item, Mapping):
            rows.append(dict(item))
    return rows


async def load_previous_alert_states(
    db: Any,
    *,
    history_limit: int = MAX_PROBABILITY_HISTORY_POINTS,
) -> tuple[dict[str, PreviousAlertState], frozenset[str]]:
    """Load prior alert state, cached briefings, and recent probability history in <= 2 reads."""
    if db is None:
        return ({}, frozenset())

    alerts_res = await db.prepare(_LOAD_ALERTS_AND_BRIEFINGS_SQL).all()
    snapshots_res = await db.prepare(_LOAD_RECENT_SNAPSHOTS_SQL).bind(history_limit).all()

    history_by_alert: dict[str, list[ProbabilityPoint]] = {}
    for row in _extract_rows(snapshots_res):
        alert_id = row.get("alert_id")
        recorded_at = row.get("recorded_at")
        raw_prob = row.get("refind_probability")
        if not isinstance(alert_id, str) or not isinstance(recorded_at, str) or raw_prob is None:
            continue
        history_by_alert.setdefault(alert_id, []).append(
            ProbabilityPoint(
                recorded_at=recorded_at,
                refind_probability=float(raw_prob),
            )
        )

    states: dict[str, PreviousAlertState] = {}
    previously_active: set[str] = set()

    for row in _extract_rows(alerts_res):
        alert_id = row.get("alert_id")
        raw_prob = row.get("refind_probability")
        if not isinstance(alert_id, str) or raw_prob is None:
            continue

        if bool(row.get("is_active", 0)):
            previously_active.add(alert_id)

        headline = row.get("headline")
        cached_briefing: FieldBriefing | None = None
        briefing_prob: float | None = None
        has_fallback = False
        generated_at: str | None = None

        if isinstance(headline, str) and headline:
            is_fallback = bool(row.get("is_fallback", 0))
            generated_at = str(row.get("generated_at") or "")
            raw_b_prob = row.get("probability_at_generation")
            briefing_prob = float(raw_b_prob) if raw_b_prob is not None else float(raw_prob)
            has_fallback = is_fallback
            cached_briefing = FieldBriefing(
                headline=headline,
                odds_rationale=str(row.get("odds_rationale") or ""),
                weather_and_habitat_notes=str(row.get("weather_and_habitat_notes") or ""),
                field_considerations=str(row.get("field_considerations") or ""),
                generated_at=generated_at,
                is_fallback=is_fallback,
                model_name=str(row.get("model_name") or "deterministic-fallback"),
            )

        states[alert_id] = PreviousAlertState(
            refind_probability=float(raw_prob),
            briefing_probability=briefing_prob,
            has_fallback_briefing=has_fallback,
            briefing_generated_at=generated_at,
            probability_history=tuple(history_by_alert.get(alert_id, ())),
            cached_briefing=cached_briefing,
        )

    return (states, frozenset(previously_active))


async def persist_pipeline_state(
    db: Any,
    *,
    active_alerts: Sequence[BoardAlert],
    updated_briefing_ids: frozenset[str] | set[str],
    previously_active_ids: frozenset[str] | set[str],
    now_iso: str,
    retention_days: int = SNAPSHOT_RETENTION_DAYS,
) -> int:
    """Persist alert upserts, snapshots, briefings, and pruning in one D1 batch() call."""
    if db is None:
        return 0

    now_dt = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=UTC)
    stale_cutoff = (now_dt - timedelta(hours=ALERT_STALE_HOURS)).isoformat(timespec="seconds")
    prune_cutoff = (now_dt - timedelta(days=retention_days)).isoformat(timespec="seconds")

    # Always pass a Python list (not tuple) to db.batch() for Pyodide RPC compatibility.
    statements: list[Any] = []
    active_ids: set[str] = set()

    for alert in active_alerts:
        active_ids.add(alert.alert_id)
        factors_json = json.dumps([factor.to_dict() for factor in alert.scoring_factors])
        weather_json = json.dumps(alert.weather.to_dict()) if alert.weather is not None else None

        statements.append(
            db.prepare(_UPSERT_ALERT_SQL).bind(
                alert.alert_id,
                alert.species_code,
                alert.common_name,
                alert.scientific_name,
                alert.hotspot_id,
                alert.hotspot_name,
                alert.ontario_region,
                float(alert.lat),
                float(alert.lng),
                alert.last_seen_at,
                int(alert.confirmation_count),
                float(alert.refind_probability),
                alert.trend_direction,
                now_iso,
                now_iso,
                alert.county_name,
                alert.first_seen_at,
                int(alert.observer_count),
                1 if alert.is_private_location else 0,
                alert.rarity_tier,
                factors_json,
                weather_json,
                alert.taxon_group,
                alert.data_source,
                1 if alert.is_threatened else 0,
                alert.photo_url,
                alert.photo_attribution,
                alert.external_url,
            )
        )

        statements.append(
            db.prepare(_INSERT_SNAPSHOT_SQL).bind(
                alert.alert_id,
                now_iso,
                float(alert.refind_probability),
                int(alert.confirmation_count),
            )
        )

        if alert.alert_id in updated_briefing_ids and alert.briefing is not None:
            statements.append(
                db.prepare(_UPSERT_BRIEFING_SQL).bind(
                    alert.alert_id,
                    alert.briefing.headline,
                    alert.briefing.odds_rationale,
                    alert.briefing.weather_and_habitat_notes,
                    alert.briefing.field_considerations,
                    float(alert.refind_probability),
                    alert.briefing.model_name,
                    alert.briefing.generated_at,
                    1 if alert.briefing.is_fallback else 0,
                )
            )

    statements.append(db.prepare(_DEACTIVATE_STALE_ALERTS_SQL).bind(now_iso, now_iso, stale_cutoff))

    for dropped_id in sorted(set(previously_active_ids) - active_ids):
        statements.append(
            db.prepare(_DEACTIVATE_ALERT_BY_ID_SQL).bind(now_iso, now_iso, dropped_id)
        )

    statements.append(db.prepare(_PRUNE_OLD_SNAPSHOTS_SQL).bind(prune_cutoff))

    if statements:
        await db.batch(statements)

    return len(statements)
