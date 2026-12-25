"""Pure-Python domain data contracts for Ontario Rare Bird Odds & Twitch Desk."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from twitch_desk.config import (
    BOARD_SCHEMA_VERSION,
    ONTARIO_REGIONS,
    REGION_CODE,
    TAXON_GROUPS,
)

RarityTier = Literal["mega", "notable", "irruptive"]
HardToFindReason = Literal["owl", "stray", "winter_wanderer", "few_records"]
TrendDirection = Literal["new", "rising", "fading", "steady"]
BoardStatus = Literal["live", "quiet"]
TaxonGroup = Literal["birds", "mammals", "amphibians", "insects"]
DataSource = Literal["ebird", "inaturalist", "ebird+inat"]


def _validate_finite_float(value: float, name: str) -> None:
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite float, got {value!r}")


@dataclass(frozen=True, slots=True)
class ScoringFactor:
    """Transparent contribution to an alert's deterministic refind probability."""

    label: str
    impact: float

    def __post_init__(self) -> None:
        _validate_finite_float(self.impact, "impact")

    def to_dict(self) -> dict[str, Any]:
        """Serialize factor into the public board JSON representation."""
        return {
            "label": self.label,
            "impact": round(self.impact, 4),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> ScoringFactor:
        """Reconstruct a ScoringFactor from a JSON mapping."""
        return cls(
            label=str(data["label"]),
            impact=float(data["impact"]),
        )


@dataclass(frozen=True, slots=True)
class WeatherContext:
    """Current local weather telemetry attached to an Ontario sighting hotspot."""

    temperature_c: float
    wind_speed_kmh: float
    wind_gusts_kmh: float
    wind_cardinal: str
    precipitation_mm: float
    summary: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize weather telemetry into the public board JSON representation."""
        return {
            "temperature_c": self.temperature_c,
            "wind_speed_kmh": self.wind_speed_kmh,
            "wind_gusts_kmh": self.wind_gusts_kmh,
            "wind_cardinal": self.wind_cardinal,
            "precipitation_mm": self.precipitation_mm,
            "summary": self.summary,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> WeatherContext:
        """Reconstruct a WeatherContext from a JSON mapping."""
        return cls(
            temperature_c=float(data["temperature_c"]),
            wind_speed_kmh=float(data["wind_speed_kmh"]),
            wind_gusts_kmh=float(data["wind_gusts_kmh"]),
            wind_cardinal=str(data["wind_cardinal"]),
            precipitation_mm=float(data["precipitation_mm"]),
            summary=str(data["summary"]),
        )


@dataclass(frozen=True, slots=True)
class ProbabilityPoint:
    """Historical refind probability sample used for line-movement sparklines."""

    recorded_at: str
    refind_probability: float

    def __post_init__(self) -> None:
        _validate_finite_float(self.refind_probability, "refind_probability")
        if not 0.0 <= self.refind_probability <= 1.0:
            raise ValueError(
                f"refind_probability must be between 0.0 and 1.0, got {self.refind_probability!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        """Serialize probability point into the public board JSON representation."""
        return {
            "recorded_at": self.recorded_at,
            "refind_probability": round(self.refind_probability, 4),
        }


@dataclass(frozen=True, slots=True)
class FieldBriefing:
    """Structured Desk Analyst briefing cached in D1 and embedded in board snapshots."""

    headline: str
    odds_rationale: str
    weather_and_habitat_notes: str
    field_considerations: str
    generated_at: str
    is_fallback: bool = False
    model_name: str = "deterministic-fallback"

    def to_dict(self) -> dict[str, Any]:
        """Serialize briefing into the public board JSON representation."""
        return {
            "headline": self.headline,
            "odds_rationale": self.odds_rationale,
            "weather_and_habitat_notes": self.weather_and_habitat_notes,
            "field_considerations": self.field_considerations,
            "is_fallback": self.is_fallback,
            "generated_at": self.generated_at,
        }

    def to_storage_dict(self) -> dict[str, Any]:
        """Serialize briefing including internal model metadata for D1 persistence."""
        payload = self.to_dict()
        payload["model_name"] = self.model_name
        return payload


@dataclass(frozen=True, slots=True)
class NormalizedObservation:
    """Aggregated species-location alert normalized from eBird CA-ON observations."""

    alert_id: str
    species_code: str
    common_name: str
    scientific_name: str
    hotspot_id: str | None
    hotspot_name: str
    county_name: str
    ontario_region: str
    lat: float
    lng: float
    is_private_location: bool
    first_seen_at: str
    last_seen_at: str
    confirmation_count: int = 1
    observer_count: int = 1
    is_reviewed_valid: bool = False
    how_many: int | None = None
    taxon_group: TaxonGroup = "birds"
    data_source: DataSource = "ebird"
    is_threatened: bool = False
    photo_url: str | None = None
    photo_attribution: str | None = None
    external_url: str | None = None
    global_obs_count: int | None = None
    # Every distinct report time, oldest first. Used only to grade past odds.
    report_times: tuple[str, ...] = ()

    def observed_times(self) -> tuple[str, ...]:
        """Return every known report time, or the first and last when only those are stored."""
        return self.report_times or tuple(sorted({self.first_seen_at, self.last_seen_at}))

    def to_dict(self) -> dict[str, Any]:
        """Serialize normalized observation into a JSON-compatible dictionary."""
        return {
            "alert_id": self.alert_id,
            "species_code": self.species_code,
            "common_name": self.common_name,
            "scientific_name": self.scientific_name,
            "hotspot_id": self.hotspot_id,
            "hotspot_name": self.hotspot_name,
            "county_name": self.county_name,
            "ontario_region": self.ontario_region,
            "lat": self.lat,
            "lng": self.lng,
            "is_private_location": self.is_private_location,
            "first_seen_at": self.first_seen_at,
            "last_seen_at": self.last_seen_at,
            "confirmation_count": self.confirmation_count,
            "observer_count": self.observer_count,
            "is_reviewed_valid": self.is_reviewed_valid,
            "how_many": self.how_many,
            "taxon_group": self.taxon_group,
            "data_source": self.data_source,
            "is_threatened": self.is_threatened,
            "photo_url": self.photo_url,
            "photo_attribution": self.photo_attribution,
            "external_url": self.external_url,
            "global_obs_count": self.global_obs_count,
        }


@dataclass(frozen=True, slots=True)
class BoardAlert:
    """Scored, enriched Ontario rare bird alert rendered on the live odds board."""

    alert_id: str
    species_code: str
    common_name: str
    scientific_name: str
    hotspot_id: str | None
    hotspot_name: str
    county_name: str
    ontario_region: str
    lat: float
    lng: float
    is_private_location: bool
    rarity_tier: RarityTier
    first_seen_at: str
    last_seen_at: str
    confirmation_count: int
    observer_count: int
    refind_probability: float
    implied_odds: str
    trend_direction: TrendDirection
    probability_delta: float
    probability_history: tuple[ProbabilityPoint, ...] = ()
    scoring_factors: tuple[ScoringFactor, ...] = ()
    weather: WeatherContext | None = None
    briefing: FieldBriefing | None = None
    taxon_group: TaxonGroup = "birds"
    data_source: DataSource = "ebird"
    is_threatened: bool = False
    photo_url: str | None = None
    photo_attribution: str | None = None
    external_url: str | None = None
    # Why the animal counts as hard to find, or None. Worked out on every run, not stored.
    hard_to_find: HardToFindReason | None = None
    # When the desk first priced this sighting, if known. Not part of the public board JSON.
    on_board_since: str | None = None
    # Persisted to D1 so carried-forward iNat alerts can be rebuilt and ranked; not part
    # of the public board JSON.
    is_reviewed_valid: bool = False
    global_obs_count: int | None = None

    def __post_init__(self) -> None:
        _validate_finite_float(self.refind_probability, "refind_probability")
        if not 0.0 <= self.refind_probability <= 1.0:
            raise ValueError(
                f"refind_probability must be between 0.0 and 1.0, got {self.refind_probability!r}"
            )
        _validate_finite_float(self.probability_delta, "probability_delta")
        if self.ontario_region not in ONTARIO_REGIONS:
            raise ValueError(
                f"ontario_region must be one of {ONTARIO_REGIONS!r}, got {self.ontario_region!r}"
            )
        if self.taxon_group not in TAXON_GROUPS:
            raise ValueError(
                f"taxon_group must be one of {TAXON_GROUPS!r}, got {self.taxon_group!r}"
            )
        _validate_finite_float(self.lat, "lat")
        if not -90.0 <= self.lat <= 90.0:
            raise ValueError(f"lat must be between -90.0 and 90.0, got {self.lat!r}")
        _validate_finite_float(self.lng, "lng")
        if not -180.0 <= self.lng <= 180.0:
            raise ValueError(f"lng must be between -180.0 and 180.0, got {self.lng!r}")
        if self.confirmation_count < 1:
            raise ValueError(f"confirmation_count must be >= 1, got {self.confirmation_count!r}")
        if self.observer_count < 1:
            raise ValueError(f"observer_count must be >= 1, got {self.observer_count!r}")

    def to_dict(self) -> dict[str, Any]:
        """Serialize alert into the canonical BoardSnapshot alert schema."""
        return {
            "alert_id": self.alert_id,
            "species_code": self.species_code,
            "common_name": self.common_name,
            "scientific_name": self.scientific_name,
            "hotspot_id": self.hotspot_id,
            "hotspot_name": self.hotspot_name,
            "county_name": self.county_name,
            "ontario_region": self.ontario_region,
            "lat": self.lat,
            "lng": self.lng,
            "is_private_location": self.is_private_location,
            "rarity_tier": self.rarity_tier,
            "first_seen_at": self.first_seen_at,
            "last_seen_at": self.last_seen_at,
            "confirmation_count": self.confirmation_count,
            "observer_count": self.observer_count,
            "refind_probability": round(self.refind_probability, 4),
            "implied_odds": self.implied_odds,
            "trend_direction": self.trend_direction,
            "probability_delta": round(self.probability_delta, 4),
            "probability_history": [point.to_dict() for point in self.probability_history],
            "scoring_factors": [factor.to_dict() for factor in self.scoring_factors],
            "weather": self.weather.to_dict() if self.weather is not None else None,
            "briefing": self.briefing.to_dict() if self.briefing is not None else None,
            "taxon_group": self.taxon_group,
            "data_source": self.data_source,
            "is_threatened": self.is_threatened,
            "photo_url": self.photo_url,
            "photo_attribution": self.photo_attribution,
            "external_url": self.external_url,
            "hard_to_find": self.hard_to_find,
        }


@dataclass(frozen=True, slots=True)
class BoardSnapshot:
    """Top-level pre-computed board payload stored in BOARD_KV and served by /api/board."""

    generated_at: str
    status: BoardStatus
    message: str
    alerts: tuple[BoardAlert, ...] = ()
    region: str = REGION_CODE
    regions: tuple[str, ...] = ONTARIO_REGIONS
    taxon_groups: tuple[str, ...] = TAXON_GROUPS
    schema_version: int = BOARD_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        """Serialize board snapshot into the canonical JSON schema."""
        return {
            "schema_version": self.schema_version,
            "region": self.region,
            "generated_at": self.generated_at,
            "status": self.status,
            "message": self.message,
            "regions": list(self.regions),
            "taxon_groups": list(self.taxon_groups),
            "alerts": [alert.to_dict() for alert in self.alerts],
        }

    def to_json(self) -> str:
        """Serialize board snapshot into a JSON string for Workers KV storage."""
        return json.dumps(self.to_dict())
