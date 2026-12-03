"""Domain package for Ontario Rare Bird Odds & Twitch Desk."""

from twitch_desk.board import build_empty_board_snapshot, probability_to_american_odds
from twitch_desk.config import (
    BOARD_SNAPSHOT_KV_KEY,
    DEFAULT_PROBABILITY_SHIFT_THRESHOLD,
    ONTARIO_REGIONS,
    REGION_CODE,
)

__all__ = [
    "BOARD_SNAPSHOT_KV_KEY",
    "DEFAULT_PROBABILITY_SHIFT_THRESHOLD",
    "ONTARIO_REGIONS",
    "REGION_CODE",
    "build_empty_board_snapshot",
    "probability_to_american_odds",
]
