"""Static configuration constants for Ontario Rare Bird Odds & Twitch Desk."""

REGION_CODE = "CA-ON"
BOARD_SCHEMA_VERSION = 1
BOARD_SNAPSHOT_KV_KEY = "board:ca-on:v1"
DEFAULT_PROBABILITY_SHIFT_THRESHOLD = 0.15

ONTARIO_REGIONS: tuple[str, ...] = (
    "Greater Toronto Area / York Region",
    "Southwestern Ontario",
    "Algonquin / Muskoka",
    "Eastern Ontario",
    "Northern Ontario",
)
