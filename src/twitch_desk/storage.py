"""D1 SQLite storage adapter for normalized alerts, probability history, and briefings."""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from twitch_desk.config import (
    ALERT_STALE_HOURS,
    MAX_PROBABILITY_HISTORY_POINTS,
    ONTARIO_REGIONS,
    SNAPSHOT_RETENTION_DAYS,
    TAXON_GROUPS,
)
from twitch_desk.models import (
    BoardAlert,
    FieldBriefing,
    NormalizedObservation,
    ProbabilityPoint,
)
from twitch_desk.scoring import PreviousAlertState

# Estimated D1 rows written per statement, used to track the Workers Free 100K/day budget.
# An upsert or snapshot insert writes the table row plus one index row; updates and
# deletes are counted once each because their affected row counts are not known up front.
_ROWS_PER_ALERT_UPSERT = 2
_ROWS_PER_SNAPSHOT_INSERT = 2
_ROWS_PER_OTHER_STATEMENT = 1

AlertFingerprint = tuple[float, str, str, int, int, str, str | None, str, bool]

_LOAD_ALERTS_AND_BRIEFINGS_SQL = """
SELECT
    s.alert_id,
    s.refind_probability,
    s.is_active,
    s.species_code,
    s.common_name,
    s.scientific_name,
    s.hotspot_id,
    s.hotspot_name,
    s.county_name,
    s.ontario_region,
    s.lat,
    s.lng,
    s.is_private_location,
    s.first_seen_at,
    s.last_seen_at,
    s.confirmation_count,
    s.observer_count,
    s.trend_direction,
    s.rarity_tier,
    s.taxon_group,
    s.data_source,
    s.is_threatened,
    s.is_reviewed_valid,
    s.global_obs_count,
    s.photo_url,
    s.photo_attribution,
    s.external_url,
    b.headline,
    b.odds_rationale,
    b.weather_and_habitat_notes,
    b.field_considerations,
    b.probability_at_generation,
    b.model_name,
    b.generated_at,
    b.is_fallback,
    (
        SELECT MIN(q.recorded_at)
        FROM probability_snapshots AS q
        WHERE q.alert_id = s.alert_id
    ) AS on_board_since
FROM sightings_alerts AS s
LEFT JOIN ai_briefings AS b
    ON b.alert_id = s.alert_id
WHERE s.is_active = 1 OR s.last_seen_at >= ?
""".strip()

