"""Unit tests for cross-source eBird + iNaturalist bird merging."""

from __future__ import annotations

from dataclasses import replace

from twitch_desk.merge import (
    canonical_binomial,
    haversine_km,
    merge_wildlife_observations,
    select_inat_candidates,
    union_inat_carry_forward,
)
from twitch_desk.models import NormalizedObservation


def _obs(
    *,
    alert_id: str,
    sci_name: str,
    lat: float,
    lng: float,
    taxon_group: str = "birds",
    data_source: str = "ebird",
    is_private: bool = False,
    last_seen: str = "2026-12-03T14:00:00+00:00",
    photo_url: str | None = None,
    external_url: str | None = None,
    is_threatened: bool = False,
    is_reviewed_valid: bool = True,
) -> NormalizedObservation:
    return NormalizedObservation(
        alert_id=alert_id,
        species_code="sp1",
        common_name="Test Species",
        scientific_name=sci_name,
        hotspot_id=None if data_source == "inaturalist" or is_private else "L1",
        hotspot_name="Test Park",
        county_name="Toronto",
        ontario_region="Greater Toronto Area / York Region",
        lat=lat,
        lng=lng,
        is_private_location=is_private,
        first_seen_at="2026-12-03T12:00:00+00:00",
        last_seen_at=last_seen,
        confirmation_count=2,
        observer_count=1,
        is_reviewed_valid=is_reviewed_valid,
        taxon_group=taxon_group,  # type: ignore[arg-type]
        data_source=data_source,  # type: ignore[arg-type]
        is_threatened=is_threatened,
        photo_url=photo_url,
        photo_attribution="(c) Photographer" if photo_url else None,
        external_url=external_url,
    )


def test_canonical_binomial_and_haversine() -> None:
    assert canonical_binomial("Passerella iliaca iliaca") == "passerella iliaca"
    assert canonical_binomial("Bubo scandiacus") == "bubo scandiacus"
    assert canonical_binomial("Bubo") == ""
    assert canonical_binomial("Anas platyrhynchos \u00d7 rubripes") == ""
    assert canonical_binomial("Anas platyrhynchos x rubripes") == ""
    assert haversine_km(43.6215, -79.3365, 43.6250, -79.3340) < 0.6


def test_merge_combines_nearby_open_birds_and_preserves_standalone_taxa() -> None:
    eb_bird = _obs(
        alert_id="snwowl1:L1",
        sci_name="Bubo scandiacus",
        lat=43.6215,
        lng=-79.3365,
        data_source="ebird",
        external_url="https://ebird.org/hotspot/L1",
    )
    inat_bird_near = _obs(
        alert_id="inat:20045:43.62:-79.34",
        sci_name="Bubo scandiacus",
        lat=43.6240,
        lng=-79.3350,
        data_source="inaturalist",
        last_seen="2026-12-03T15:00:00+00:00",
        photo_url="https://inaturalist-open-data.s3.amazonaws.com/photos/9/medium.jpg",
        external_url="https://www.inaturalist.org/observations/999",
        is_threatened=True,
    )
    inat_bird_far = _obs(
        alert_id="inat:20045:44.00:-79.00",
        sci_name="Bubo scandiacus",
        lat=44.0000,
        lng=-79.0000,
        data_source="inaturalist",
    )
    inat_bird_obscured = _obs(
        alert_id="inat:20045:obs:43.6:-79.3",
        sci_name="Bubo scandiacus",
        lat=43.6215,
        lng=-79.3365,
        data_source="inaturalist",
        is_private=True,
    )
    inat_amphibian = _obs(
        alert_id="inat:26790:45.58:-78.37",
        sci_name="Ambystoma maculatum",
        lat=45.58,
        lng=-78.37,
        taxon_group="amphibians",
        data_source="inaturalist",
    )

    merged, count = merge_wildlife_observations(
        [eb_bird],
        [inat_bird_near, inat_bird_far, inat_bird_obscured, inat_amphibian],
        radius_km=1.0,
    )

    assert count == 1
    assert len(merged) == 4
    by_id = {obs.alert_id: obs for obs in merged}

    combined = by_id["snwowl1:L1"]
    assert combined.data_source == "ebird+inat"
    assert combined.confirmation_count == 4
    assert combined.observer_count == 2
    assert combined.is_threatened is True
    assert (
        combined.photo_url == "https://inaturalist-open-data.s3.amazonaws.com/photos/9/medium.jpg"
    )
    assert combined.external_url == "https://www.inaturalist.org/observations/999"
    assert "inat:20045:obs:43.6:-79.3" in by_id
    assert "inat:20045:44.00:-79.00" in by_id
    assert by_id["inat:26790:45.58:-78.37"].taxon_group == "amphibians"


