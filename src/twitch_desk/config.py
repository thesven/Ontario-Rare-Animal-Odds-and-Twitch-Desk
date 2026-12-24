"""Static configuration constants for Ontario Rare Bird Odds & Twitch Desk."""

REGION_CODE = "CA-ON"
EBIRD_BACK_DAYS = 3
EBIRD_NOTABLE_URL = (
    f"https://api.ebird.org/v2/data/obs/{REGION_CODE}/recent/notable"
    f"?detail=full&back={EBIRD_BACK_DAYS}"
)
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
INAT_OBSERVATIONS_URL = "https://api.inaturalist.org/v1/observations"
INAT_ONTARIO_PLACE_ID = 6883
INAT_PER_PAGE = 60
INAT_USER_AGENT = "OntarioWildlifeTwitchDesk/2.0"
CROSS_SOURCE_MERGE_RADIUS_KM = 1.0
MAX_INAT_ALERTS_PER_RUN = 100
# A vertebrate with this many iNaturalist observations worldwide, or fewer, is hard to find.
FEW_RECORDS_MAX_OBSERVATIONS = 4_000
WEATHER_GRID_PRECISION = 1
WEATHER_MAX_GRID_CELLS = 40
BOARD_SCHEMA_VERSION = 2
BOARD_SNAPSHOT_KV_KEY = "board:ca-on:v2"
SHAREABLE_SCHEMA_VERSION = 1
SHAREABLE_BOARD_KV_KEY = "shareable:ca-on:v1"
TAXON_GROUPS: tuple[str, ...] = ("birds", "mammals", "amphibians", "insects")
DEFAULT_PROBABILITY_SHIFT_THRESHOLD = 0.15
BASE_REFIND_PRIOR = 0.35
MIN_REFIND_PROBABILITY = 0.05
MAX_REFIND_PROBABILITY = 0.95
ALERT_STALE_HOURS = 72.0
TREND_DELTA_THRESHOLD = 0.05
FALLBACK_RETRY_HOURS = 6.0
MAX_PROBABILITY_HISTORY_POINTS = 12
OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses"
OPENAI_MODEL = "gpt-6-luna"
OPENAI_REASONING_EFFORT = "none"
OPENAI_MAX_OUTPUT_TOKENS = 900
MAX_BRIEFINGS_PER_RUN = 5
OPENAI_TIMEOUT_SECONDS = 8.0
BRIEFING_HEADLINE_MAX_CHARS = 280
BRIEFING_BODY_MAX_CHARS = 500
SNAPSHOT_RETENTION_DAYS = 14

# Morning odds lines (odds_grades). Hours are Ontario local time: the first run in this window
# saves the day's lines, and a day with no run in it is left out rather than saved late.
MORNING_LINE_START_HOUR = 6
MORNING_LINE_END_HOUR = 9
# Days a line still accepts reports, which leaves time for checklists uploaded late.
GRADE_OPEN_DAYS = 4
# Bump whenever scoring.py changes how odds are calculated, so grades never mix two versions.
SCORING_VERSION = 1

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
