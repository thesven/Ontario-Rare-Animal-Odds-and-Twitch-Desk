"""Pure-Python eBird CA-ON notable sightings client, normalizer, and privacy-safe grouper."""

from __future__ import annotations

import logging
import math
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from typing import Any

from twitch_desk.config import EBIRD_NOTABLE_URL
from twitch_desk.models import NormalizedObservation
from twitch_desk.regions import classify_ontario_region, resolve_county_name

logger = logging.getLogger(__name__)


class _AmericaTorontoTz(tzinfo):
    """Pure-Python America/Toronto timezone (EST/EDT) compatible with Pyodide without tzdata."""

    _STD = timedelta(hours=-5)
    _DST = timedelta(hours=1)
    _ZERO = timedelta(0)

    @staticmethod
    def _dst_bounds_naive(year: int) -> tuple[datetime, datetime]:
        march_second_sunday = 8 + (6 - date(year, 3, 1).weekday()) % 7
        nov_first_sunday = 1 + (6 - date(year, 11, 1).weekday()) % 7
        return (
            datetime(year, 3, march_second_sunday, 2, 0),
            datetime(year, 11, nov_first_sunday, 2, 0),
        )

    def dst(self, dt: datetime | None) -> timedelta:
        if dt is None:
            return self._ZERO
        start, end = self._dst_bounds_naive(dt.year)
        naive = dt.replace(tzinfo=None)
        if start <= naive < start + timedelta(hours=1):
            return self._DST if dt.fold else self._ZERO
        if end - timedelta(hours=1) <= naive < end:
            return self._ZERO if dt.fold else self._DST
        if start + timedelta(hours=1) <= naive < end - timedelta(hours=1):
            return self._DST
        return self._ZERO

    def utcoffset(self, dt: datetime | None) -> timedelta:
        return self._STD + self.dst(dt)

    def tzname(self, dt: datetime | None) -> str:
        return "EDT" if self.dst(dt) else "EST"

    def fromutc(self, dt: datetime) -> datetime:
        if dt.tzinfo is not self:
            raise ValueError("dt.tzinfo is not self")
        start_local, end_local = self._dst_bounds_naive(dt.year)
        utc_naive = dt.replace(tzinfo=None)
        start_utc = start_local + timedelta(hours=5)
        end_utc = end_local + timedelta(hours=4)
        if start_utc <= utc_naive < end_utc:
            return (utc_naive + timedelta(hours=-4)).replace(tzinfo=self)
        fold = 1 if end_utc <= utc_naive < end_utc + timedelta(hours=1) else 0
        return (utc_naive + timedelta(hours=-5)).replace(tzinfo=self, fold=fold)


ONTARIO_TIMEZONE = _AmericaTorontoTz()

FetchJsonCallable = Callable[[str, dict[str, str]], Awaitable[Any]]


class EbirdPayloadError(ValueError):
    """Raised when the eBird API returns a non-list JSON payload."""


@dataclass(frozen=True, slots=True)
class EbirdIngestResult:
    """Normalized Ontario notable observations plus raw/skipped batch counters."""

    observations: tuple[NormalizedObservation, ...]
    raw_count: int
    skipped_count: int


@dataclass(frozen=True, slots=True)
class _ParsedRecord:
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
    obs_dt_utc: str
    sub_id: str | None
    observer_name: str | None
    is_valid_reviewed: bool
    how_many: int | None


def parse_ebird_obs_dt(raw_obs_dt: str) -> str:
    """Convert an eBird Ontario observation timestamp into UTC ISO-8601."""
    if not isinstance(raw_obs_dt, str):
        raise ValueError("obsDt must be a string")
    cleaned = raw_obs_dt.strip()
    if not cleaned:
        raise ValueError("obsDt must not be empty")

    # Parse date-only strings before datetime.fromisoformat so they default to noon local time.
    if " " not in cleaned and "T" not in cleaned:
        parsed_date = date.fromisoformat(cleaned)
        localized = datetime.combine(parsed_date, time(12, 0), tzinfo=ONTARIO_TIMEZONE)
        return localized.astimezone(UTC).isoformat(timespec="seconds")

    parsed_dt = datetime.fromisoformat(cleaned)
    if parsed_dt.tzinfo is None:
        parsed_dt = parsed_dt.replace(tzinfo=ONTARIO_TIMEZONE)
    return parsed_dt.astimezone(UTC).isoformat(timespec="seconds")


