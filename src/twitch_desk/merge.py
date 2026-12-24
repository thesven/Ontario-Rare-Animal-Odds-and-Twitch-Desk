"""Cross-source deduplication and enrichment between eBird and iNaturalist sightings."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime

from twitch_desk.config import CROSS_SOURCE_MERGE_RADIUS_KM, MAX_INAT_ALERTS_PER_RUN
from twitch_desk.models import NormalizedObservation

_EARTH_RADIUS_KM = 6371.0088
_HYBRID_SIGN = "\u00d7"


def canonical_binomial(scientific_name: str) -> str:
    """Normalize a binomial or trinomial scientific name to lowercase genus + species.

    Hybrid names (``Anas platyrhynchos x rubripes``, written with ``x`` or the U+00D7
    sign) return an empty key so they never merge into either parent species.
    """
    parts = scientific_name.strip().lower().split()
    if len(parts) < 2 or any(part == "x" or _HYBRID_SIGN in part for part in parts):
        return ""
    return f"{parts[0]} {parts[1]}"


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    return 2.0 * _EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def merge_wildlife_observations(
    ebird_observations: Sequence[NormalizedObservation],
    inat_observations: Sequence[NormalizedObservation],
    *,
    radius_km: float = CROSS_SOURCE_MERGE_RADIUS_KM,
) -> tuple[tuple[NormalizedObservation, ...], int]:
    """Merge nearby open eBird and iNaturalist bird alerts while preserving all standalone taxa."""
    inat_list = list(inat_observations)
    consumed_inat_indices: set[int] = set()
    inat_birds_by_binomial: dict[str, list[int]] = {}

    for idx, obs in enumerate(inat_list):
        if obs.taxon_group != "birds" or obs.is_private_location:
            continue
        binomial = canonical_binomial(obs.scientific_name)
        if binomial:
            inat_birds_by_binomial.setdefault(binomial, []).append(idx)

    merged: list[NormalizedObservation] = []
    cross_merged_count = 0

    for eb in ebird_observations:
        matches: list[NormalizedObservation] = []
        if not eb.is_private_location and eb.taxon_group == "birds":
            binomial = canonical_binomial(eb.scientific_name)
            for idx in inat_birds_by_binomial.get(binomial, ()):
                if idx in consumed_inat_indices:
                    continue
                candidate = inat_list[idx]
                if haversine_km(eb.lat, eb.lng, candidate.lat, candidate.lng) <= radius_km:
                    consumed_inat_indices.add(idx)
                    matches.append(candidate)

        if not matches:
            merged.append(eb)
            continue

        cross_merged_count += 1
        all_group = [eb, *matches]
        first_seen_at = min(item.first_seen_at for item in all_group)
        last_seen_at = max(item.last_seen_at for item in all_group)
        confirmation_count = eb.confirmation_count + sum(m.confirmation_count for m in matches)
        observer_count = eb.observer_count + sum(m.observer_count for m in matches)
        is_reviewed_valid = eb.is_reviewed_valid or any(m.is_reviewed_valid for m in matches)
        is_threatened = eb.is_threatened or any(m.is_threatened for m in matches)
        # Only a research-grade iNat match counts as independent verification; Needs-ID
        # matches still contribute confirmations and photos but keep the eBird source label.
        research_grade_matches = [m for m in matches if m.is_reviewed_valid]
        is_dual_verified = bool(research_grade_matches)

        freshest_with_photo = max(
            (m for m in matches if m.photo_url is not None),
            key=lambda m: m.last_seen_at,
            default=None,
        )
        freshest_verified_match = max(
            research_grade_matches,
            key=lambda m: m.last_seen_at,
            default=None,
        )

        merged.append(
            NormalizedObservation(
                alert_id=eb.alert_id,
                species_code=eb.species_code,
                common_name=eb.common_name,
                scientific_name=eb.scientific_name,
                hotspot_id=eb.hotspot_id,
                hotspot_name=eb.hotspot_name,
                county_name=eb.county_name,
                ontario_region=eb.ontario_region,
                lat=eb.lat,
                lng=eb.lng,
                is_private_location=eb.is_private_location,
                first_seen_at=first_seen_at,
                last_seen_at=last_seen_at,
                confirmation_count=confirmation_count,
                observer_count=observer_count,
                is_reviewed_valid=is_reviewed_valid,
                how_many=eb.how_many,
                taxon_group="birds",
                data_source="ebird+inat" if is_dual_verified else "ebird",
                is_threatened=is_threatened,
                photo_url=(
                    freshest_with_photo.photo_url
                    if freshest_with_photo is not None
                    else eb.photo_url
                ),
                photo_attribution=(
                    freshest_with_photo.photo_attribution
                    if freshest_with_photo is not None
                    else eb.photo_attribution
                ),
                external_url=(
                    (freshest_verified_match.external_url or eb.external_url)
                    if freshest_verified_match is not None
                    else eb.external_url
                ),
                global_obs_count=max(matches, key=lambda m: m.last_seen_at).global_obs_count,
                report_times=tuple(
                    sorted({t for item in all_group for t in item.observed_times()})
                ),
            )
        )

    for idx, obs in enumerate(inat_list):
        if idx not in consumed_inat_indices:
            merged.append(obs)

    merged.sort(key=lambda obs: obs.alert_id)
    merged.sort(key=lambda obs: obs.last_seen_at, reverse=True)
    return (tuple(merged), cross_merged_count)


def union_inat_carry_forward(
    fresh: Sequence[NormalizedObservation],
    carried: Sequence[NormalizedObservation],
) -> tuple[NormalizedObservation, ...]:
    """Combine this run's iNat alerts with still-active ones loaded from D1.

    The iNat feed returns only the newest page per taxon, so an alert missing from it is
    not gone. Carried alerts absent from the fresh feed are kept as-is (the recency filter
    retires them after ``ALERT_STALE_HOURS``). On an ``alert_id`` collision the fresh
    record wins, widened to the earliest ``first_seen_at``; counts take the maximum, which
    never double-counts observations seen in both runs.
    """
    fresh_by_id = {obs.alert_id: obs for obs in fresh}
    combined: list[NormalizedObservation] = []
    carried_ids: set[str] = set()

    for old in carried:
        carried_ids.add(old.alert_id)
        new = fresh_by_id.get(old.alert_id)
        if new is None:
            combined.append(old)
            continue
        combined.append(
            replace(
                new,
                first_seen_at=min(new.first_seen_at, old.first_seen_at),
                last_seen_at=max(new.last_seen_at, old.last_seen_at),
                confirmation_count=max(new.confirmation_count, old.confirmation_count),
                observer_count=max(new.observer_count, old.observer_count),
                is_reviewed_valid=new.is_reviewed_valid or old.is_reviewed_valid,
                is_threatened=new.is_threatened or old.is_threatened,
                report_times=tuple(sorted({*new.observed_times(), *old.observed_times()})),
            )
        )

    combined.extend(obs for obs in fresh if obs.alert_id not in carried_ids)
    combined.sort(key=lambda obs: obs.alert_id)
    combined.sort(key=lambda obs: obs.last_seen_at, reverse=True)
    return tuple(combined)


def _inat_priority_key(
    obs: NormalizedObservation,
) -> tuple[bool, bool, int, bool, float, int, str]:
    last_seen = datetime.fromisoformat(obs.last_seen_at.replace("Z", "+00:00"))
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=UTC)
    return (
        not obs.is_threatened,
        obs.global_obs_count is None,
        obs.global_obs_count if obs.global_obs_count is not None else 0,
        not obs.is_reviewed_valid,
        -last_seen.timestamp(),
        -obs.confirmation_count,
        obs.alert_id,
    )


def select_inat_candidates(
    observations: Sequence[NormalizedObservation],
    *,
    limit: int = MAX_INAT_ALERTS_PER_RUN,
) -> tuple[tuple[NormalizedObservation, ...], int]:
    """Keep every eBird-backed alert plus the top ``limit`` iNat-only alerts.

    iNat-only alerts rank by threatened status, global rarity (fewer worldwide
    observations first, unknown last), research grade, recency, then confirmations, with
    ``alert_id`` as a deterministic tie-break so the kept set does not churn between runs.
    Returns the kept observations in their input order and how many iNat alerts were cut.
    """
    inat_only = [obs for obs in observations if obs.data_source == "inaturalist"]
    if len(inat_only) <= limit:
        return (tuple(observations), 0)

    kept_inat_ids = {
        obs.alert_id for obs in sorted(inat_only, key=_inat_priority_key)[: max(0, limit)]
    }
    kept = tuple(
        obs
        for obs in observations
        if obs.data_source != "inaturalist" or obs.alert_id in kept_inat_ids
    )
    return (kept, len(inat_only) - len(kept_inat_ids))
