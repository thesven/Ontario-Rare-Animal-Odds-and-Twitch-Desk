"""Unit tests for pure-Python domain data contracts and CA-ON fixtures."""

import ast
import json
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from twitch_desk.config import BOARD_SCHEMA_VERSION, ONTARIO_REGIONS, REGION_CODE
from twitch_desk.models import (
    BoardAlert,
    BoardSnapshot,
    FieldBriefing,
    NormalizedObservation,
    ProbabilityPoint,
    ScoringFactor,
    WeatherContext,
)
from twitch_desk.regions import classify_ontario_region

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "ebird_ca_on_sample.json"


def _sample_alert(
    *,
    weather: WeatherContext | None = None,
    briefing: FieldBriefing | None = None,
) -> BoardAlert:
    return BoardAlert(
        alert_id="snwowl1:L123456",
        species_code="snwowl1",
        common_name="Snowy Owl",
        scientific_name="Bubo scandiacus",
        hotspot_id="L123456",
        hotspot_name="Tommy Thompson Park",
        county_name="Toronto",
        ontario_region="Greater Toronto Area / York Region",
        lat=43.6215,
        lng=-79.3365,
        is_private_location=False,
        rarity_tier="notable",
        first_seen_at="2026-12-03T11:15:00+00:00",
        last_seen_at="2026-12-03T13:50:00+00:00",
        confirmation_count=4,
        observer_count=3,
        refind_probability=0.78,
        implied_odds="-355",
        trend_direction="rising",
        probability_delta=0.12,
        probability_history=(
            ProbabilityPoint(
                recorded_at="2026-12-03T12:00:00+00:00",
                refind_probability=0.66,
            ),
            ProbabilityPoint(
                recorded_at="2026-12-03T14:30:00+00:00",
                refind_probability=0.78,
            ),
        ),
        scoring_factors=(
            ScoringFactor(label="Seen 40m ago", impact=0.28),
            ScoringFactor(label="4 checklists (3 observers)", impact=0.18),
        ),
        weather=weather,
        briefing=briefing,
    )


def test_board_snapshot_matches_canonical_schema() -> None:
    weather = WeatherContext(
        temperature_c=-1.5,
        wind_speed_kmh=22.0,
        wind_gusts_kmh=38.0,
        wind_cardinal="NW",
        precipitation_mm=0.0,
        summary="Clear/Overcast, -1.5°C, NW 22 km/h (gusts 38)",
    )
    briefing = FieldBriefing(
        headline="Multiple confirmations keep Snowy Owl odds strong on the Spit.",
        odds_rationale="Four independent checklists indicate the bird is loafing near the endspit.",
        weather_and_habitat_notes="NW gusts at 38 km/h favor open-lakefront breakwater perches.",
        field_considerations="Maintain at least 50m distance and stay on main gravel trails.",
        generated_at="2026-12-03T14:30:00+00:00",
        is_fallback=False,
        model_name="gpt-4.1-mini",
    )
    snapshot = BoardSnapshot(
        generated_at="2026-12-03T14:30:00+00:00",
        status="live",
        message="1 active notable alert across Ontario.",
        alerts=(_sample_alert(weather=weather, briefing=briefing),),
    )

    payload = snapshot.to_dict()
    assert set(payload.keys()) == {
        "schema_version",
        "region",
        "generated_at",
        "status",
        "message",
        "regions",
        "taxon_groups",
        "alerts",
    }
    assert payload["schema_version"] == BOARD_SCHEMA_VERSION == 2
    assert payload["region"] == REGION_CODE
    assert payload["status"] == "live"
    assert payload["regions"] == list(ONTARIO_REGIONS)

    alert_dict = payload["alerts"][0]
    assert set(alert_dict.keys()) == {
        "alert_id",
        "species_code",
        "common_name",
        "scientific_name",
        "hotspot_id",
        "hotspot_name",
        "county_name",
        "ontario_region",
        "lat",
        "lng",
        "is_private_location",
        "rarity_tier",
        "first_seen_at",
        "last_seen_at",
        "confirmation_count",
        "observer_count",
        "refind_probability",
        "implied_odds",
        "trend_direction",
        "probability_delta",
        "probability_history",
        "scoring_factors",
        "weather",
        "briefing",
        "taxon_group",
        "data_source",
        "is_threatened",
        "photo_url",
        "photo_attribution",
        "external_url",
        "hard_to_find",
    }
    assert alert_dict["weather"] == weather.to_dict()
    assert alert_dict["briefing"] == {
        "headline": briefing.headline,
        "odds_rationale": briefing.odds_rationale,
        "weather_and_habitat_notes": briefing.weather_and_habitat_notes,
        "field_considerations": briefing.field_considerations,
        "is_fallback": False,
        "generated_at": "2026-12-03T14:30:00+00:00",
    }
    assert "model_name" not in alert_dict["briefing"]
    assert briefing.to_storage_dict()["model_name"] == "gpt-4.1-mini"

    round_tripped = json.loads(snapshot.to_json())
    assert round_tripped == payload