def _parse_optional_str(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def _parse_coord(value: Any, *, name: str, min_val: float, max_val: float) -> float:
    if value is None or isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        coord = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(coord) or not (min_val <= coord <= max_val):
        raise ValueError(f"{name} out of range")
    return coord


def _parse_is_private(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    if isinstance(value, str):
        return value.strip().lower() in {"true", "1", "yes"}
    return bool(value)


def _parse_how_many(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if value >= 1 else None


def _round_private_coord(coord: float) -> float:
    rounded = round(coord, 2)
    return 0.0 if rounded == 0.0 else rounded


def _parse_single_record(row: Any) -> _ParsedRecord:
    if not isinstance(row, Mapping):
        raise ValueError("row must be a mapping")

    species_code = _parse_optional_str(row.get("speciesCode"))
    if species_code is None:
        raise ValueError("missing speciesCode")

    common_name = _parse_optional_str(row.get("comName"))
    if common_name is None:
        raise ValueError("missing comName")

    lat = _parse_coord(row.get("lat"), name="lat", min_val=-90.0, max_val=90.0)
    lng = _parse_coord(row.get("lng"), name="lng", min_val=-180.0, max_val=180.0)

    raw_obs_dt = row.get("obsDt")
    if not isinstance(raw_obs_dt, str):
        raise ValueError("missing obsDt")
    obs_dt_utc = parse_ebird_obs_dt(raw_obs_dt)

    is_private = _parse_is_private(row.get("locationPrivate", False))
    subnational2_code = _parse_optional_str(row.get("subnational2Code"))
    subnational2_name = _parse_optional_str(row.get("subnational2Name"))
    county_name = resolve_county_name(
        subnational2_code=subnational2_code,
        subnational2_name=subnational2_name,
    )

    if is_private:
        lat_out = _round_private_coord(lat)
        lng_out = _round_private_coord(lng)
        ontario_region = classify_ontario_region(
            subnational2_code=subnational2_code,
            subnational2_name=subnational2_name,
            lat=lat_out,
            lng=lng_out,
        )
        hotspot_id: str | None = None
        hotspot_name = f"Private Location ({county_name or ontario_region})"
        alert_id = f"{species_code}:priv:{lat_out:.2f}:{lng_out:.2f}"
    else:
        loc_id = _parse_optional_str(row.get("locId"))
        if loc_id is None:
            raise ValueError("missing locId")
        loc_name = _parse_optional_str(row.get("locName"))
        if loc_name is None:
            raise ValueError("missing locName")
        lat_out = lat
        lng_out = lng
        ontario_region = classify_ontario_region(
            subnational2_code=subnational2_code,
            subnational2_name=subnational2_name,
            lat=lat_out,
            lng=lng_out,
        )
        hotspot_id = loc_id
        hotspot_name = loc_name
        alert_id = f"{species_code}:{loc_id}"

    scientific_name = _parse_optional_str(row.get("sciName")) or ""
    sub_id = _parse_optional_str(row.get("subId"))
    observer_name = _parse_optional_str(row.get("userDisplayName"))
    is_valid_reviewed = row.get("obsValid") is True and row.get("obsReviewed") is True
    how_many = _parse_how_many(row.get("howMany"))

    return _ParsedRecord(
        alert_id=alert_id,
        species_code=species_code,
        common_name=common_name,
        scientific_name=scientific_name,
        hotspot_id=hotspot_id,
        hotspot_name=hotspot_name,
        county_name=county_name,
        ontario_region=ontario_region,
        lat=lat_out,
        lng=lng_out,
        is_private_location=is_private,
        obs_dt_utc=obs_dt_utc,
        sub_id=sub_id,
        observer_name=observer_name,
        is_valid_reviewed=is_valid_reviewed,
        how_many=how_many,
    )


def _aggregate_group(records: Sequence[_ParsedRecord]) -> NormalizedObservation:
    ordered = sorted(records, key=lambda rec: rec.obs_dt_utc)
    first = ordered[0]
    latest = ordered[-1]

    distinct_sub_ids = {rec.sub_id for rec in ordered if rec.sub_id is not None}
    missing_sub_id_count = sum(1 for rec in ordered if rec.sub_id is None)
    confirmation_count = max(1, len(distinct_sub_ids) + missing_sub_id_count)

    distinct_observers = {rec.observer_name for rec in ordered if rec.observer_name is not None}
    observer_count = max(1, len(distinct_observers))

    is_reviewed_valid = any(rec.is_valid_reviewed for rec in ordered)

    how_many: int | None = None
    best_count_ts = ""
    for rec in ordered:
        if rec.how_many is None:
            continue
        if rec.obs_dt_utc > best_count_ts:
            best_count_ts = rec.obs_dt_utc
            how_many = rec.how_many
        elif rec.obs_dt_utc == best_count_ts and (how_many is None or rec.how_many > how_many):
            how_many = rec.how_many

    scientific_name = latest.scientific_name or next(
        (rec.scientific_name for rec in reversed(ordered) if rec.scientific_name),
        "",
    )
    county_name = latest.county_name or next(
        (rec.county_name for rec in reversed(ordered) if rec.county_name),
        "",
    )

    hotspot_name = latest.hotspot_name
    if latest.is_private_location and county_name:
        hotspot_name = f"Private Location ({county_name})"

    external_url = (
        f"https://ebird.org/hotspot/{latest.hotspot_id}"
        if (not latest.is_private_location and latest.hotspot_id)
        else None
    )

    return NormalizedObservation(
        alert_id=latest.alert_id,
        species_code=latest.species_code,
        common_name=latest.common_name,
        scientific_name=scientific_name,
        hotspot_id=latest.hotspot_id,
        hotspot_name=hotspot_name,
        county_name=county_name,
        ontario_region=latest.ontario_region,
        lat=latest.lat,
        lng=latest.lng,
        is_private_location=latest.is_private_location,
        first_seen_at=first.obs_dt_utc,
        last_seen_at=latest.obs_dt_utc,
        confirmation_count=confirmation_count,
        observer_count=observer_count,
        is_reviewed_valid=is_reviewed_valid,
        how_many=how_many,
        taxon_group="birds",
        data_source="ebird",
        external_url=external_url,
        report_times=tuple(sorted({rec.obs_dt_utc for rec in ordered})),
    )


def normalize_ebird_observations(
    raw_records: Sequence[Mapping[str, Any] | Any],
) -> EbirdIngestResult:
    """Validate, redact, and aggregate raw eBird CA-ON observations by species and location."""
    grouped: dict[str, list[_ParsedRecord]] = {}
    skipped_count = 0

    for idx, row in enumerate(raw_records):
        try:
            parsed = _parse_single_record(row)
        except ValueError as exc:
            skipped_count += 1
            safe_species = (
                _parse_optional_str(row.get("speciesCode")) if isinstance(row, Mapping) else None
            )
            logger.warning(
                "Skipped malformed eBird row index=%d species=%s reason=%s",
                idx,
                safe_species or "unknown",
                exc,
            )
            continue

        grouped.setdefault(parsed.alert_id, []).append(parsed)

    aggregated = [_aggregate_group(records) for records in grouped.values()]
    aggregated.sort(key=lambda obs: obs.alert_id)
    aggregated.sort(key=lambda obs: obs.last_seen_at, reverse=True)

    return EbirdIngestResult(
        observations=tuple(aggregated),
        raw_count=len(raw_records),
        skipped_count=skipped_count,
    )


async def fetch_ontario_notable_observations(
    api_key: str,
    fetch_json: FetchJsonCallable,
    *,
    url: str = EBIRD_NOTABLE_URL,
) -> EbirdIngestResult:
    """Fetch recent Ontario notable sightings from eBird API 2.0 in one subrequest."""
    if not isinstance(api_key, str) or not api_key.strip():
        raise ValueError("eBird API key must be a non-empty string")

    headers = {
        "Accept": "application/json",
        "X-eBirdApiToken": api_key.strip(),
    }
    payload = await fetch_json(url, headers)
    if not isinstance(payload, list):
        raise EbirdPayloadError("Expected JSON list of observations from eBird API")

    return normalize_ebird_observations(payload)
