"""Shareable copy of the board, holding only what the data sources' terms let others reuse.

The website's board carries raw sighting records: coordinates, exact times and checklist
counts. eBird's terms limit republishing raw records, so outside readers (such as AI agents)
get this second copy instead. Every field is written out by name below, so a field added to
``BoardAlert`` stays private until someone also adds it here and to the approved list in
``tests/test_shareable.py``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from twitch_desk.config import SHAREABLE_SCHEMA_VERSION
from twitch_desk.models import BoardAlert, BoardSnapshot, FieldBriefing, ScoringFactor

_METHOD_NOTE = (
    "Refind odds are the desk's own estimate, from 5% to 95%, that an animal can be found "
    "again. They weigh how recent and how well confirmed the reports are, access and weather. "
    "They are not a guarantee."
)
_TERMS_NOTE = (
    "Non-commercial use only. Keep the source credits and links with anything you pass on. "
    "Exact coordinates, report times and checklist counts are left out on purpose."
)
_SOURCES: tuple[dict[str, str], ...] = (
    {
        "name": "eBird, Cornell Lab of Ornithology",
        "url": "https://ebird.org",
        "used_for": "Notable bird reports, summarized into odds",
        "terms": "https://www.birds.cornell.edu/home/ebird-api-terms-of-use/",
    },
    {
        "name": "iNaturalist",
        "url": "https://www.inaturalist.org",
        "used_for": "Wildlife observations and photos, each under its observer's licence",
        "terms": "https://www.inaturalist.org/terms",
    },
    {
        "name": "Open-Meteo",
        "url": "https://open-meteo.com",
        "used_for": "Weather, rounded and summarized (CC BY 4.0)",
        "terms": "https://creativecommons.org/licenses/by/4.0/",
    },
)

# Upper bound in hours, and the wording that replaces the exact report time.
_FRESHNESS_BANDS: tuple[tuple[float, str], ...] = (
    (2.0, "within 2 hours"),
    (6.0, "within 6 hours"),
    (18.0, "within 18 hours"),
    (36.0, "within 36 hours"),
)
_OLDEST_FRESHNESS_BAND = "more than 36 hours ago"

# Scoring labels that name neither an exact time nor a count, so they are safe word for word.
_SHAREABLE_LABELS: frozenset[str] = frozenset(
    {
        "Below-freezing ectotherm penalty",
        "Calm conditions",
        "Damp amphibian activity",
        "Dual-verified (eBird + iNat)",
        "Multi-day stayer",
        "Obscured / restricted location",
        "Open field location",
        "Photo-documented (Needs ID)",
        "Private property / restricted access",
        "Public hotspot",
        "Research-grade ID",
        "Sticking today",
        "Sub-freezing dormancy",
        "Warm flight conditions",
    }
)
_WEATHER_LABEL = re.compile(
    r"(?:High gusts|Gusts) \d+ km/h"
    r"|(?:Heavy precip|Light precip|Rain suppressing flight) \(\d+(?:\.\d+)? mm\)"
)
_RECENCY_LABEL = re.compile(r"Seen \d+(?:\.\d+)?[mh] ago")
_CONFIRMATION_LABEL = re.compile(r"\d+ checklists? \(\d+ observers?\)")

# AI text is written from the full sighting record, so it can repeat what this copy leaves out.
_RAW_RECORD_TEXT = re.compile(
    r"""
    \b(?:checklists?|confirmations?)\b
    | \b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|single|lone|sole|several)
      [\s-]+(?:\w+[\s-]+){0,3}
      (?:observers?|birders?|individuals?|reports?|sightings?|records?|observations?|visits?)\b
    | \b(?:observer|sighting|report)\s+counts?\b
    | \b(?:once|twice|\d+\s+times)\b
    | \b(?:reports?|sightings?|records?|observations?)\s+(?:from|at|on|by)\s+\d
    | \b\d+(?:\.\d+)?[\s-]*(?:h|hrs?|hours?|mins?|minutes?|days?)\b
    | \b(?:hours?|minutes?|days?)\s+ago\b
    | \b(?:past|last)\s+(?:\w+\s+)?(?:hours?|minutes?|days?)\b
    | \b(?:today|yesterday|this\s+(?:morning|afternoon|evening)|overnight)\b
    | \b\d{1,2}:\d{2}\b
    | \b\d{4}-\d{2}\b
    | \b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b
    | -?\b\d{2,3}\.\d{2,}
    """,
    re.IGNORECASE | re.VERBOSE,
)

_LINK_PREFIXES = ("https://ebird.org/hotspot/", "https://www.inaturalist.org/observations/")
_REUSABLE_PHOTO_CREDIT = re.compile(
    r"some rights reserved \(CC [A-Z-]+\)$|^no rights reserved$|\(CC0\)$"
)


def _parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _is_inat_only(alert: BoardAlert) -> bool:
    return alert.data_source == "inaturalist"


def _place_name(alert: BoardAlert) -> str | None:
    # iNaturalist place names are free text typed by observers. They can hold a home address
    # or text aimed at an AI reader, so only eBird's place names are passed on.
    return None if _is_inat_only(alert) else alert.hotspot_name


def _source_link(alert: BoardAlert) -> str | None:
    url = alert.external_url
    return url if url is not None and url.startswith(_LINK_PREFIXES) else None


def _public_ids(alerts: Sequence[BoardAlert]) -> dict[str, str]:
    """Map each alert_id to an ID made only from fields this copy already shows.

    ``alert_id`` spells out coordinates for many alerts, and hashing it would not hide them:
    the possible values are few enough to try them all. Alerts that look the same in this
    copy (one species at several private places in a county) are numbered in alert_id order,
    so their IDs can shift when one of them leaves the board.
    """
    ids: dict[str, str] = {}
    seen: Counter[str] = Counter()
    for alert in sorted(alerts, key=lambda item: item.alert_id):
        place = _source_link(alert) if _is_inat_only(alert) else alert.hotspot_name
        shown = "|".join((alert.species_code, place or "", alert.county_name, alert.ontario_region))
        digest = hashlib.sha256(shown.encode("utf-8")).hexdigest()[:12]
        seen[digest] += 1
        ids[alert.alert_id] = digest if seen[digest] == 1 else f"{digest}-{seen[digest]}"
    return ids


def _freshness(alert: BoardAlert, *, now: datetime) -> str:
    hours = (now - _parse_utc(alert.last_seen_at)).total_seconds() / 3600.0
    for limit, wording in _FRESHNESS_BANDS:
        if hours <= limit:
            return wording
    return _OLDEST_FRESHNESS_BAND


def _recent_change(alert: BoardAlert, *, now: datetime) -> dict[str, int] | None:
    """Return the move in the odds over about a day, or since the desk's oldest kept price."""
    if not alert.probability_history:
        return None
    points = sorted(alert.probability_history, key=lambda point: _parse_utc(point.recorded_at))
    day_ago = now - timedelta(hours=24)
    older = [point for point in points if _parse_utc(point.recorded_at) <= day_ago]
    # Prices are stored only when they move, so the last one before the cutoff was still the
    # price at the cutoff.
    baseline = older[-1] if older else points[0]
    start = day_ago if older else _parse_utc(baseline.recorded_at)
    return {
        "percentage_points": round((alert.refind_probability - baseline.refind_probability) * 100),
        "over_hours": max(0, round((now - start).total_seconds() / 3600.0)),
    }


