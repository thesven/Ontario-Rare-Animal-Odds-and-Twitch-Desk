"""Unit tests for deterministic refind probability scoring and briefing gating."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from twitch_desk.config import BASE_REFIND_PRIOR, MAX_REFIND_PROBABILITY, MIN_REFIND_PROBABILITY
from twitch_desk.models import (
    FieldBriefing,
    NormalizedObservation,
    ProbabilityPoint,
    WeatherContext,
)
from twitch_desk.scoring import (
    PreviousAlertState,
    classify_rarity_tier,
    compute_trend,
    score_alert,
    score_observations_batch,
    should_generate_briefing,
)


def _make_obs(
    *,
    alert_id: str = "snwowl1:L123456",
    species_code: str = "snwowl1",
    common_name: str = "Snowy Owl",
    is_private_location: bool = False,
    first_seen_at: str = "2026-12-03T12:00:00+00:00",
    last_seen_at: str = "2026-12-03T12:00:00+00:00",
    confirmation_count: int = 1,
    observer_count: int = 1,
    is_reviewed_valid: bool = True,
) -> NormalizedObservation:
    return NormalizedObservation(
        alert_id=alert_id,
        species_code=species_code,
        common_name=common_name,
        scientific_name="Bubo scandiacus",
        hotspot_id=None if is_private_location else "L123456",
        hotspot_name="Private Location (Toronto)" if is_private_location else "Tommy Thompson Park",
        county_name="Toronto",
        ontario_region="Greater Toronto Area / York Region",
        lat=43.62,
        lng=-79.34,
        is_private_location=is_private_location,
        first_seen_at=first_seen_at,
        last_seen_at=last_seen_at,
        confirmation_count=confirmation_count,
        observer_count=observer_count,
        is_reviewed_valid=is_reviewed_valid,
    )


def _make_weather(
    *,
    wind_speed_kmh: float = 12.0,
    wind_gusts_kmh: float = 18.0,
    precipitation_mm: float = 0.0,
) -> WeatherContext:
    return WeatherContext(
        temperature_c=-1.0,
        wind_speed_kmh=wind_speed_kmh,
        wind_gusts_kmh=wind_gusts_kmh,
        wind_cardinal="NW",
        precipitation_mm=precipitation_mm,
        summary="Fair",
    )


def test_score_alert_reproduces_preclamp_sum_and_clamps() -> None:
    now = datetime(2026, 12, 3, 13, 0, tzinfo=UTC)
    obs = _make_obs(
        first_seen_at="2026-12-02T10:00:00+00:00",
        last_seen_at="2026-12-03T12:20:00+00:00",
        confirmation_count=6,
        observer_count=5,
        is_private_location=False,
    )
    calm = _make_weather(wind_speed_kmh=10.0, wind_gusts_kmh=15.0, precipitation_mm=0.0)
    result = score_alert(obs, now_utc=now, weather=calm)

    assert result.is_active is True
    assert result.alert is not None
    # 0.35 prior + 0.30 recency + 0.22 conf + 0.10 persist + 0.06 public + 0.04 calm = 1.07
    expected_unclamped = round(
        BASE_REFIND_PRIOR + sum(f.impact for f in result.alert.scoring_factors),
        4,
    )
    assert result.unclamped_probability == expected_unclamped == 1.07
    assert result.alert.refind_probability == MAX_REFIND_PROBABILITY == 0.95
    assert result.alert.implied_odds == "-1900"
    assert result.needs_briefing is True
    assert result.alert.trend_direction == "new"


def test_score_alert_lower_clamp_under_poor_conditions() -> None:
    now = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
    # 60h old (-0.12), private (-0.08), heavy precip (-0.08), high gusts (-0.08) -> -0.01 -> 0.05
    obs = _make_obs(
        first_seen_at="2026-12-01T06:00:00+00:00",
        last_seen_at="2026-12-01T06:00:00+00:00",
        is_private_location=True,
    )
    stormy = _make_weather(wind_speed_kmh=32.0, wind_gusts_kmh=52.0, precipitation_mm=4.2)
    result = score_alert(obs, now_utc=now, weather=stormy)

    assert result.is_active is True
    assert result.alert is not None
    assert result.unclamped_probability == -0.01
    assert result.alert.refind_probability == MIN_REFIND_PROBABILITY == 0.05
    assert result.alert.implied_odds == "+1900"


@pytest.mark.parametrize(
    ("hours_ago", "expected_impact"),
    [
        (0.5, 0.30),
        (2.0, 0.30),
        (5.5, 0.22),
        (12.0, 0.12),
        (30.0, 0.02),
        (60.0, -0.12),
    ],
)
def test_recency_tiers(hours_ago: float, expected_impact: float) -> None:
    now = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
    last_seen = (now - timedelta(hours=hours_ago)).isoformat()
    obs = _make_obs(first_seen_at=last_seen, last_seen_at=last_seen)
    result = score_alert(obs, now_utc=now)
    assert result.is_active is True
    assert result.alert is not None
    assert result.alert.scoring_factors[0].impact == expected_impact


def test_stale_alert_over_72_hours_is_excluded() -> None:
    now = datetime(2026, 12, 4, 12, 1, tzinfo=UTC)
    obs = _make_obs(
        first_seen_at="2026-12-01T12:00:00+00:00",
        last_seen_at="2026-12-01T12:00:00+00:00",
    )
    result = score_alert(obs, now_utc=now)
    assert result.is_active is False
    assert result.alert is None
    assert result.needs_briefing is False
    assert result.hours_since_last_seen > 72.0


def test_weather_moderate_modifiers_and_persistence_4h() -> None:
    now = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
    obs = _make_obs(
        first_seen_at="2026-12-03T10:00:00+00:00",
        last_seen_at="2026-12-03T15:00:00+00:00",
        confirmation_count=2,
        observer_count=2,
    )
    weather = _make_weather(wind_speed_kmh=20.0, wind_gusts_kmh=34.0, precipitation_mm=0.8)
    result = score_alert(obs, now_utc=now, weather=weather)

    assert result.is_active is True
    assert result.alert is not None
    labels_to_impacts = {f.label: f.impact for f in result.alert.scoring_factors}
    assert labels_to_impacts["2 checklists (2 observers)"] == 0.09
    assert labels_to_impacts["Sticking today"] == 0.05
    assert labels_to_impacts["Light precip (0.8 mm)"] == -0.03
    assert labels_to_impacts["Gusts 34 km/h"] == -0.04


def test_rarity_tier_classification() -> None:
    irruptive_obs = _make_obs(species_code="snwowl1", confirmation_count=6)
    mega_obs = _make_obs(species_code="varthr", confirmation_count=1, is_reviewed_valid=True)
    unreviewed_mega = _make_obs(
        species_code="gyrfal", confirmation_count=1, is_reviewed_valid=False
    )
    high_conf_notable = _make_obs(species_code="horgre", confirmation_count=5)
    standard_notable = _make_obs(species_code="horgre", confirmation_count=2)

    assert classify_rarity_tier(irruptive_obs) == "irruptive"
    assert classify_rarity_tier(mega_obs) == "mega"
    assert classify_rarity_tier(unreviewed_mega) == "notable"
    assert classify_rarity_tier(high_conf_notable) == "mega"
    assert classify_rarity_tier(standard_notable) == "notable"


def test_rarity_tier_ignores_confirmation_volume_for_inat_only_alerts() -> None:
    common_inat = replace(
        _make_obs(species_code="inat-6930", confirmation_count=6, is_reviewed_valid=False),
        data_source="inaturalist",
        taxon_group="birds",
    )
    merged = replace(common_inat, data_source="ebird+inat")

    assert classify_rarity_tier(common_inat) == "notable"
    assert classify_rarity_tier(merged) == "mega"


def test_trend_and_briefing_event_gate() -> None:
    now = datetime(2026, 12, 3, 18, 0, tzinfo=UTC)
    assert compute_trend(0.60, None) == ("new", 0.0)
    assert should_generate_briefing(0.60, None, now_utc=now) is True

    cached = FieldBriefing(
        headline="Cached",
        odds_rationale="Rationale",
        weather_and_habitat_notes="Weather",
        field_considerations="Ethics",
        generated_at="2026-12-03T15:00:00+00:00",
        is_fallback=False,
        model_name="gpt-4.1-mini",
    )
    prev = PreviousAlertState(
        refind_probability=0.55,
        briefing_probability=0.55,
        has_fallback_briefing=False,
        briefing_generated_at="2026-12-03T15:00:00+00:00",
        probability_history=(ProbabilityPoint("2026-12-03T15:00:00+00:00", 0.55),),
        cached_briefing=cached,
    )

    assert compute_trend(0.60, prev) == ("rising", 0.05)
    assert compute_trend(0.50, prev) == ("fading", -0.05)
    assert compute_trend(0.58, prev) == ("steady", 0.03)

    # Small shift (< 0.15) with real cached briefing does not re-trigger OpenAI
    assert should_generate_briefing(0.69, prev, now_utc=now) is False
    # Exact 0.15 boundary triggers OpenAI despite float representation
    assert should_generate_briefing(0.70, prev, now_utc=now) is True
    assert should_generate_briefing(0.40, prev, now_utc=now) is True

    # Fallback retry triggers only after 6h
    fallback_prev = PreviousAlertState(
        refind_probability=0.55,
        briefing_probability=0.55,
        has_fallback_briefing=True,
        briefing_generated_at="2026-12-03T13:00:00+00:00",
    )
    assert should_generate_briefing(0.55, fallback_prev, now_utc=now) is False
    assert (
        should_generate_briefing(
            0.55,
            fallback_prev,
            now_utc=datetime(2026, 12, 3, 19, 0, tzinfo=UTC),
        )
        is True
    )


def test_score_observations_batch_preserves_cached_briefing_and_ranks() -> None:
    now = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
    cached = FieldBriefing(
        headline="Existing note",
        odds_rationale="Steady presence.",
        weather_and_habitat_notes="Calm.",
        field_considerations="Stay on trails.",
        generated_at="2026-12-03T14:00:00+00:00",
        is_fallback=False,
        model_name="gpt-4.1-mini",
    )
    obs_high = _make_obs(
        alert_id="snwowl1:L1",
        last_seen_at="2026-12-03T14:30:00+00:00",
        confirmation_count=3,
        observer_count=2,
    )
    obs_low = _make_obs(
        alert_id="varthr:L2",
        species_code="varthr",
        common_name="Varied Thrush",
        last_seen_at="2026-12-02T20:00:00+00:00",
    )
    obs_stale = _make_obs(
        alert_id="gyrfal:L3",
        species_code="gyrfal",
        common_name="Gyrfalcon",
        last_seen_at="2026-11-29T12:00:00+00:00",
    )

    prev_map = {
        "snwowl1:L1": PreviousAlertState(
            refind_probability=0.80,
            briefing_probability=0.80,
            has_fallback_briefing=False,
            briefing_generated_at="2026-12-03T14:00:00+00:00",
            probability_history=(ProbabilityPoint("2026-12-03T14:00:00+00:00", 0.80),),
            cached_briefing=cached,
        )
    }

    results, ranked = score_observations_batch(
        [obs_low, obs_stale, obs_high],
        now_utc=now,
        previous_by_alert=prev_map,
    )
    assert len(results) == 3
    assert [a.alert_id for a in ranked] == ["snwowl1:L1", "varthr:L2"]
    assert ranked[0].briefing == cached
    assert len(ranked[0].probability_history) == 2


def test_multi_taxa_verification_and_weather_scoring() -> None:
    now = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)
    merged_bird = NormalizedObservation(
        alert_id="snwowl1:L1",
        species_code="snwowl1",
        common_name="Snowy Owl",
        scientific_name="Bubo scandiacus",
        hotspot_id="L1",
        hotspot_name="Tommy Thompson",
        county_name="Toronto",
        ontario_region="Greater Toronto Area / York Region",
        lat=43.62,
        lng=-79.34,
        is_private_location=False,
        first_seen_at="2026-12-03T14:00:00+00:00",
        last_seen_at="2026-12-03T14:30:00+00:00",
        taxon_group="birds",
        data_source="ebird+inat",
        is_threatened=True,
    )
    res_bird = score_alert(merged_bird, now_utc=now)
    assert res_bird.alert is not None
    assert res_bird.alert.rarity_tier == "irruptive"
    assert any(
        f.label == "Dual-verified (eBird + iNat)" and f.impact == 0.06
        for f in res_bird.alert.scoring_factors
    )

    amphibian = NormalizedObservation(
        alert_id="inat:26790:45.58:-78.37",
        species_code="inat-26790",
        common_name="Jefferson Salamander",
        scientific_name="Ambystoma jeffersonianum",
        hotspot_id=None,
        hotspot_name="Field Location (Algonquin / Muskoka)",
        county_name="",
        ontario_region="Algonquin / Muskoka",
        lat=45.58,
        lng=-78.37,
        is_private_location=False,
        first_seen_at="2026-12-03T14:00:00+00:00",
        last_seen_at="2026-12-03T14:30:00+00:00",
        is_reviewed_valid=True,
        taxon_group="amphibians",
        data_source="inaturalist",
        is_threatened=True,
    )
    damp_mild = WeatherContext(8.0, 10.0, 15.0, "SW", 1.2, "Light rain")
    res_amph = score_alert(amphibian, now_utc=now, weather=damp_mild)
    assert res_amph.alert is not None
    assert res_amph.alert.rarity_tier == "mega"
    labels = {f.label: f.impact for f in res_amph.alert.scoring_factors}
    assert labels["Research-grade ID"] == 0.04
    assert labels["Damp amphibian activity"] == 0.06

    insect = NormalizedObservation(
        alert_id="inat:47922:43.62:-79.34",
        species_code="inat-47922",
        common_name="Monarch",
        scientific_name="Danaus plexippus",
        hotspot_id=None,
        hotspot_name="Tommy Thompson",
        county_name="",
        ontario_region="Greater Toronto Area / York Region",
        lat=43.62,
        lng=-79.34,
        is_private_location=False,
        first_seen_at="2026-12-03T14:00:00+00:00",
        last_seen_at="2026-12-03T14:30:00+00:00",
        is_reviewed_valid=True,
        taxon_group="insects",
        data_source="inaturalist",
    )
    freezing = WeatherContext(-3.0, 12.0, 18.0, "NW", 0.0, "Clear")
    res_ins = score_alert(insect, now_utc=now, weather=freezing)
    assert res_ins.alert is not None
    assert any(
        f.label == "Below-freezing ectotherm penalty" and f.impact == -0.10
        for f in res_ins.alert.scoring_factors
    )