def test_board_alert_allows_none_weather_and_briefing() -> None:
    alert = _sample_alert(weather=None, briefing=None)
    payload = alert.to_dict()
    assert payload["weather"] is None
    assert payload["briefing"] is None


def test_value_objects_round_trip_and_immutability() -> None:
    factor = ScoringFactor.from_dict({"label": "Public hotspot", "impact": 0.06})
    assert factor.to_dict() == {"label": "Public hotspot", "impact": 0.06}

    weather = WeatherContext.from_dict(
        {
            "temperature_c": 2.5,
            "wind_speed_kmh": 12.0,
            "wind_gusts_kmh": 18.0,
            "wind_cardinal": "W",
            "precipitation_mm": 0.0,
            "summary": "Clear, 2.5°C, W 12 km/h",
        }
    )
    assert weather.to_dict()["wind_cardinal"] == "W"

    obs = NormalizedObservation(
        alert_id="snwowl1:L123456",
        species_code="snwowl1",
        common_name="Snowy Owl",
        scientific_name="Bubo scandiacus",
        hotspot_id="L123456",
        hotspot_name="Tommy Thompson Park",
        county_name="Toronto",
        ontario_region="Greater Toronto Area / York Region",
        lat=43.6215,
        lng=-79.3365,
        is_private_location=False,
        first_seen_at="2026-12-03T13:15:00+00:00",
        last_seen_at="2026-12-03T14:05:00+00:00",
        confirmation_count=2,
        observer_count=2,
        is_reviewed_valid=True,
        how_many=1,
    )
    assert obs.to_dict()["how_many"] == 1

    with pytest.raises(FrozenInstanceError):
        obs.confirmation_count = 3  # type: ignore[misc]


@pytest.mark.parametrize(
    ("overrides", "pattern"),
    [
        ({"refind_probability": 1.05}, "refind_probability"),
        ({"refind_probability": float("nan")}, "finite float"),
        ({"ontario_region": "Unknown Region"}, "ontario_region"),
        ({"lat": 91.0}, "lat"),
        ({"lng": -181.0}, "lng"),
        ({"confirmation_count": 0}, "confirmation_count"),
        ({"observer_count": 0}, "observer_count"),
    ],
)
def test_board_alert_validation(overrides: dict[str, object], pattern: str) -> None:
    base = _sample_alert()
    kwargs = {
        "alert_id": base.alert_id,
        "species_code": base.species_code,
        "common_name": base.common_name,
        "scientific_name": base.scientific_name,
        "hotspot_id": base.hotspot_id,
        "hotspot_name": base.hotspot_name,
        "county_name": base.county_name,
        "ontario_region": base.ontario_region,
        "lat": base.lat,
        "lng": base.lng,
        "is_private_location": base.is_private_location,
        "rarity_tier": base.rarity_tier,
        "first_seen_at": base.first_seen_at,
        "last_seen_at": base.last_seen_at,
        "confirmation_count": base.confirmation_count,
        "observer_count": base.observer_count,
        "refind_probability": base.refind_probability,
        "implied_odds": base.implied_odds,
        "trend_direction": base.trend_direction,
        "probability_delta": base.probability_delta,
    }
    kwargs.update(overrides)
    with pytest.raises(ValueError, match=pattern):
        BoardAlert(**kwargs)  # type: ignore[arg-type]


def test_ebird_ca_on_sample_fixture_coverage() -> None:
    records = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert len(records) >= 6

    regions = {
        classify_ontario_region(
            subnational2_code=rec["subnational2Code"],
            subnational2_name=rec["subnational2Name"],
            lat=rec["lat"],
            lng=rec["lng"],
        )
        for rec in records
    }
    assert regions == set(ONTARIO_REGIONS)
    assert any(rec["locationPrivate"] is True for rec in records)
    assert any(rec["obsValid"] is False and rec["obsReviewed"] is False for rec in records)

    pair_keys = [(rec["speciesCode"], rec["locId"]) for rec in records]
    assert len(pair_keys) > len(set(pair_keys))


def test_domain_modules_have_no_worker_runtime_imports() -> None:
    for forbidden in ("workers", "js", "pyodide"):
        if forbidden == "workers" and "workers" in sys.modules:
            # test_entry stubs workers in the shared pytest process; verify domain source directly.
            continue
        assert forbidden not in sys.modules

    src_dir = Path(__file__).resolve().parent.parent / "src" / "twitch_desk"
    forbidden_roots = {"workers", "js", "pyodide"}
    for py_file in src_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden_roots
            elif isinstance(node, ast.ImportFrom) and node.module is not None:
                assert node.module.split(".")[0] not in forbidden_roots
