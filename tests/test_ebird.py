"""Unit tests for eBird CA-ON notable sightings ingestion, normalization, and redaction."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from twitch_desk.config import EBIRD_BACK_DAYS, EBIRD_NOTABLE_URL, ONTARIO_REGIONS
from twitch_desk.ebird import (
    ONTARIO_TIMEZONE,
    EbirdIngestResult,
    EbirdPayloadError,
    fetch_ontario_notable_observations,
    normalize_ebird_observations,
    parse_ebird_obs_dt,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "ebird_ca_on_sample.json"


async def test_fetch_ontario_notable_observations_single_request_with_token() -> None:
    fixture_records = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    calls: list[tuple[str, dict[str, str]]] = []

    async def fake_fetch_json(url: str, headers: dict[str, str]) -> Any:
        calls.append((url, headers))
        return fixture_records

    result = await fetch_ontario_notable_observations("secret-ebird-token", fake_fetch_json)

    assert isinstance(result, EbirdIngestResult)
    assert len(calls) == 1
    assert calls[0][0] == EBIRD_NOTABLE_URL
    assert f"back={EBIRD_BACK_DAYS}" in calls[0][0]
    assert calls[0][1]["X-eBirdApiToken"] == "secret-ebird-token"
    assert calls[0][1]["Accept"] == "application/json"
    assert result.raw_count == 10
    assert result.skipped_count == 0
    assert len(result.observations) == 9


async def test_fetch_ontario_notable_observations_rejects_empty_api_key() -> None:
    called = False

    async def fake_fetch_json(url: str, headers: dict[str, str]) -> Any:
        nonlocal called
        called = True
        return []

    with pytest.raises(ValueError, match="API key"):
        await fetch_ontario_notable_observations("   ", fake_fetch_json)

    assert called is False


@pytest.mark.parametrize("bad_payload", [{"errors": [{"status": 401}]}, None, "invalid"])
async def test_fetch_ontario_notable_observations_rejects_non_list_payload(
    bad_payload: Any,
) -> None:
    async def fake_fetch_json(url: str, headers: dict[str, str]) -> Any:
        return bad_payload

    with pytest.raises(EbirdPayloadError, match="JSON list"):
        await fetch_ontario_notable_observations("secret-ebird-token", fake_fetch_json)


@pytest.mark.parametrize(
    ("raw_obs_dt", "expected_utc"),
    [
        ("2026-12-03 08:15", "2026-12-03T13:15:00+00:00"),
        ("2026-07-15 08:15", "2026-07-15T12:15:00+00:00"),
        ("2026-12-03", "2026-12-03T17:00:00+00:00"),
        ("2026-07-15", "2026-07-15T16:00:00+00:00"),
        ("2026-12-03 08:15:45", "2026-12-03T13:15:45+00:00"),
        ("2026-12-03T08:15:00-05:00", "2026-12-03T13:15:00+00:00"),
    ],
)
def test_parse_ebird_obs_dt_valid_formats(raw_obs_dt: str, expected_utc: str) -> None:
    assert parse_ebird_obs_dt(raw_obs_dt) == expected_utc


@pytest.mark.parametrize("bad_obs_dt", ["", "   ", "2026-02-30", "not-a-timestamp"])
def test_parse_ebird_obs_dt_rejects_invalid_strings(bad_obs_dt: str) -> None:
    with pytest.raises(ValueError):
        parse_ebird_obs_dt(bad_obs_dt)


def test_normalize_sample_fixture_aggregation_and_privacy_redaction() -> None:
    fixture_records = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    result = normalize_ebird_observations(fixture_records)

    assert result.raw_count == 10
    assert result.skipped_count == 0
    assert len(result.observations) == 9
    assert {obs.ontario_region for obs in result.observations} == set(ONTARIO_REGIONS)

    # Ordered freshest-first.
    timestamps = [obs.last_seen_at for obs in result.observations]
    assert timestamps == sorted(timestamps, reverse=True)

    by_id = {obs.alert_id: obs for obs in result.observations}

    # Snowy Owl: 2 checklists at Tommy Thompson Park aggregate into 1 alert.
    snowy = by_id["snwowl1:L123456"]
    assert snowy.confirmation_count == 2
    assert snowy.observer_count == 2
    assert snowy.first_seen_at == "2026-12-03T13:15:00+00:00"
    assert snowy.last_seen_at == "2026-12-03T14:05:00+00:00"
    assert snowy.is_reviewed_valid is True
    assert snowy.is_private_location is False
    assert snowy.hotspot_id == "L123456"
    assert snowy.hotspot_name == "Tommy Thompson Park (Leslie St. Spit)"
    assert snowy.county_name == "Toronto"
    assert snowy.ontario_region == "Greater Toronto Area / York Region"

    # Townsend's Solitaire: locationPrivate=True redacts address, locId, and raw coords.
    solitaire = by_id["towsol:priv:43.15:-79.25"]
    assert solitaire.is_private_location is True
    assert solitaire.hotspot_id is None
    assert solitaire.hotspot_name == "Private Location (Niagara)"
    assert solitaire.lat == 43.15
    assert solitaire.lng == -79.25
    assert solitaire.is_reviewed_valid is False
    serialized = json.dumps(solitaire.to_dict())
    assert "142 Maple Crescent" not in serialized
    assert "L998877" not in serialized
    assert "Taylor Chen" not in serialized
    assert "43.15482" not in serialized

    # Gyrfalcon: unreviewed and unvalid remains is_reviewed_valid=False.
    gyrfalcon = by_id["gyrfal:L274365"]
    assert gyrfalcon.is_reviewed_valid is False


def test_private_location_grouping_county_and_region_fallbacks() -> None:
    records = [
        {
            "speciesCode": "varthr",
            "comName": "Varied Thrush",
            "sciName": "Ixoreus naevius",
            "locId": "L111",
            "locName": "88 Pine St Backyard",
            "obsDt": "2026-12-03 08:00",
            "lat": 43.1541,
            "lng": -79.2479,
            "obsValid": True,
            "obsReviewed": False,
            "locationPrivate": True,
            "subId": "S1",
            "subnational2Code": "CA-ON-NI",
            "subnational2Name": "Niagara",
            "userDisplayName": "Birder A",
        },
        {
            "speciesCode": "varthr",
            "comName": "Varied Thrush",
            "sciName": "",
            "locId": "L222",
            "locName": "90 Pine St Yard",
            "obsDt": "2026-12-03 09:30",
            "lat": 43.1512,
            "lng": -79.2461,
            "obsValid": True,
            "obsReviewed": True,
            "locationPrivate": True,
            "subId": "S2",
            "userDisplayName": "Birder B",
        },
        {
            "speciesCode": "snwowl1",
            "comName": "Snowy Owl",
            "obsDt": "2026-12-03 10:00",
            "lat": 43.624,
            "lng": -79.331,
            "locationPrivate": True,
            "subId": "S3",
        },
    ]

    result = normalize_ebird_observations(records)
    assert result.skipped_count == 0
    assert len(result.observations) == 2

    by_id = {obs.alert_id: obs for obs in result.observations}
    thrush = by_id["varthr:priv:43.15:-79.25"]
    assert thrush.confirmation_count == 2
    assert thrush.observer_count == 2
    assert thrush.is_reviewed_valid is True
    assert thrush.county_name == "Niagara"
    assert thrush.hotspot_name == "Private Location (Niagara)"
    assert thrush.scientific_name == "Ixoreus naevius"

    owl = by_id["snwowl1:priv:43.62:-79.33"]
    assert owl.county_name == ""
    assert owl.ontario_region == "Greater Toronto Area / York Region"
    assert owl.hotspot_name == "Private Location (Greater Toronto Area / York Region)"
    assert owl.observer_count == 1


def test_checklist_deduplication_missing_subid_and_how_many() -> None:
    records = [
        # Duplicate subId counts once; presence-only howMany omitted.
        {
            "speciesCode": "grgowl",
            "comName": "Great Gray Owl",
            "locId": "L500",
            "locName": "Saxton Rd",
            "obsDt": "2026-12-03 07:00",
            "lat": 45.58,
            "lng": -78.37,
            "locationPrivate": False,
            "subId": "S100",
            "subnational2Code": "CA-ON-NP",
            "userDisplayName": "Observer 1",
            "howMany": 2,
        },
        {
            "speciesCode": "grgowl",
            "comName": "Great Gray Owl",
            "locId": "L500",
            "locName": "Saxton Rd",
            "obsDt": "2026-12-03 08:00",
            "lat": 45.58,
            "lng": -78.37,
            "locationPrivate": False,
            "subId": "S100",
            "subnational2Code": "CA-ON-NP",
            "userDisplayName": "Observer 1",
        },
        # Missing subId falls back to row count (1 distinct subId + 1 missing = 2).
        {
            "speciesCode": "grgowl",
            "comName": "Great Gray Owl",
            "locId": "L500",
            "locName": "Saxton Rd",
            "obsDt": "2026-12-03 09:00",
            "lat": 45.58,
            "lng": -78.37,
            "locationPrivate": False,
            "subnational2Code": "CA-ON-NP",
            "userDisplayName": "   ",
        },
    ]

    result = normalize_ebird_observations(records)
    assert len(result.observations) == 1
    obs = result.observations[0]
    assert obs.confirmation_count == 2
    assert obs.observer_count == 1
    assert obs.how_many == 2


def test_private_zero_rounding_avoids_negative_zero() -> None:
    records = [
        {
            "speciesCode": "testsp",
            "comName": "Test Bird",
            "obsDt": "2026-12-03 10:00",
            "lat": -0.001,
            "lng": -0.001,
            "locationPrivate": True,
            "subnational2Code": "CA-ON-TO",
            "subnational2Name": "Toronto",
        }
    ]
    result = normalize_ebird_observations(records)
    obs = result.observations[0]
    assert obs.alert_id == "testsp:priv:0.00:0.00"


def test_malformed_rows_are_skipped_without_leaking_private_addresses(
    caplog: pytest.LogCaptureFixture,
) -> None:
    records: list[Any] = [
        None,
        {
            "comName": "Missing Species",
            "locId": "L1",
            "locName": "Park",
            "obsDt": "2026-12-03",
            "lat": 43.6,
            "lng": -79.3,
        },
        {
            "speciesCode": "snwowl1",
            "comName": "   ",
            "locId": "L1",
            "locName": "Park",
            "obsDt": "2026-12-03",
            "lat": 43.6,
            "lng": -79.3,
        },
        {
            "speciesCode": "snwowl1",
            "comName": "Snowy Owl",
            "locId": "L1",
            "locName": "Park",
            "obsDt": "2026-12-03",
            "lat": True,
            "lng": -79.3,
        },
        {
            "speciesCode": "snwowl1",
            "comName": "Snowy Owl",
            "locId": "L1",
            "locName": "Park",
            "obsDt": "2026-12-03",
            "lat": 43.6,
            "lng": float("nan"),
        },
        {
            "speciesCode": "snwowl1",
            "comName": "Snowy Owl",
            "locId": "L1",
            "locName": "Park",
            "obsDt": "2026-12-03",
            "lat": 95.0,
            "lng": -79.3,
        },
        {
            "speciesCode": "snwowl1",
            "comName": "Snowy Owl",
            "locId": "L1",
            "locName": "Park",
            "obsDt": "bad-date",
            "lat": 43.6,
            "lng": -79.3,
        },
        {
            "speciesCode": "snwowl1",
            "comName": "Snowy Owl",
            "locName": "Park",
            "obsDt": "2026-12-03",
            "lat": 43.6,
            "lng": -79.3,
        },
        {
            "speciesCode": "snwowl1",
            "comName": "Snowy Owl",
            "locId": "L1",
            "obsDt": "2026-12-03",
            "lat": 43.6,
            "lng": -79.3,
        },
        {
            "speciesCode": "towsol",
            "comName": "Townsend's Solitaire",
            "locName": "999 Secret Driveway",
            "obsDt": "bad-date",
            "lat": 43.15,
            "lng": -79.25,
            "locationPrivate": True,
        },
        {
            "speciesCode": "snwowl1",
            "comName": "Snowy Owl",
            "locId": "L123456",
            "locName": "Tommy Thompson Park",
            "obsDt": "2026-12-03 08:15",
            "lat": 43.6215,
            "lng": -79.3365,
            "locationPrivate": False,
            "subnational2Code": "CA-ON-TO",
            "subnational2Name": "Toronto",
        },
    ]

    with caplog.at_level(logging.WARNING, logger="twitch_desk.ebird"):
        result = normalize_ebird_observations(records)

    assert result.raw_count == 11
    assert result.skipped_count == 10
    assert len(result.observations) == 1
    assert result.observations[0].alert_id == "snwowl1:L123456"
    assert len(caplog.records) == 10
    assert "999 Secret Driveway" not in caplog.text


def test_ontario_timezone_matches_zoneinfo_across_dst_transitions() -> None:
    ref_tz = ZoneInfo("America/Toronto")
    local_samples = [
        (2026, 1, 15, 8, 15, 0),
        (2026, 3, 8, 1, 59, 0),
        (2026, 3, 8, 2, 30, 0),
        (2026, 3, 8, 2, 30, 1),
        (2026, 3, 8, 3, 0, 0),
        (2026, 7, 15, 12, 0, 0),
        (2026, 11, 1, 0, 59, 0),
        (2026, 11, 1, 1, 30, 0),
        (2026, 11, 1, 1, 30, 1),
        (2026, 11, 1, 2, 0, 0),
        (2026, 12, 3, 8, 15, 0),
    ]
    for year, month, day, hour, minute, fold in local_samples:
        expected = datetime(year, month, day, hour, minute, fold=fold, tzinfo=ref_tz)
        actual = datetime(year, month, day, hour, minute, fold=fold, tzinfo=ONTARIO_TIMEZONE)
        assert actual.astimezone(UTC) == expected.astimezone(UTC)
        assert actual.tzname() == expected.tzname()

    utc_samples = [
        "2026-03-08T06:59:00+00:00",
        "2026-03-08T07:00:00+00:00",
        "2026-07-15T16:00:00+00:00",
        "2026-11-01T04:59:00+00:00",
        "2026-11-01T05:30:00+00:00",
        "2026-11-01T06:30:00+00:00",
        "2026-12-03T19:00:00+00:00",
    ]
    for utc_iso in utc_samples:
        utc_dt = datetime.fromisoformat(utc_iso)
        expected_local = utc_dt.astimezone(ref_tz)
        actual_local = utc_dt.astimezone(ONTARIO_TIMEZONE)
        assert actual_local.isoformat() == expected_local.isoformat()
        assert actual_local.fold == expected_local.fold
        assert actual_local.tzname() == expected_local.tzname()
