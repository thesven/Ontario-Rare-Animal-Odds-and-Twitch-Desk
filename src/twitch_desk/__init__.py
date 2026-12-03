"""Domain package for Ontario Rare Bird Odds & Twitch Desk."""

from twitch_desk.board import build_empty_board_snapshot, probability_to_american_odds
from twitch_desk.config import (
    BOARD_SCHEMA_VERSION,
    BOARD_SNAPSHOT_KV_KEY,
    DEFAULT_PROBABILITY_SHIFT_THRESHOLD,
    ONTARIO_REGIONS,
    REGION_CODE,
)
from twitch_desk.models import (
    BoardAlert,
    BoardSnapshot,
    BoardStatus,
    FieldBriefing,
    NormalizedObservation,
    ProbabilityPoint,
    RarityTier,
    ScoringFactor,
    TrendDirection,
    WeatherContext,
)
from twitch_desk.regions import (
    ONTARIO_BOUNDS,
    REGION_BOUNDS,
    RegionBounds,
    classify_ontario_region,
    classify_region_by_coords,
    resolve_county_name,
)

__all__ = [
    "BOARD_SCHEMA_VERSION",
    "BOARD_SNAPSHOT_KV_KEY",
    "DEFAULT_PROBABILITY_SHIFT_THRESHOLD",
    "ONTARIO_BOUNDS",
    "ONTARIO_REGIONS",
    "REGION_BOUNDS",
    "REGION_CODE",
    "BoardAlert",
    "BoardSnapshot",
    "BoardStatus",
    "FieldBriefing",
    "NormalizedObservation",
    "ProbabilityPoint",
    "RarityTier",
    "RegionBounds",
    "ScoringFactor",
    "TrendDirection",
    "WeatherContext",
    "build_empty_board_snapshot",
    "classify_ontario_region",
    "classify_region_by_coords",
    "probability_to_american_odds",
    "resolve_county_name",
]
