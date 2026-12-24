"""Pure-Python iNaturalist v1 Ontario multi-taxa client and privacy-safe normalizer."""

from __future__ import annotations

import asyncio
import logging
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from twitch_desk.config import (
    EBIRD_BACK_DAYS,
    INAT_OBSERVATIONS_URL,
    INAT_ONTARIO_PLACE_ID,
    INAT_PER_PAGE,
    INAT_USER_AGENT,
)
from twitch_desk.ebird import ONTARIO_TIMEZONE, FetchJsonCallable
from twitch_desk.models import NormalizedObservation, TaxonGroup
from twitch_desk.regions import classify_ontario_region

logger = logging.getLogger(__name__)

ICONIC_TAXON_TO_GROUP: dict[str, TaxonGroup] = {
    "Aves": "birds",
    "Mammalia": "mammals",
    "Amphibia": "amphibians",
    "Insecta": "insects",
}


@dataclass(frozen=True, slots=True)
class InaturalistIngestResult:
    """Normalized Ontario iNaturalist observations plus raw/skipped batch counters."""

    observations: tuple[NormalizedObservation, ...]
    raw_count: int
    skipped_count: int


@dataclass(frozen=True, slots=True)
class _ParsedInatRecord:
    alert_id: str
    obs_id: int
    species_code: str
    common_name: str
    scientific_name: str
    taxon_group: TaxonGroup
    hotspot_name: str
    ontario_region: str
    lat: float
    lng: float
    is_private_location: bool
    obs_dt_utc: str
    observer_login: str | None
    is_reviewed_valid: bool
    is_threatened: bool
    photo_url: str | None
    photo_attribution: str | None
    external_url: str | None
    global_obs_count: int | None


def parse_inat_obs_dt(time_observed_at: Any, observed_on: Any) -> str:
    """Convert iNaturalist observation timestamp or date into UTC ISO-8601."""
    if isinstance(time_observed_at, str) and time_observed_at.strip():
        cleaned = time_observed_at.strip()
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        parsed = datetime.fromisoformat(cleaned)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ONTARIO_TIMEZONE)
        return parsed.astimezone(UTC).isoformat(timespec="seconds")

    if isinstance(observed_on, str) and observed_on.strip():
        parsed_date = date.fromisoformat(observed_on.strip()[:10])
        localized = datetime.combine(parsed_date, time(12, 0), tzinfo=ONTARIO_TIMEZONE)
        return localized.astimezone(UTC).isoformat(timespec="seconds")

    raise ValueError("missing time_observed_at and observed_on")