# Reads at most ``?`` recent points per alert, and only for the alerts the previous-state
# load returns (same WHERE as the alerts query). Each alert's points come from a LIMIT
# walk of idx_probability_snapshots_alert_time, so D1 rows read scale with the number of
# loaded alerts instead of the whole probability_snapshots table. There is no outer
# ORDER BY (it would add a temp B-tree read per row); points are sorted in Python. The
# inner ORDER BY matches the index exactly so SQLite stops after the limit; a pipeline
# run writes at most one snapshot per alert, so recorded_at needs no id tie-break.
_LOAD_RECENT_SNAPSHOTS_SQL = """
SELECT p.alert_id, p.recorded_at, p.refind_probability
FROM sightings_alerts AS s
JOIN probability_snapshots AS p
    ON p.id IN (
        SELECT q.id
        FROM probability_snapshots AS q
        WHERE q.alert_id = s.alert_id
        ORDER BY q.recorded_at DESC
        LIMIT ?
    )
WHERE s.is_active = 1 OR s.last_seen_at >= ?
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
    is_reviewed_valid,
    global_obs_count,
    is_active
)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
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
    is_reviewed_valid = excluded.is_reviewed_valid,
    global_obs_count = excluded.global_obs_count,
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

# Long-inactive alerts are deleted (children first, since D1 enforces foreign keys) so
# the per-run previous-state load and table size stay bounded as iNat adds alerts daily.
_PRUNE_INACTIVE_ALERT_SNAPSHOTS_SQL = """
DELETE FROM probability_snapshots
WHERE alert_id IN (
    SELECT alert_id FROM sightings_alerts WHERE is_active = 0 AND last_seen_at < ?
)
""".strip()

_PRUNE_INACTIVE_ALERT_BRIEFINGS_SQL = """
DELETE FROM ai_briefings
WHERE alert_id IN (
    SELECT alert_id FROM sightings_alerts WHERE is_active = 0 AND last_seen_at < ?
)
""".strip()

_PRUNE_INACTIVE_ALERTS_SQL = """
DELETE FROM sightings_alerts
WHERE is_active = 0 AND last_seen_at < ?
""".strip()


@dataclass(frozen=True, slots=True)
class PreviousRunState:
    """D1 state loaded at the start of a cron run."""

    states: dict[str, PreviousAlertState]
    previously_active_ids: frozenset[str]
    carry_forward: tuple[NormalizedObservation, ...] = ()
    fingerprints: dict[str, AlertFingerprint] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PersistResult:
    """Statements sent in the D1 batch and an estimate of the rows they write."""

    statements: int
    estimated_rows_written: int


def _alert_fingerprint(alert: BoardAlert) -> AlertFingerprint:
    return (
        float(alert.refind_probability),
        alert.trend_direction,
        alert.last_seen_at,
        int(alert.confirmation_count),
        int(alert.observer_count),
        alert.data_source,
        alert.photo_url,
        alert.rarity_tier,
        bool(alert.is_threatened),
    )


def _row_fingerprint(row: Mapping[str, Any]) -> AlertFingerprint | None:
    try:
        photo_url = row.get("photo_url")
        return (
            float(row["refind_probability"]),
            str(row.get("trend_direction") or ""),
            str(row.get("last_seen_at") or ""),
            int(row.get("confirmation_count") or 0),
            int(row.get("observer_count") or 0),
            str(row.get("data_source") or ""),
            photo_url if isinstance(photo_url, str) else None,
            str(row.get("rarity_tier") or ""),
            bool(row.get("is_threatened", 0)),
        )
    except KeyError, TypeError, ValueError:
        return None


def _optional_str(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _row_to_inat_observation(row: Mapping[str, Any]) -> NormalizedObservation | None:
    """Rebuild a stored iNat-only alert as a NormalizedObservation, or None if invalid."""
    taxon_group = row.get("taxon_group")
    region = row.get("ontario_region")
    last_seen_at = row.get("last_seen_at")
    if taxon_group not in TAXON_GROUPS or region not in ONTARIO_REGIONS:
        return None
    if not isinstance(last_seen_at, str) or not last_seen_at:
        return None
    try:
        raw_global = row.get("global_obs_count")
        return NormalizedObservation(
            alert_id=str(row["alert_id"]),
            species_code=str(row["species_code"]),
            common_name=str(row["common_name"]),
            scientific_name=str(row["scientific_name"]),
            hotspot_id=_optional_str(row.get("hotspot_id")),
            hotspot_name=str(row["hotspot_name"]),
            county_name=str(row.get("county_name") or ""),
            ontario_region=region,
            lat=float(row["lat"]),
            lng=float(row["lng"]),
            is_private_location=bool(row.get("is_private_location", 0)),
            first_seen_at=_optional_str(row.get("first_seen_at")) or last_seen_at,
            last_seen_at=last_seen_at,
            confirmation_count=max(1, int(row.get("confirmation_count") or 1)),
            observer_count=max(1, int(row.get("observer_count") or 1)),
            is_reviewed_valid=bool(row.get("is_reviewed_valid", 0)),
            taxon_group=taxon_group,
            data_source="inaturalist",
            is_threatened=bool(row.get("is_threatened", 0)),
            photo_url=_optional_str(row.get("photo_url")),
            photo_attribution=_optional_str(row.get("photo_attribution")),
            external_url=_optional_str(row.get("external_url")),
            global_obs_count=int(raw_global) if raw_global is not None else None,
        )
    except KeyError, TypeError, ValueError:
        return None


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
    now_iso: str | None = None,
    history_limit: int = MAX_PROBABILITY_HISTORY_POINTS,
) -> PreviousRunState:
    """Load prior alert state, cached briefings, and recent probability history in <= 2 reads.

    Only active alerts and alerts seen within ``ALERT_STALE_HOURS`` of ``now_iso`` are read,
    so D1 rows read stay bounded. Active iNat-only alerts are also returned as
    ``carry_forward`` observations, and every loaded row gets a fingerprint so unchanged
    alerts can skip their writes.
    """
    if db is None:
        return PreviousRunState(states={}, previously_active_ids=frozenset())

    if now_iso is None:
        recent_cutoff = ""
    else:
        now_dt = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
        if now_dt.tzinfo is None:
            now_dt = now_dt.replace(tzinfo=UTC)
        recent_cutoff = (now_dt - timedelta(hours=ALERT_STALE_HOURS)).isoformat(timespec="seconds")

    alerts_res = await db.prepare(_LOAD_ALERTS_AND_BRIEFINGS_SQL).bind(recent_cutoff).all()
    snapshots_res = (
        await db.prepare(_LOAD_RECENT_SNAPSHOTS_SQL).bind(history_limit, recent_cutoff).all()
    )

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

    for points in history_by_alert.values():
        points.sort(key=lambda point: point.recorded_at)

    states: dict[str, PreviousAlertState] = {}
    previously_active: set[str] = set()
    carry_forward: list[NormalizedObservation] = []
    fingerprints: dict[str, AlertFingerprint] = {}

    for row in _extract_rows(alerts_res):
        alert_id = row.get("alert_id")
        raw_prob = row.get("refind_probability")
        if not isinstance(alert_id, str) or raw_prob is None:
            continue

        if bool(row.get("is_active", 0)):
            previously_active.add(alert_id)
            if row.get("data_source") == "inaturalist":
                carried = _row_to_inat_observation(row)
                if carried is not None:
                    carry_forward.append(carried)

        fingerprint = _row_fingerprint(row)
        if fingerprint is not None:
            fingerprints[alert_id] = fingerprint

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
            on_board_since=_optional_str(row.get("on_board_since")),
        )

    return PreviousRunState(
        states=states,
        previously_active_ids=frozenset(previously_active),
        carry_forward=tuple(carry_forward),
        fingerprints=fingerprints,
    )


async def persist_pipeline_state(
    db: Any,
    *,
    active_alerts: Sequence[BoardAlert],
    updated_briefing_ids: frozenset[str] | set[str],
    previously_active_ids: frozenset[str] | set[str],
    now_iso: str,
    retention_days: int = SNAPSHOT_RETENTION_DAYS,
    fingerprints: Mapping[str, AlertFingerprint] | None = None,
) -> PersistResult:
    """Persist alert upserts, snapshots, briefings, and pruning in one D1 batch() call.

    An alert that was already active with an identical fingerprint (probability, trend,
    sighting counts, source, photo, tier) and no new briefing is not rewritten, and a
    probability snapshot is only recorded when the probability changed. This keeps the cron
    inside the Workers Free D1 rows-written budget.
    """
    if db is None:
        return PersistResult(statements=0, estimated_rows_written=0)

    stored = fingerprints or {}

    now_dt = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=UTC)
    stale_cutoff = (now_dt - timedelta(hours=ALERT_STALE_HOURS)).isoformat(timespec="seconds")
    prune_cutoff = (now_dt - timedelta(days=retention_days)).isoformat(timespec="seconds")

    # Always pass a Python list (not tuple) to db.batch() for Pyodide RPC compatibility.
    statements: list[Any] = []
    active_ids: set[str] = set()

    estimated_rows = 0

    for alert in active_alerts:
        active_ids.add(alert.alert_id)
        was_active = alert.alert_id in previously_active_ids
        previous_fingerprint = stored.get(alert.alert_id) if was_active else None
        has_new_briefing = alert.alert_id in updated_briefing_ids and alert.briefing is not None
        if previous_fingerprint == _alert_fingerprint(alert) and not has_new_briefing:
            continue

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
                1 if alert.is_reviewed_valid else 0,
                alert.global_obs_count,
            )
        )
        estimated_rows += _ROWS_PER_ALERT_UPSERT

        probability_changed = previous_fingerprint is None or previous_fingerprint[0] != float(
            alert.refind_probability
        )
        if probability_changed:
            statements.append(
                db.prepare(_INSERT_SNAPSHOT_SQL).bind(
                    alert.alert_id,
                    now_iso,
                    float(alert.refind_probability),
                    int(alert.confirmation_count),
                )
            )
            estimated_rows += _ROWS_PER_SNAPSHOT_INSERT

        if has_new_briefing and alert.briefing is not None:
            estimated_rows += _ROWS_PER_OTHER_STATEMENT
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

    maintenance: list[Any] = [
        db.prepare(_DEACTIVATE_STALE_ALERTS_SQL).bind(now_iso, now_iso, stale_cutoff)
    ]
    maintenance.extend(
        db.prepare(_DEACTIVATE_ALERT_BY_ID_SQL).bind(now_iso, now_iso, dropped_id)
        for dropped_id in sorted(set(previously_active_ids) - active_ids)
    )
    maintenance.append(db.prepare(_PRUNE_OLD_SNAPSHOTS_SQL).bind(prune_cutoff))
    maintenance.append(db.prepare(_PRUNE_INACTIVE_ALERT_SNAPSHOTS_SQL).bind(prune_cutoff))
    maintenance.append(db.prepare(_PRUNE_INACTIVE_ALERT_BRIEFINGS_SQL).bind(prune_cutoff))
    maintenance.append(db.prepare(_PRUNE_INACTIVE_ALERTS_SQL).bind(prune_cutoff))
    statements.extend(maintenance)
    estimated_rows += _ROWS_PER_OTHER_STATEMENT * len(maintenance)

    await db.batch(statements)

    return PersistResult(statements=len(statements), estimated_rows_written=estimated_rows)
