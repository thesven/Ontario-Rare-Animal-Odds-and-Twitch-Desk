"""Deterministic refind probability scoring, rarity tiers, and briefing event gating."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from twitch_desk.board import probability_to_american_odds
from twitch_desk.config import (
    ALERT_STALE_HOURS,
    BASE_REFIND_PRIOR,
    DEFAULT_PROBABILITY_SHIFT_THRESHOLD,
    FALLBACK_RETRY_HOURS,
    MAX_PROBABILITY_HISTORY_POINTS,
    MAX_REFIND_PROBABILITY,
    MIN_REFIND_PROBABILITY,
    TREND_DELTA_THRESHOLD,
)
from twitch_desk.models import (
    BoardAlert,
    FieldBriefing,
    NormalizedObservation,
    ProbabilityPoint,
    RarityTier,
    ScoringFactor,
    TaxonGroup,
    TrendDirection,
    WeatherContext,
)

IRRUPTIVE_SPECIES_CODES: frozenset[str] = frozenset(
    {
        "snwowl1",  # Snowy Owl
        "grgowl",  # Great Gray Owl
        "nohowl",  # Northern Hawk Owl
        "borowl",  # Boreal Owl
        "bohwax",  # Bohemian Waxwing
        "pingro",  # Pine Grosbeak
        "evegro",  # Evening Grosbeak
        "redcro",  # Red Crossbill
        "wwcros",  # White-winged Crossbill
        "comred",  # Common Redpoll
        "hoared",  # Hoary Redpoll
        "attwoo1",  # American Three-toed Woodpecker
        "bkbwoo",  # Black-backed Woodpecker
    }
)

MEGA_SPECIES_CODES: frozenset[str] = frozenset(
    {
        "varthr",  # Varied Thrush
        "towsol",  # Townsend's Solitaire
        "gyrfal",  # Gyrfalcon
        "ivogul",  # Ivory Gull
        "rosgul",  # Ross's Gull
        "slbgul",  # Slaty-backed Gull
        "smew",  # Smew
        "tufduc",  # Tufted Duck
        "garwar1",  # Garganey
        "fiewar",  # Fieldfare
        "redwin",  # Redwing
        "brambl",  # Brambling
        "verfly",  # Vermilion Flycatcher
        "fotfly",  # Fork-tailed Flycatcher
        "westan",  # Western Tanager
        "paibun",  # Painted Bunting
        "lazbun",  # Lazuli Bunting
        "gcrfin",  # Gray-crowned Rosy-Finch
        "ancmur",  # Ancient Murrelet
    }
)


@dataclass(frozen=True, slots=True)
class PreviousAlertState:
    """Stored D1 alert state used to calculate line movement and briefing gates."""

    refind_probability: float
    briefing_probability: float | None = None
    has_fallback_briefing: bool = False
    briefing_generated_at: str | None = None
    probability_history: tuple[ProbabilityPoint, ...] = ()
    cached_briefing: FieldBriefing | None = None


@dataclass(frozen=True, slots=True)
class ScoredAlertResult:
    """Outcome of scoring one normalized observation against current time and history."""

    is_active: bool
    alert: BoardAlert | None
    needs_briefing: bool
    hours_since_last_seen: float
    unclamped_probability: float


def _parse_utc_timestamp(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Timestamp string must not be empty")
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
    else:
        raise TypeError(f"Expected datetime or ISO string, got {type(value).__name__}")

    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def classify_rarity_tier(observation: NormalizedObservation) -> RarityTier:
    """Classify an Ontario alert into irruptive, mega, or notable rarity tiers."""
    code = observation.species_code.strip().lower()
    if code in IRRUPTIVE_SPECIES_CODES:
        return "irruptive"
    if (
        observation.is_threatened
        # Confirmation volume signals rarity only for eBird notable-list alerts; iNat
        # ingests every photo-backed sighting, so 5 photos of a common species is not MEGA.
        or (observation.confirmation_count >= 5 and observation.data_source != "inaturalist")
        or (
            code in MEGA_SPECIES_CODES
            and (observation.is_reviewed_valid or observation.confirmation_count >= 2)
        )
        or (
            observation.global_obs_count is not None
            and observation.global_obs_count <= 2_500
            and observation.is_reviewed_valid
        )
    ):
        return "mega"
    return "notable"


def compute_trend(
    new_probability: float,
    previous: PreviousAlertState | None,
) -> tuple[TrendDirection, float]:
    """Return trend direction and signed probability delta compared to prior state."""
    if previous is None:
        return ("new", 0.0)

    delta = round(new_probability - previous.refind_probability, 4)
    if round(delta, 6) >= TREND_DELTA_THRESHOLD:
        return ("rising", delta)
    if round(delta, 6) <= -TREND_DELTA_THRESHOLD:
        return ("fading", delta)
    return ("steady", delta)


def should_generate_briefing(
    new_probability: float,
    previous: PreviousAlertState | None,
    *,
    now_utc: datetime | str,
    shift_threshold: float = DEFAULT_PROBABILITY_SHIFT_THRESHOLD,
    fallback_retry_hours: float = FALLBACK_RETRY_HOURS,
) -> bool:
    """Return True when an alert is new, moved past threshold, or needs fallback retry."""
    if previous is None or previous.briefing_probability is None:
        return True

    # Round to avoid IEEE-754 representation misses right on the 0.15 threshold.
    if round(abs(new_probability - previous.briefing_probability), 6) >= shift_threshold:
        return True

    if previous.has_fallback_briefing:
        if not previous.briefing_generated_at:
            return True
        now_dt = _parse_utc_timestamp(now_utc)
        generated_dt = _parse_utc_timestamp(previous.briefing_generated_at)
        elapsed_hours = (now_dt - generated_dt).total_seconds() / 3600.0
        if elapsed_hours >= fallback_retry_hours:
            return True

    return False


def _recency_factor(hours_since_last_seen: float) -> ScoringFactor:
    if hours_since_last_seen < 1.0:
        minutes = max(1, round(hours_since_last_seen * 60))
        label = f"Seen {minutes}m ago"
    else:
        label = f"Seen {hours_since_last_seen:.1f}h ago"

    if hours_since_last_seen <= 2.0:
        impact = 0.30
    elif hours_since_last_seen <= 6.0:
        impact = 0.22
    elif hours_since_last_seen <= 18.0:
        impact = 0.12
    elif hours_since_last_seen <= 36.0:
        impact = 0.02
    else:
        impact = -0.12
    return ScoringFactor(label=label, impact=impact)


def _confirmation_factor(confirmation_count: int, observer_count: int) -> ScoringFactor | None:
    impact = round(
        min(0.22, (confirmation_count - 1) * 0.06 + max(0, observer_count - 1) * 0.03),
        4,
    )
    if impact <= 0.0:
        return None
    checklist_noun = "checklist" if confirmation_count == 1 else "checklists"
    observer_noun = "observer" if observer_count == 1 else "observers"
    return ScoringFactor(
        label=f"{confirmation_count} {checklist_noun} ({observer_count} {observer_noun})",
        impact=impact,
    )


def _persistence_factor(first_seen_dt: datetime, last_seen_dt: datetime) -> ScoringFactor | None:
    span_hours = max(0.0, (last_seen_dt - first_seen_dt).total_seconds() / 3600.0)
    if span_hours >= 24.0:
        return ScoringFactor(label="Multi-day stayer", impact=0.10)
    if span_hours >= 4.0:
        return ScoringFactor(label="Sticking today", impact=0.05)
    return None


def _verification_factor(observation: NormalizedObservation) -> ScoringFactor | None:
    if observation.data_source == "ebird+inat":
        return ScoringFactor(label="Dual-verified (eBird + iNat)", impact=0.06)
    if observation.data_source == "inaturalist":
        if observation.is_reviewed_valid:
            return ScoringFactor(label="Research-grade ID", impact=0.04)
        if observation.photo_url is not None:
            return ScoringFactor(label="Photo-documented (Needs ID)", impact=0.01)
    return None


def _location_factor(observation: NormalizedObservation) -> ScoringFactor:
    if observation.is_private_location:
        label = (
            "Obscured / restricted location"
            if observation.data_source == "inaturalist"
            else "Private property / restricted access"
        )
        return ScoringFactor(label=label, impact=-0.08)
    label = "Public hotspot" if observation.hotspot_id else "Open field location"
    return ScoringFactor(label=label, impact=0.06)


def _weather_factors(
    weather: WeatherContext | None,
    *,
    taxon_group: TaxonGroup = "birds",
) -> list[ScoringFactor]:
    if weather is None:
        return []

    factors: list[ScoringFactor] = []
    if taxon_group == "amphibians":
        if weather.temperature_c <= 0.0:
            factors.append(ScoringFactor(label="Sub-freezing dormancy", impact=-0.12))
        elif weather.temperature_c >= 5.0 and weather.precipitation_mm >= 0.3:
            factors.append(ScoringFactor(label="Damp amphibian activity", impact=0.06))
        if weather.wind_gusts_kmh >= 40.0:
            factors.append(
                ScoringFactor(
                    label=f"High gusts {round(weather.wind_gusts_kmh)} km/h",
                    impact=-0.05,
                )
            )
        return factors

    if taxon_group == "insects":
        if weather.temperature_c <= 0.0:
            factors.append(ScoringFactor(label="Below-freezing ectotherm penalty", impact=-0.10))
        elif (
            weather.temperature_c >= 12.0
            and weather.wind_speed_kmh <= 20.0
            and weather.precipitation_mm == 0.0
        ):
            factors.append(ScoringFactor(label="Warm flight conditions", impact=0.05))
        if weather.precipitation_mm >= 1.0:
            factors.append(
                ScoringFactor(
                    label=f"Rain suppressing flight ({weather.precipitation_mm:.1f} mm)",
                    impact=-0.06,
                )
            )
        return factors

    if weather.precipitation_mm >= 2.0:
        factors.append(
            ScoringFactor(
                label=f"Heavy precip ({weather.precipitation_mm:.1f} mm)",
                impact=-0.08,
            )
        )
    elif weather.precipitation_mm >= 0.3:
        factors.append(
            ScoringFactor(
                label=f"Light precip ({weather.precipitation_mm:.1f} mm)",
                impact=-0.03,
            )
        )

    if weather.wind_gusts_kmh >= 45.0:
        factors.append(
            ScoringFactor(
                label=f"High gusts {round(weather.wind_gusts_kmh)} km/h",
                impact=-0.08,
            )
        )
    elif weather.wind_gusts_kmh >= 30.0:
        factors.append(
            ScoringFactor(
                label=f"Gusts {round(weather.wind_gusts_kmh)} km/h",
                impact=-0.04,
            )
        )

    if weather.wind_speed_kmh <= 15.0 and weather.precipitation_mm == 0.0:
        factors.append(ScoringFactor(label="Calm conditions", impact=0.04))

    return factors


def _merge_probability_history(
    previous: PreviousAlertState | None,
    *,
    now_iso: str,
    probability: float,
    max_points: int = MAX_PROBABILITY_HISTORY_POINTS,
) -> tuple[ProbabilityPoint, ...]:
    history = list(previous.probability_history) if previous is not None else []
    new_point = ProbabilityPoint(recorded_at=now_iso, refind_probability=probability)
    if history and history[-1].recorded_at == now_iso:
        history[-1] = new_point
    else:
        history.append(new_point)
    history.sort(key=lambda point: point.recorded_at)
    return tuple(history[-max_points:])


def score_alert(
    observation: NormalizedObservation,
    *,
    now_utc: datetime | str,
    weather: WeatherContext | None = None,
    previous: PreviousAlertState | None = None,
    shift_threshold: float = DEFAULT_PROBABILITY_SHIFT_THRESHOLD,
) -> ScoredAlertResult:
    """Compute deterministic refind probability, odds, trend, and briefing gate for one alert."""
    now_dt = _parse_utc_timestamp(now_utc)
    now_iso = now_dt.isoformat(timespec="seconds")
    first_seen_dt = _parse_utc_timestamp(observation.first_seen_at)
    last_seen_dt = _parse_utc_timestamp(observation.last_seen_at)
    hours_since_last_seen = max(0.0, (now_dt - last_seen_dt).total_seconds() / 3600.0)

    if hours_since_last_seen > ALERT_STALE_HOURS:
        return ScoredAlertResult(
            is_active=False,
            alert=None,
            needs_briefing=False,
            hours_since_last_seen=round(hours_since_last_seen, 4),
            unclamped_probability=0.0,
        )

    factors: list[ScoringFactor] = [_recency_factor(hours_since_last_seen)]

    conf_factor = _confirmation_factor(observation.confirmation_count, observation.observer_count)
    if conf_factor is not None:
        factors.append(conf_factor)

    persist_factor = _persistence_factor(first_seen_dt, last_seen_dt)
    if persist_factor is not None:
        factors.append(persist_factor)

    factors.append(_location_factor(observation))
    verification_factor = _verification_factor(observation)
    if verification_factor is not None:
        factors.append(verification_factor)
    factors.extend(_weather_factors(weather, taxon_group=observation.taxon_group))

    unclamped_probability = round(BASE_REFIND_PRIOR + sum(factor.impact for factor in factors), 4)
    clamped_probability = round(
        min(max(unclamped_probability, MIN_REFIND_PROBABILITY), MAX_REFIND_PROBABILITY),
        4,
    )

    trend_direction, probability_delta = compute_trend(clamped_probability, previous)
    needs_briefing = should_generate_briefing(
        clamped_probability,
        previous,
        now_utc=now_dt,
        shift_threshold=shift_threshold,
    )

    cached_briefing = None if needs_briefing or previous is None else previous.cached_briefing

    alert = BoardAlert(
        alert_id=observation.alert_id,
        species_code=observation.species_code,
        common_name=observation.common_name,
        scientific_name=observation.scientific_name,
        hotspot_id=observation.hotspot_id,
        hotspot_name=observation.hotspot_name,
        county_name=observation.county_name,
        ontario_region=observation.ontario_region,
        lat=observation.lat,
        lng=observation.lng,
        is_private_location=observation.is_private_location,
        rarity_tier=classify_rarity_tier(observation),
        first_seen_at=observation.first_seen_at,
        last_seen_at=observation.last_seen_at,
        confirmation_count=observation.confirmation_count,
        observer_count=observation.observer_count,
        refind_probability=clamped_probability,
        implied_odds=probability_to_american_odds(clamped_probability),
        trend_direction=trend_direction,
        probability_delta=probability_delta,
        probability_history=_merge_probability_history(
            previous,
            now_iso=now_iso,
            probability=clamped_probability,
        ),
        scoring_factors=tuple(factors),
        weather=weather,
        briefing=cached_briefing,
        taxon_group=observation.taxon_group,
        data_source=observation.data_source,
        is_threatened=observation.is_threatened,
        photo_url=observation.photo_url,
        photo_attribution=observation.photo_attribution,
        external_url=observation.external_url,
        is_reviewed_valid=observation.is_reviewed_valid,
        global_obs_count=observation.global_obs_count,
    )

    return ScoredAlertResult(
        is_active=True,
        alert=alert,
        needs_briefing=needs_briefing,
        hours_since_last_seen=round(hours_since_last_seen, 4),
        unclamped_probability=unclamped_probability,
    )


def score_observations_batch(
    observations: Sequence[NormalizedObservation],
    *,
    now_utc: datetime | str,
    weather_by_alert: Mapping[str, WeatherContext] | None = None,
    previous_by_alert: Mapping[str, PreviousAlertState] | None = None,
    shift_threshold: float = DEFAULT_PROBABILITY_SHIFT_THRESHOLD,
) -> tuple[tuple[ScoredAlertResult, ...], tuple[BoardAlert, ...]]:
    """Score normalized observations and return ranked active BoardAlerts."""
    weather_map = weather_by_alert or {}
    previous_map = previous_by_alert or {}

    results: list[ScoredAlertResult] = []
    active_alerts: list[BoardAlert] = []
    for obs in observations:
        scored = score_alert(
            obs,
            now_utc=now_utc,
            weather=weather_map.get(obs.alert_id),
            previous=previous_map.get(obs.alert_id),
            shift_threshold=shift_threshold,
        )
        results.append(scored)
        if scored.is_active and scored.alert is not None:
            active_alerts.append(scored.alert)

    active_alerts.sort(
        key=lambda alert: (
            -alert.refind_probability,
            -alert.confirmation_count,
            alert.common_name,
            alert.alert_id,
        )
    )
    return (tuple(results), tuple(active_alerts))