def _is_new(alert: BoardAlert, *, now: datetime) -> bool:
    """Say whether the sighting joined the board within the last day."""
    since = alert.on_board_since
    return since is not None and _parse_utc(since) > now - timedelta(hours=24)


def _reason(factor: ScoringFactor) -> dict[str, str] | None:
    """Describe one scoring factor, or return None for a label this copy does not know."""
    if _RECENCY_LABEL.fullmatch(factor.label):
        reason = "How recently it was reported"
    elif _CONFIRMATION_LABEL.fullmatch(factor.label):
        reason = "Confirmed by more than one report"
    elif factor.label in _SHAREABLE_LABELS or _WEATHER_LABEL.fullmatch(factor.label):
        reason = factor.label
    else:
        return None
    # The size of the confirmation impact gives the checklist count away, so only its
    # direction is shown.
    return {"reason": reason, "effect": "raises odds" if factor.impact >= 0 else "lowers odds"}


def _photo(alert: BoardAlert) -> dict[str, str] | None:
    credit = alert.photo_attribution
    if alert.photo_url is None or credit is None or not _REUSABLE_PHOTO_CREDIT.search(credit):
        return None
    return {"url": alert.photo_url, "credit": credit}


def _shareable_text(text: str, alert: BoardAlert) -> str | None:
    if alert.alert_id in text or _RAW_RECORD_TEXT.search(text):
        return None
    return text