def _clean_str(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = " ".join(value.split())
    return cleaned if cleaned else None


def _normalize_zero(value: float) -> float:
    return 0.0 if value == 0.0 else value


def _parse_inat_coords(row: Mapping[str, Any]) -> tuple[float, float]:
    geojson = row.get("geojson")
    if isinstance(geojson, Mapping):
        coords = geojson.get("coordinates")
        if (
            isinstance(coords, Sequence)
            and not isinstance(coords, (str, bytes))
            and len(coords) >= 2
        ):
            lng_raw, lat_raw = coords[0], coords[1]
            if not isinstance(lat_raw, bool) and not isinstance(lng_raw, bool):
                lat = float(lat_raw)
                lng = float(lng_raw)
                if (
                    math.isfinite(lat)
                    and math.isfinite(lng)
                    and -90.0 <= lat <= 90.0
                    and -180.0 <= lng <= 180.0
                ):
                    return (lat, lng)

    location = row.get("location")
    if isinstance(location, str) and "," in location:
        parts = [p.strip() for p in location.split(",", maxsplit=1)]
        lat = float(parts[0])
        lng = float(parts[1])
        if (
            math.isfinite(lat)
            and math.isfinite(lng)
            and -90.0 <= lat <= 90.0
            and -180.0 <= lng <= 180.0
        ):
            return (lat, lng)

    raise ValueError("missing or invalid coordinates")


def _extract_photo(row: Mapping[str, Any]) -> tuple[str | None, str | None]:
    photos = row.get("photos")
    if not isinstance(photos, Sequence) or isinstance(photos, (str, bytes)):
        return (None, None)

    for photo in photos:
        if not isinstance(photo, Mapping):
            continue
        if photo.get("hidden") is True:
            continue
        raw_url = _clean_str(photo.get("url"))
        if raw_url is None or not raw_url.startswith("https://"):
            continue
        upgraded = raw_url.replace("/square.", "/medium.")
        attribution = _clean_str(photo.get("attribution"))
        return (upgraded, attribution)

    return (None, None)


def _is_obscured_record(row: Mapping[str, Any]) -> bool:
    if row.get("obscured") is True:
        return True
    geoprivacy = _clean_str(row.get("geoprivacy"))
    if geoprivacy is not None and geoprivacy.lower() != "open":
        return True
    taxon_geoprivacy = _clean_str(row.get("taxon_geoprivacy"))
    return taxon_geoprivacy is not None and taxon_geoprivacy.lower() != "open"


def _clean_place_guess(raw_place: Any, region: str) -> str:
    cleaned = _clean_str(raw_place)
    if cleaned is None:
        return f"Field Location ({region})"
    if len(cleaned) > 90:
        return cleaned[:87].rstrip() + "…"
    return cleaned


def _parse_single_inat_record(row: Any) -> _ParsedInatRecord:
    if not isinstance(row, Mapping):
        raise ValueError("row must be a mapping")

    obs_id = row.get("id")
    if isinstance(obs_id, bool) or not isinstance(obs_id, int) or obs_id <= 0:
        raise ValueError("missing valid observation id")

    if row.get("captive") is True:
        raise ValueError("captive observation excluded")
    if row.get("mappable") is False:
        raise ValueError("non-mappable observation excluded")

    taxon = row.get("taxon")
    if not isinstance(taxon, Mapping):
        raise ValueError("missing taxon")

    iconic_name = _clean_str(taxon.get("iconic_taxon_name"))
    if iconic_name not in ICONIC_TAXON_TO_GROUP:
        raise ValueError(f"unsupported iconic_taxon_name={iconic_name!r}")
    taxon_group = ICONIC_TAXON_TO_GROUP[iconic_name]

    taxon_id = taxon.get("id")
    if isinstance(taxon_id, bool) or not isinstance(taxon_id, int) or taxon_id <= 0:
        raise ValueError("missing valid taxon.id")

    rank_level = taxon.get("rank_level")
    if isinstance(rank_level, bool) or not isinstance(rank_level, (int, float)) or rank_level > 11:
        raise ValueError("taxon must be species-level or complex (rank_level <= 11)")

    scientific_name = _clean_str(taxon.get("name"))
    if scientific_name is None:
        raise ValueError("missing taxon.name")

    quality_grade = (_clean_str(row.get("quality_grade")) or "").lower()
    if quality_grade == "casual":
        raise ValueError("casual observation excluded")
    is_threatened = taxon.get("threatened") is True
    is_research_grade = quality_grade == "research"

    photo_url, photo_attribution = _extract_photo(row)
    if photo_url is None:
        raise ValueError("observation missing valid photo")

    lat, lng = _parse_inat_coords(row)
    obs_dt_utc = parse_inat_obs_dt(row.get("time_observed_at"), row.get("observed_on"))

    is_obscured = _is_obscured_record(row)
    if is_obscured:
        lat_out = _normalize_zero(round(lat, 1))
        lng_out = _normalize_zero(round(lng, 1))
        ontario_region = classify_ontario_region(lat=lat_out, lng=lng_out)
        hotspot_name = f"Obscured Location ({ontario_region})"
        alert_id = f"inat:{taxon_id}:obs:{lat_out:.1f}:{lng_out:.1f}"
    else:
        lat_grid = _normalize_zero(round(lat, 2))
        lng_grid = _normalize_zero(round(lng, 2))
        lat_out = lat
        lng_out = lng
        ontario_region = classify_ontario_region(lat=lat_out, lng=lng_out)
        hotspot_name = _clean_place_guess(row.get("place_guess"), ontario_region)
        alert_id = f"inat:{taxon_id}:{lat_grid:.2f}:{lng_grid:.2f}"

    common_name = _clean_str(taxon.get("preferred_common_name")) or scientific_name
    user = row.get("user")
    observer_login = _clean_str(user.get("login")) if isinstance(user, Mapping) else None

    raw_uri = _clean_str(row.get("uri"))
    external_url = (
        raw_uri
        if raw_uri and raw_uri.startswith("https://")
        else f"https://www.inaturalist.org/observations/{obs_id}"
    )

    raw_obs_count = taxon.get("observations_count")
    global_obs_count = (
        raw_obs_count
        if isinstance(raw_obs_count, int)
        and not isinstance(raw_obs_count, bool)
        and raw_obs_count >= 0
        else None
    )

    return _ParsedInatRecord(
        alert_id=alert_id,
        obs_id=obs_id,
        species_code=f"inat-{taxon_id}",
        common_name=common_name,
        scientific_name=scientific_name,
        taxon_group=taxon_group,
        hotspot_name=hotspot_name,
        ontario_region=ontario_region,
        lat=lat_out,
        lng=lng_out,
        is_private_location=is_obscured,
        obs_dt_utc=obs_dt_utc,
        observer_login=observer_login,
        is_reviewed_valid=is_research_grade,
        is_threatened=is_threatened,
        photo_url=photo_url,
        photo_attribution=photo_attribution,
        external_url=external_url,
        global_obs_count=global_obs_count,
    )


def _aggregate_inat_group(records: Sequence[_ParsedInatRecord]) -> NormalizedObservation:
    ordered = sorted(records, key=lambda rec: (rec.obs_dt_utc, rec.obs_id))
    first = ordered[0]
    latest = ordered[-1]

    distinct_obs_ids = {rec.obs_id for rec in ordered}
    distinct_observers = {rec.observer_login for rec in ordered if rec.observer_login is not None}

    photo_url = next((rec.photo_url for rec in reversed(ordered) if rec.photo_url), None)
    photo_attribution = next(
        (rec.photo_attribution for rec in reversed(ordered) if rec.photo_url),
        None,
    )
    global_obs_count = next(
        (rec.global_obs_count for rec in reversed(ordered) if rec.global_obs_count is not None),
        None,
    )

    return NormalizedObservation(
        alert_id=latest.alert_id,
        species_code=latest.species_code,
        common_name=latest.common_name,
        scientific_name=latest.scientific_name,
        hotspot_id=None,
        hotspot_name=latest.hotspot_name,
        county_name="",
        ontario_region=latest.ontario_region,
        lat=latest.lat,
        lng=latest.lng,
        is_private_location=latest.is_private_location,
        first_seen_at=first.obs_dt_utc,
        last_seen_at=latest.obs_dt_utc,
        confirmation_count=max(1, len(distinct_obs_ids)),
        observer_count=max(1, len(distinct_observers)),
        is_reviewed_valid=any(rec.is_reviewed_valid for rec in ordered),
        how_many=None,
        taxon_group=latest.taxon_group,
        data_source="inaturalist",
        is_threatened=any(rec.is_threatened for rec in ordered),
        photo_url=photo_url,
        photo_attribution=photo_attribution,
        external_url=latest.external_url,
        global_obs_count=global_obs_count,
        report_times=tuple(sorted({rec.obs_dt_utc for rec in ordered})),
    )


def normalize_inaturalist_observations(
    raw_records: Sequence[Mapping[str, Any] | Any],
    *,
    now_utc: datetime | None = None,
) -> InaturalistIngestResult:
    """Validate, obscure-protect, and aggregate iNaturalist Ontario observations.

    When ``now_utc`` is given, observation timestamps later than it (date-only records
    placed at local noon, or skewed device clocks) are capped at ``now_utc`` so recency
    scoring never treats a future timestamp as "just seen".
    """
    grouped: dict[str, list[_ParsedInatRecord]] = {}
    skipped_count = 0
    now_iso: str | None = None
    if now_utc is not None:
        ref_utc = now_utc if now_utc.tzinfo is not None else now_utc.replace(tzinfo=UTC)
        now_iso = ref_utc.astimezone(UTC).isoformat(timespec="seconds")

    for idx, row in enumerate(raw_records):
        try:
            parsed = _parse_single_inat_record(row)
        except (TypeError, ValueError) as exc:
            # TypeError covers wrongly typed payload values (e.g. null coordinates) so one
            # malformed row is skipped instead of aborting the whole ingestion run.
            skipped_count += 1
            safe_id = row.get("id") if isinstance(row, Mapping) else None
            logger.debug("Skipped iNaturalist row index=%d id=%s reason=%s", idx, safe_id, exc)
            continue

        if now_iso is not None and parsed.obs_dt_utc > now_iso:
            parsed = replace(parsed, obs_dt_utc=now_iso)

        grouped.setdefault(parsed.alert_id, []).append(parsed)

    aggregated = [_aggregate_inat_group(records) for records in grouped.values()]
    aggregated.sort(key=lambda obs: obs.alert_id)
    aggregated.sort(key=lambda obs: obs.last_seen_at, reverse=True)

    return InaturalistIngestResult(
        observations=tuple(aggregated),
        raw_count=len(raw_records),
        skipped_count=skipped_count,
    )


def build_inaturalist_query_urls(
    *,
    now_utc: datetime | None = None,
    base_url: str = INAT_OBSERVATIONS_URL,
    place_id: int = INAT_ONTARIO_PLACE_ID,
    per_page: int = INAT_PER_PAGE,
) -> tuple[str, str, str, str, str]:
    """Build 4 per-taxon Ontario iNaturalist v1 URLs plus 1 threatened-taxa URL.

    The threatened query keeps sensitive taxa from being crowded off a per-taxon page
    by higher-volume common species. Results are ordered by upload time (``created_at``)
    so each run sees the newest uploads, including late uploads of older sightings;
    alerts already seen are carried forward from D1 rather than re-fetched.
    """
    ref_utc = now_utc if now_utc is not None else datetime.now(UTC)
    if ref_utc.tzinfo is None:
        ref_utc = ref_utc.replace(tzinfo=UTC)
    d1 = (ref_utc.astimezone(ONTARIO_TIMEZONE).date() - timedelta(days=EBIRD_BACK_DAYS)).isoformat()

    common = (
        f"{base_url}?place_id={place_id}&photos=true&verifiable=true&mappable=true&captive=false"
        f"&rank=species,subspecies,hybrid,complex&d1={d1}&per_page={per_page}"
        "&order=desc&order_by=created_at"
    )
    return (
        f"{common}&iconic_taxa=Aves",
        f"{common}&iconic_taxa=Mammalia",
        f"{common}&iconic_taxa=Amphibia",
        f"{common}&iconic_taxa=Insecta",
        f"{common}&iconic_taxa=Aves,Mammalia,Amphibia,Insecta&threatened=true",
    )


async def fetch_ontario_inaturalist_observations(
    fetch_json: FetchJsonCallable,
    *,
    now_utc: datetime | None = None,
    base_url: str = INAT_OBSERVATIONS_URL,
    place_id: int = INAT_ONTARIO_PLACE_ID,
    per_page: int = INAT_PER_PAGE,
    request_delay_seconds: float = 0.5,
) -> InaturalistIngestResult:
    """Fetch Ontario photo-backed iNaturalist sightings across 4 taxa (+ threatened)."""
    urls = build_inaturalist_query_urls(
        now_utc=now_utc,
        base_url=base_url,
        place_id=place_id,
        per_page=per_page,
    )
    headers = {
        "Accept": "application/json",
        "User-Agent": INAT_USER_AGENT,
    }
    responses: list[Any] = []
    for idx, url in enumerate(urls):
        if idx > 0 and request_delay_seconds > 0:
            await asyncio.sleep(request_delay_seconds)
        try:
            responses.append(await fetch_json(url, headers))
        except BaseException as exc:
            responses.append(exc)

    deduped_raw: list[Mapping[str, Any]] = []
    seen_ids: set[int] = set()

    for url, payload in zip(urls, responses, strict=True):
        if isinstance(payload, AssertionError):
            raise payload
        if isinstance(payload, BaseException):
            logger.warning("iNaturalist fetch failed url=%s reason=%s", url, payload)
            continue
        if not isinstance(payload, Mapping):
            logger.warning("iNaturalist returned non-mapping payload url=%s", url)
            continue
        results = payload.get("results")
        if not isinstance(results, Sequence) or isinstance(results, (str, bytes)):
            continue
        for item in results:
            if not isinstance(item, Mapping):
                continue
            obs_id = item.get("id")
            if isinstance(obs_id, int) and not isinstance(obs_id, bool):
                if obs_id in seen_ids:
                    continue
                seen_ids.add(obs_id)
            deduped_raw.append(item)

    return normalize_inaturalist_observations(
        deduped_raw,
        now_utc=now_utc if now_utc is not None else datetime.now(UTC),
    )
