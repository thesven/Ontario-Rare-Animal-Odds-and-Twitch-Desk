"""Static configuration constants for Ontario Rare Bird Odds & Twitch Desk."""

REGION_CODE = "CA-ON"
EBIRD_BACK_DAYS = 3
EBIRD_NOTABLE_URL = (
    f"https://api.ebird.org/v2/data/obs/{REGION_CODE}/recent/notable"
    f"?detail=full&back={EBIRD_BACK_DAYS}"
)
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_GRID_PRECISION = 1
WEATHER_MAX_GRID_CELLS = 80
BOARD_SCHEMA_VERSION = 1
BOARD_SNAPSHOT_KV_KEY = "board:ca-on:v1"
DEFAULT_PROBABILITY_SHIFT_THRESHOLD = 0.15
BASE_REFIND_PRIOR = 0.35
MIN_REFIND_PROBABILITY = 0.05
MAX_REFIND_PROBABILITY = 0.95
ALERT_STALE_HOURS = 72.0
TREND_DELTA_THRESHOLD = 0.05
FALLBACK_RETRY_HOURS = 6.0
MAX_PROBABILITY_HISTORY_POINTS = 12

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
