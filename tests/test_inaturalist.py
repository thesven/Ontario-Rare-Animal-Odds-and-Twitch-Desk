"""Unit tests for iNaturalist v1 Ontario multi-taxa ingestion, filtering, and redaction."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from twitch_desk.inaturalist import (
    build_inaturalist_query_urls,
    fetch_ontario_inaturalist_observations,
    normalize_inaturalist_observations,
)


def _sample_inat_obs(
    *,
    obs_id: int = 1001,
    taxon_id: int = 26790,
    iconic: str = "Amphibia",
    sci_name: str = "Ambystoma maculatum",
    common_name: str = "Spotted Salamander",
    quality_grade: str = "research",
    threatened: bool = False,
    obscured: bool = False,
    geoprivacy: str | None = "open",
    taxon_geoprivacy: str | None = "open",
    lat: float = 45.58,
    lng: float = -78.37,
    login: str = "naturalist1",
    photo_url: str | None = "https://inaturalist-open-data.s3.amazonaws.com/photos/1/square.jpg",
) -> dict[str, Any]:
    return {
        "id": obs_id,
        "quality_grade": quality_grade,
        "captive": False,
        "mappable": True,
        "obscured": obscured,
        "geoprivacy": geoprivacy,
        "taxon_geoprivacy": taxon_geoprivacy,
        "time_observed_at": "2026-12-03T18:10:00-05:00",
        "observed_on": "2026-12-03",
        "place_guess": "Algonquin Park, ON, Canada",
        "geojson": {"type": "Point", "coordinates": [lng, lat]},
        "uri": f"https://www.inaturalist.org/observations/{obs_id}",
        "user": {"login": login},
        "photos": (
            [{"url": photo_url, "attribution": "(c) Observer, CC BY-NC", "hidden": False}]
            if photo_url
            else []
        ),
        "taxon": {
            "id": taxon_id,
            "name": sci_name,
            "preferred_common_name": common_name,
            "iconic_taxon_name": iconic,
            "rank_level": 10,
            "threatened": threatened,
            "observations_count": 1200,
        },
    }


def test_normalize_filters_and_upgrades_photo_url() -> None:
    complex_obs = _sample_inat_obs(
        obs_id=4,
        iconic="Insecta",
        sci_name="Syrphus ribesii",
        common_name="Syrphus Hover Fly",
        quality_grade="needs_id",
        taxon_id=52483,
    )
    complex_obs["taxon"] = {**complex_obs["taxon"], "rank_level": 11}

    records = [
        _sample_inat_obs(obs_id=1, iconic="Amphibia", quality_grade="research"),
        _sample_inat_obs(
            obs_id=2,
            iconic="Mammalia",
            sci_name="Vulpes vulpes",
            common_name="Red Fox",
            quality_grade="needs_id",
            threatened=True,
            taxon_id=42069,
        ),
        _sample_inat_obs(
            obs_id=3,
            iconic="Insecta",
            sci_name="Danaus plexippus",
            common_name="Monarch",
            quality_grade="needs_id",
            threatened=False,
            taxon_id=48662,
        ),
        complex_obs,
        _sample_inat_obs(obs_id=5, iconic="Amphibia", quality_grade="research", photo_url=None),
        _sample_inat_obs(obs_id=6, iconic="Amphibia", quality_grade="casual"),
        _sample_inat_obs(obs_id=7, iconic="Plantae", quality_grade="research"),
        {**_sample_inat_obs(obs_id=8), "captive": True},
        {**_sample_inat_obs(obs_id=9), "taxon": {**_sample_inat_obs()["taxon"], "rank_level": 20}},
    ]

    result = normalize_inaturalist_observations(records)
    assert result.raw_count == 9
    assert result.skipped_count == 5
    assert len(result.observations) == 4

    by_species = {obs.species_code: obs for obs in result.observations}
    assert (
        by_species["inat-26790"].photo_url
        == "https://inaturalist-open-data.s3.amazonaws.com/photos/1/medium.jpg"
    )
    assert by_species["inat-26790"].is_reviewed_valid is True
    assert by_species["inat-26790"].data_source == "inaturalist"
    assert by_species["inat-42069"].is_threatened is True
    assert by_species["inat-42069"].is_reviewed_valid is False
    assert by_species["inat-48662"].is_reviewed_valid is False
    assert by_species["inat-52483"].taxon_group == "insects"


def test_obscured_and_threatened_geoprivacy_redacts_coords_and_place() -> None:
    obscured_row = _sample_inat_obs(
        obs_id=99,
        obscured=True,
        taxon_geoprivacy="obscured",
        threatened=True,
        lat=44.36891,
        lng=-78.32749,
    )
    obscured_row["place_guess"] = "42 Secret Road, Peterborough, ON"

    result = normalize_inaturalist_observations([obscured_row])
    assert len(result.observations) == 1
    obs = result.observations[0]
    assert obs.is_private_location is True
    assert obs.lat == 44.4
    assert obs.lng == -78.3
    assert obs.hotspot_name.startswith("Obscured Location (")
    serialized = json.dumps(obs.to_dict())
    assert "42 Secret Road" not in serialized
    assert "44.36891" not in serialized


async def test_fetch_ontario_inaturalist_5_calls_dedupes_and_handles_partial_failure() -> None:
    now = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
    expected_urls = build_inaturalist_query_urls(now_utc=now)
    seen_urls: list[str] = []

    shared_obs = _sample_inat_obs(
        obs_id=501,
        iconic="Aves",
        sci_name="Bubo scandiacus",
        common_name="Snowy Owl",
        taxon_id=20045,
        threatened=True,
    )
    mammal_obs = _sample_inat_obs(
        obs_id=502,
        iconic="Mammalia",
        sci_name="Lynx canadensis",
        common_name="Canada Lynx",
        taxon_id=41976,
    )

    async def mock_fetch_json(url: str, headers: dict[str, str]) -> Any:
        seen_urls.append(url)
        assert "User-Agent" in headers
        if url == expected_urls[0]:
            return {"results": [shared_obs]}
        if url == expected_urls[1]:
            return {"results": [mammal_obs]}
        if url == expected_urls[2]:
            raise RuntimeError("transient 502")
        if url == expected_urls[3]:
            return {"results": []}
        if url == expected_urls[4]:
            return {"results": [shared_obs]}
        raise AssertionError(f"Unexpected URL: {url}")

    result = await fetch_ontario_inaturalist_observations(mock_fetch_json, now_utc=now)
    assert len(seen_urls) == 5
    assert "threatened=true" in expected_urls[4]
    assert len(result.observations) == 2
    assert {obs.taxon_group for obs in result.observations} == {"birds", "mammals"}


def test_normalize_skips_rows_with_non_numeric_coordinates() -> None:
    bad = _sample_inat_obs(obs_id=7001)
    bad["geojson"] = {"type": "Point", "coordinates": [None, None]}
    bad.pop("location", None)
    good = _sample_inat_obs(obs_id=7002)

    result = normalize_inaturalist_observations([bad, good])

    assert result.skipped_count == 1
    assert [obs.confirmation_count for obs in result.observations] == [1]


def test_normalize_caps_future_date_only_timestamps_at_now() -> None:
    row = _sample_inat_obs(obs_id=7101)
    row["time_observed_at"] = None
    row["observed_on"] = "2026-12-04"
    morning_run = datetime(2026, 12, 4, 13, 0, tzinfo=UTC)

    result = normalize_inaturalist_observations([row], now_utc=morning_run)

    (obs,) = result.observations
    assert obs.last_seen_at == "2026-12-04T13:00:00+00:00"
    assert obs.first_seen_at == "2026-12-04T13:00:00+00:00"
