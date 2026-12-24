"""Scheduled CA-ON ingestion, scoring, briefing enrichment, D1 persistence, and KV publish."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from twitch_desk.briefing import (
    PostJsonCallable,
    build_fallback_briefing,
    enrich_alerts_with_briefings,
)
from twitch_desk.config import (
    ALERT_STALE_HOURS,
    BOARD_SNAPSHOT_KV_KEY,
    CROSS_SOURCE_MERGE_RADIUS_KM,
    DEFAULT_PROBABILITY_SHIFT_THRESHOLD,
    EBIRD_NOTABLE_URL,
    INAT_OBSERVATIONS_URL,
    MAX_BRIEFINGS_PER_RUN,
    MAX_INAT_ALERTS_PER_RUN,
    OPEN_METEO_FORECAST_URL,
    OPENAI_MODEL,
    OPENAI_RESPONSES_URL,
    OPENAI_TIMEOUT_SECONDS,
    REGION_CODE,
    SHAREABLE_BOARD_KV_KEY,
    SNAPSHOT_RETENTION_DAYS,
    WEATHER_MAX_GRID_CELLS,
)
from twitch_desk.ebird import (
    FetchJsonCallable,
    fetch_ontario_notable_observations,
    normalize_ebird_observations,
)
from twitch_desk.grades import record_odds_grades
from twitch_desk.inaturalist import (
    InaturalistIngestResult,
    fetch_ontario_inaturalist_observations,
)
from twitch_desk.merge import (
    merge_wildlife_observations,
    select_inat_candidates,
    union_inat_carry_forward,
)
from twitch_desk.models import BoardAlert, BoardSnapshot, NormalizedObservation, WeatherContext
from twitch_desk.scoring import score_observations_batch
from twitch_desk.shareable import shareable_board_json
from twitch_desk.storage import load_previous_alert_states, persist_pipeline_state
from twitch_desk.weather import fetch_weather_for_observations

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PipelineRunResult:
    """Telemetry and published BoardSnapshot produced by one scheduled ingestion run."""

    fetched_raw: int
    skipped_malformed: int
    active_alerts: int
    openai_calls: int
    fallback_briefings: int
    cached_briefings: int
    d1_statements: int
    duration_ms: int
    snapshot: BoardSnapshot
    inat_fetched_raw: int = 0
    cross_merged: int = 0
    inat_carried_forward: int = 0
    inat_capped: int = 0
    estimated_rows_written: int = 0
    grades_error: str | None = None


def _normalize_now_utc(now_utc: datetime | None) -> datetime:
    if now_utc is None:
        return datetime.now(UTC)
    if now_utc.tzinfo is None:
        return now_utc.replace(tzinfo=UTC)
    return now_utc.astimezone(UTC)


def _filter_recent_observations(
    observations: Sequence[NormalizedObservation],
    *,
    now_dt: datetime,
) -> list[NormalizedObservation]:
    cutoff = now_dt - timedelta(hours=ALERT_STALE_HOURS)
    recent: list[NormalizedObservation] = []
    for obs in observations:
        last_dt = datetime.fromisoformat(obs.last_seen_at.replace("Z", "+00:00"))
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=UTC)
        if last_dt >= cutoff:
            recent.append(obs)
    return recent


def _build_snapshot_message(active_count: int) -> str:
    if active_count == 0:
        return "No active wildlife or notable bird alerts in Ontario over the past 72h."
    noun = "alert" if active_count == 1 else "alerts"
    return f"{active_count} active wildlife & rare bird {noun} across Ontario."


async def _publish_shareable_board(board_kv: Any, snapshot: BoardSnapshot) -> None:
    # The website never reads this copy, so a failure here must not fail the run that has
    # already updated the live board.
    try:
        await board_kv.put(SHAREABLE_BOARD_KV_KEY, shareable_board_json(snapshot))
    except Exception as exc:
        logger.warning("Shareable board copy not published reason=%s", exc)


async def run_ingestion_pipeline(
    *,
    ebird_api_key: str,
    openai_api_key: str | None,
    db: Any,
    board_kv: Any,
    fetch_json: FetchJsonCallable,
    post_json: PostJsonCallable,
    now_utc: datetime | None = None,
    ebird_url: str = EBIRD_NOTABLE_URL,
    inat_url: str = INAT_OBSERVATIONS_URL,
    include_inaturalist: bool = True,
    inat_result_override: InaturalistIngestResult | None = None,
    merge_radius_km: float = CROSS_SOURCE_MERGE_RADIUS_KM,
    max_inat_alerts: int = MAX_INAT_ALERTS_PER_RUN,
    weather_url: str = OPEN_METEO_FORECAST_URL,
    openai_url: str = OPENAI_RESPONSES_URL,
    openai_model: str = OPENAI_MODEL,
    shift_threshold: float = DEFAULT_PROBABILITY_SHIFT_THRESHOLD,
    max_briefings_per_run: int = MAX_BRIEFINGS_PER_RUN,
    openai_timeout_seconds: float = OPENAI_TIMEOUT_SECONDS,
    weather_max_cells: int = WEATHER_MAX_GRID_CELLS,
    retention_days: int = SNAPSHOT_RETENTION_DAYS,
) -> PipelineRunResult:
    """Execute one full cron ingestion, scoring, AI briefing, D1 batch, and KV publish cycle."""
    started = time.monotonic()
    now_dt = _normalize_now_utc(now_utc)
    now_iso = now_dt.isoformat(timespec="seconds")

    previous_run = await load_previous_alert_states(db, now_iso=now_iso)

    if inat_result_override is not None:
        ingest_result = await fetch_ontario_notable_observations(
            ebird_api_key,
            fetch_json,
            url=ebird_url,
        )
        inat_result = inat_result_override
    elif include_inaturalist:
        ingest_result, inat_result = await asyncio.gather(
            fetch_ontario_notable_observations(
                ebird_api_key,
                fetch_json,
                url=ebird_url,
            ),
            fetch_ontario_inaturalist_observations(
                fetch_json,
                now_utc=now_dt,
                base_url=inat_url,
            ),
        )
    else:
        ingest_result = await fetch_ontario_notable_observations(
            ebird_api_key,
            fetch_json,
            url=ebird_url,
        )
        inat_result = InaturalistIngestResult(observations=(), raw_count=0, skipped_count=0)

    # The iNat feed only returns the newest page per taxon, so still-active iNat alerts
    # that fell off it are carried forward from D1 until they go stale.
    carried = previous_run.carry_forward if include_inaturalist else ()
    inat_observations = union_inat_carry_forward(inat_result.observations, carried)
    fresh_inat_ids = {obs.alert_id for obs in inat_result.observations}
    carried_forward_count = sum(1 for obs in carried if obs.alert_id not in fresh_inat_ids)

    merged_observations, cross_merged = merge_wildlife_observations(
        ingest_result.observations,
        inat_observations,
        radius_km=merge_radius_km,
    )
    recent_observations, inat_capped = select_inat_candidates(
        _filter_recent_observations(merged_observations, now_dt=now_dt),
        limit=max_inat_alerts,
    )

    weather_candidates = sorted(
        recent_observations,
        key=lambda obs: (
            not obs.is_threatened,
            obs.data_source != "ebird+inat",
            -obs.confirmation_count,
            obs.alert_id,
        ),
    )
    weather_by_alert = await fetch_weather_for_observations(
        weather_candidates,
        fetch_json,
        max_cells=weather_max_cells,
        base_url=weather_url,
    )

    scored_results, ranked_alerts = score_observations_batch(
        recent_observations,
        now_utc=now_dt,
        weather_by_alert=weather_by_alert,
        previous_by_alert=previous_run.states,
        shift_threshold=shift_threshold,
    )

    needs_briefing_ids = {
        result.alert.alert_id
        for result in scored_results
        if result.is_active and result.alert is not None and result.needs_briefing
    }

    briefing_result = await enrich_alerts_with_briefings(
        ranked_alerts,
        needs_briefing_ids=needs_briefing_ids,
        api_key=openai_api_key,
        post_json=post_json,
        generated_at=now_iso,
        model_name=openai_model,
        url=openai_url,
        timeout_seconds=openai_timeout_seconds,
        max_calls=max_briefings_per_run,
    )

    persist_result = await persist_pipeline_state(
        db,
        active_alerts=briefing_result.alerts,
        updated_briefing_ids=briefing_result.updated_alert_ids,
        previously_active_ids=previous_run.previously_active_ids,
        now_iso=now_iso,
        retention_days=retention_days,
        fingerprints=previous_run.fingerprints,
    )

    active_count = len(briefing_result.alerts)
    snapshot = BoardSnapshot(
        generated_at=now_iso,
        status="live" if active_count > 0 else "quiet",
        message=_build_snapshot_message(active_count),
        alerts=briefing_result.alerts,
        region=REGION_CODE,
    )

    if board_kv is not None:
        await board_kv.put(BOARD_SNAPSHOT_KV_KEY, snapshot.to_json())
        await _publish_shareable_board(board_kv, snapshot)

    # Grading is bookkeeping about past odds, so it runs last and never fails a published board.
    grades_error: str | None = None
    try:
        await record_odds_grades(db, merged_observations, now_utc=now_dt)
    except Exception as exc:
        grades_error = str(exc)

    duration_ms = max(0, round((time.monotonic() - started) * 1000))
    return PipelineRunResult(
        fetched_raw=ingest_result.raw_count,
        skipped_malformed=ingest_result.skipped_count + inat_result.skipped_count,
        active_alerts=active_count,
        openai_calls=briefing_result.openai_calls,
        fallback_briefings=briefing_result.fallback_briefings,
        cached_briefings=briefing_result.cached_briefings,
        d1_statements=persist_result.statements,
        duration_ms=duration_ms,
        snapshot=snapshot,
        inat_fetched_raw=inat_result.raw_count,
        cross_merged=cross_merged,
        inat_carried_forward=carried_forward_count,
        inat_capped=inat_capped,
        estimated_rows_written=persist_result.estimated_rows_written,
        grades_error=grades_error,
    )


def build_seed_board_snapshot(
    raw_ebird_records: Sequence[Mapping[str, Any]],
    *,
    now_utc: datetime | None = None,
    weather_by_alert: Mapping[str, WeatherContext] | None = None,
) -> BoardSnapshot:
    """Build a deterministic offline BoardSnapshot from fixture records for local dev."""
    now_dt = _normalize_now_utc(now_utc)
    now_iso = now_dt.isoformat(timespec="seconds")

    ingest_result = normalize_ebird_observations(raw_ebird_records)
    recent_observations = _filter_recent_observations(ingest_result.observations, now_dt=now_dt)
    _, ranked_alerts = score_observations_batch(
        recent_observations,
        now_utc=now_dt,
        weather_by_alert=weather_by_alert,
    )

    seeded_alerts: list[BoardAlert] = []
    for alert in ranked_alerts:
        fallback = build_fallback_briefing(alert, generated_at=now_iso)
        seeded_alerts.append(
            BoardAlert(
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
                is_private_location=alert.is_private_location,
                rarity_tier=alert.rarity_tier,
                first_seen_at=alert.first_seen_at,
                last_seen_at=alert.last_seen_at,
                confirmation_count=alert.confirmation_count,
                observer_count=alert.observer_count,
                refind_probability=alert.refind_probability,
                implied_odds=alert.implied_odds,
                trend_direction=alert.trend_direction,
                probability_delta=alert.probability_delta,
                probability_history=alert.probability_history,
                scoring_factors=alert.scoring_factors,
                weather=alert.weather,
                briefing=fallback,
                taxon_group=alert.taxon_group,
                data_source=alert.data_source,
                is_threatened=alert.is_threatened,
                photo_url=alert.photo_url,
                photo_attribution=alert.photo_attribution,
                external_url=alert.external_url,
                is_reviewed_valid=alert.is_reviewed_valid,
                global_obs_count=alert.global_obs_count,
            )
        )

    active_count = len(seeded_alerts)
    return BoardSnapshot(
        generated_at=now_iso,
        status="live" if active_count > 0 else "quiet",
        message=_build_snapshot_message(active_count),
        alerts=tuple(seeded_alerts),
        region=REGION_CODE,
    )