def _briefing(alert: BoardAlert) -> dict[str, Any] | None:
    """Return the parts of an AI briefing that repeat no raw sighting details.

    The odds rationale is never shared because it exists to explain counts and times; the
    ``reasons`` list covers it. Template briefings only restate other fields, and briefings
    for iNaturalist-only alerts can quote the observer's place name.
    """
    briefing: FieldBriefing | None = alert.briefing
    if briefing is None or briefing.is_fallback or _is_inat_only(alert):
        return None
    parts = {
        "headline": _shareable_text(briefing.headline, alert),
        "weather_and_habitat": _shareable_text(briefing.weather_and_habitat_notes, alert),
        "field_advice": _shareable_text(briefing.field_considerations, alert),
    }
    if not any(parts.values()):
        return None
    return {"ai_written": True, "written_at": briefing.generated_at, **parts}


def _shareable_sighting(alert: BoardAlert, *, public_id: str, now: datetime) -> dict[str, Any]:
    return {
        "id": public_id,
        "common_name": alert.common_name,
        "scientific_name": alert.scientific_name,
        "taxon_group": alert.taxon_group,
        "rarity_tier": alert.rarity_tier,
        "hard_to_find": alert.hard_to_find,
        "is_threatened": alert.is_threatened,
        "corridor": alert.ontario_region,
        "county": alert.county_name or None,
        "place": _place_name(alert),
        "is_private_location": alert.is_private_location,
        "refind_percent": round(alert.refind_probability * 100),
        "american_odds": alert.implied_odds,
        "trend": alert.trend_direction,
        "is_new": _is_new(alert, now=now),
        "recent_change": _recent_change(alert, now=now),
        "last_reported": _freshness(alert, now=now),
        "reasons": [
            reason for factor in alert.scoring_factors if (reason := _reason(factor)) is not None
        ],
        "weather": alert.weather.to_dict() if alert.weather is not None else None,
        "briefing": _briefing(alert),
        "photo": _photo(alert),
        "source": alert.data_source,
        "source_url": _source_link(alert),
    }


def build_shareable_board(snapshot: BoardSnapshot) -> dict[str, Any]:
    """Build the shareable copy of a board snapshot. Every alert on the board is kept."""
    now = _parse_utc(snapshot.generated_at)
    public_ids = _public_ids(snapshot.alerts)
    return {
        "schema_version": SHAREABLE_SCHEMA_VERSION,
        "region": snapshot.region,
        "generated_at": snapshot.generated_at,
        "corridors": list(snapshot.regions),
        "taxon_groups": list(snapshot.taxon_groups),
        "method": _METHOD_NOTE,
        "terms": _TERMS_NOTE,
        "sources": [dict(source) for source in _SOURCES],
        "sightings": [
            _shareable_sighting(alert, public_id=public_ids[alert.alert_id], now=now)
            for alert in snapshot.alerts
        ],
    }


def shareable_board_json(snapshot: BoardSnapshot) -> str:
    """Serialize the shareable copy compactly for Workers KV storage."""
    return json.dumps(build_shareable_board(snapshot), ensure_ascii=False, separators=(",", ":"))
