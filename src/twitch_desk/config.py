"""Static configuration constants for Ontario Rare Bird Odds & Twitch Desk."""

REGION_CODE = "CA-ON"
BOARD_SCHEMA_VERSION = 1
BOARD_SNAPSHOT_KV_KEY = "board:ca-on:v1"
DEFAULT_PROBABILITY_SHIFT_THRESHOLD = 0.15

ONTARIO_REGIONS: tuple[str, ...] = (
    "Greater Toronto Area / York Region",
    "Hamilton & Niagara",
    "Southwestern Ontario",
    "Bruce-Grey & Huron-Waterloo",
    "Algonquin / Muskoka",
    "Kingston & Lake Ontario East",
    "Ottawa Valley & Eastern Ontario",
    "Northeastern Ontario",
    "Northwestern Ontario",
)