def test_merge_with_needs_id_match_keeps_ebird_source_label() -> None:
    eb_bird = _obs(
        alert_id="snwowl1:L1",
        sci_name="Bubo scandiacus",
        lat=43.6215,
        lng=-79.3365,
        external_url="https://ebird.org/hotspot/L1",
        is_reviewed_valid=False,
    )
    inat_needs_id = _obs(
        alert_id="inat:20045:43.62:-79.34",
        sci_name="Bubo scandiacus",
        lat=43.6240,
        lng=-79.3350,
        data_source="inaturalist",
        photo_url="https://inaturalist-open-data.s3.amazonaws.com/photos/9/medium.jpg",
        external_url="https://www.inaturalist.org/observations/999",
        is_reviewed_valid=False,
    )

    merged, count = merge_wildlife_observations([eb_bird], [inat_needs_id], radius_km=1.0)

    assert count == 1
    (combined,) = merged
    assert combined.data_source == "ebird"
    assert combined.is_reviewed_valid is False
    assert combined.confirmation_count == 4
    assert combined.photo_url == inat_needs_id.photo_url
    assert combined.external_url == "https://ebird.org/hotspot/L1"


def test_union_carry_forward_keeps_absent_alerts_and_widens_collisions() -> None:
    carried_only = _obs(
        alert_id="inat:1:44.00:-79.00",
        sci_name="Lynx canadensis",
        lat=44.0,
        lng=-79.0,
        taxon_group="mammals",
        data_source="inaturalist",
        last_seen="2026-12-03T09:00:00+00:00",
    )
    carried_both = replace(
        _obs(
            alert_id="inat:2:45.00:-78.00",
            sci_name="Ambystoma maculatum",
            lat=45.0,
            lng=-78.0,
            taxon_group="amphibians",
            data_source="inaturalist",
            is_threatened=True,
        ),
        first_seen_at="2026-12-02T08:00:00+00:00",
        confirmation_count=5,
        observer_count=3,
    )
    fresh_both = replace(
        carried_both,
        first_seen_at="2026-12-03T13:00:00+00:00",
        last_seen_at="2026-12-03T16:00:00+00:00",
        confirmation_count=2,
        observer_count=4,
        is_threatened=False,
    )
    fresh_new = _obs(
        alert_id="inat:3:43.00:-80.00",
        sci_name="Danaus plexippus",
        lat=43.0,
        lng=-80.0,
        taxon_group="insects",
        data_source="inaturalist",
    )

    combined = union_inat_carry_forward([fresh_both, fresh_new], [carried_only, carried_both])
    by_id = {obs.alert_id: obs for obs in combined}

    assert set(by_id) == {carried_only.alert_id, carried_both.alert_id, fresh_new.alert_id}
    assert by_id[carried_only.alert_id] == carried_only
    widened = by_id[carried_both.alert_id]
    assert widened.first_seen_at == "2026-12-02T08:00:00+00:00"
    assert widened.last_seen_at == "2026-12-03T16:00:00+00:00"
    assert widened.confirmation_count == 5
    assert widened.observer_count == 4
    assert widened.is_threatened is True


def test_select_inat_candidates_ranks_and_never_drops_ebird() -> None:
    def inat(alert_id: str, **changes: object) -> NormalizedObservation:
        base = _obs(
            alert_id=alert_id,
            sci_name="Genus species",
            lat=44.0,
            lng=-79.0,
            data_source="inaturalist",
            is_reviewed_valid=False,
        )
        return replace(base, **changes)  # type: ignore[arg-type]

    ebird = _obs(alert_id="horgre:L1", sci_name="Podiceps auritus", lat=43.6, lng=-79.3)
    merged_alert = replace(ebird, alert_id="snwowl1:L2", data_source="ebird+inat")
    threatened = inat("inat:threatened", is_threatened=True, global_obs_count=90_000)
    rare = inat("inat:rare", global_obs_count=300)
    common_rg = inat("inat:common-rg", global_obs_count=90_000, is_reviewed_valid=True)
    common_new = inat(
        "inat:common-new", global_obs_count=90_000, last_seen_at="2026-12-03T15:00:00+00:00"
    )
    common_old = inat("inat:common-old", global_obs_count=90_000)
    unknown = inat("inat:unknown", global_obs_count=None)

    observations = [
        unknown,
        common_old,
        ebird,
        common_new,
        rare,
        merged_alert,
        common_rg,
        threatened,
    ]
    kept, capped = select_inat_candidates(observations, limit=4)

    kept_ids = [obs.alert_id for obs in kept]
    assert capped == 2
    assert kept_ids == [
        "horgre:L1",
        "inat:common-new",
        "inat:rare",
        "snwowl1:L2",
        "inat:common-rg",
        "inat:threatened",
    ]

    unchanged, none_capped = select_inat_candidates(observations, limit=10)
    assert none_capped == 0
    assert list(unchanged) == observations
