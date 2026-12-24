"""Morning odds lines and their outcomes, kept in D1 so the desk can grade its own odds.

Once each Ontario morning the odds of every active alert are copied into ``odds_grades``. On
the following mornings ``next_seen_at`` is filled in with the first report after that line. A
missing ``next_seen_at`` means nobody reported the animal there again, not that it had left.

Everything happens in the morning runs. eBird returns every report time from the past few days,
so checking more often would find the same times and only spend D1 rows read.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from twitch_desk.config import (
    GRADE_OPEN_DAYS,
    MORNING_LINE_END_HOUR,
    MORNING_LINE_START_HOUR,
    SCORING_VERSION,
)
from twitch_desk.ebird import ONTARIO_TIMEZONE
from twitch_desk.models import NormalizedObservation

# Reports arrive as one JSON array of [alert_id, seen_at] pairs, so a run sends a single
# statement however many alerts are active. A late upload can predate a report that is already
# stored, so an earlier time replaces a later one.
_RECORD_FIRST_REPORTS_SQL = """
UPDATE odds_grades
SET next_seen_at = found.first_at
FROM (
    SELECT g.alert_id, g.line_date, MIN(json_extract(r.value, '$[1]')) AS first_at
    FROM json_each(?) AS r
    JOIN odds_grades AS g
        ON g.alert_id = json_extract(r.value, '$[0]')
        AND g.line_date >= ?
        AND g.line_at < json_extract(r.value, '$[1]')
    GROUP BY g.alert_id, g.line_date
) AS found
WHERE odds_grades.alert_id = found.alert_id
    AND odds_grades.line_date = found.line_date
    AND (odds_grades.next_seen_at IS NULL OR odds_grades.next_seen_at > found.first_at)
""".strip()

# Copies the alerts the same run has just persisted. The NOT EXISTS keeps the first run of the
# morning as the only line for that day.
_SAVE_MORNING_LINES_SQL = """
INSERT OR IGNORE INTO odds_grades (
    alert_id, line_date, line_at, refind_probability, scoring_version, scoring_factors_json,
    species_code, common_name, scientific_name, taxon_group, data_source, rarity_tier,
    ontario_region, is_private_location, confirmation_count, observer_count,
    first_seen_at, last_seen_at
)
SELECT
    alert_id, ?, ?, refind_probability, ?, scoring_factors_json,
    species_code, common_name, scientific_name, taxon_group, data_source, rarity_tier,
    ontario_region, is_private_location, confirmation_count, observer_count,
    first_seen_at, last_seen_at
FROM sightings_alerts
WHERE is_active = 1
    AND NOT EXISTS (SELECT 1 FROM odds_grades WHERE line_date = ?)
""".strip()


def _reports_json(observations: Sequence[NormalizedObservation]) -> str:
    pairs = [[obs.alert_id, seen_at] for obs in observations for seen_at in obs.observed_times()]
    return json.dumps(pairs, separators=(",", ":"))


async def record_odds_grades(
    db: Any,
    observations: Sequence[NormalizedObservation],
    *,
    now_utc: datetime,
) -> None:
    """In the morning, fill in first reports for recent lines and save today's lines.

    Does nothing at other hours. Runs after the alerts are persisted. ``observations`` are the
    run's merged sightings before any recency or volume cut, so a late report still counts for a
    line it belongs to.
    """
    local_now = now_utc.astimezone(ONTARIO_TIMEZONE)
    if db is None or not MORNING_LINE_START_HOUR <= local_now.hour < MORNING_LINE_END_HOUR:
        return

    today = local_now.date().isoformat()
    oldest_open = (local_now.date() - timedelta(days=GRADE_OPEN_DAYS)).isoformat()

    # Always pass a Python list (not tuple) to db.batch() for Pyodide RPC compatibility.
    line_at = now_utc.isoformat(timespec="seconds")
    statements: list[Any] = [
        db.prepare(_RECORD_FIRST_REPORTS_SQL).bind(_reports_json(observations), oldest_open),
        db.prepare(_SAVE_MORNING_LINES_SQL).bind(today, line_at, SCORING_VERSION, today),
    ]
    await db.batch(statements)
