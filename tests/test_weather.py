"""Unit tests for batched Open-Meteo weather and wind telemetry client."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pytest

from twitch_desk.config import OPEN_METEO_FORECAST_URL
from twitch_desk.ebird import normalize_ebird_observations
from twitch_desk.models import NormalizedObservation, WeatherContext
from twitch_desk.weather import (
    build_open_meteo_url,
    deduplicate_weather_grid,
    degrees_to_cardinal,
    fetch_weather_for_grid_cells,
    fetch_weather_for_observations,
    parse_open_meteo_payload,
    quantize_weather_grid,
)

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "ebird_ca_on_sample.json"


def _make_observation(alert_id: str, lat: float, lng: float) -> NormalizedObservation:
    return NormalizedObservation(
        alert_id=alert_id,
        species_code="snwowl1",
        common_name="Snowy Owl",
        scientific_name="Bubo scandiacus",
        hotspot_id="L123456",
        hotspot_name="Toronto Waterfront",
        county_name="Toronto",
        ontario_region="Greater Toronto Area / York Region",
        lat=lat,
        lng=lng,
        is_private_location=False,
        first_seen_at="2026-12-03T13:00:00+00:00",
        last_seen_at="2026-12-03T14:00:00+00:00",
    )


async def test_fetch_weather_for_observations_empty_makes_zero_http_calls() -> None:
    calls: list[str] = []

    async def fake_fetch_json(url: str, headers: dict[str, str]) -> Any:
        calls.append(url)
        return {}

    result = await fetch_weather_for_observations([], fake_fetch_json)
    assert result == {}
    assert calls == []


async def test_nearby_waterfront_observations_collapse_to_single_grid_call() -> None:
    observations = [
        _make_observation("snwowl1:L1", 43.6215, -79.3365),
        _make_observation("varthr:L2", 43.6380, -79.3412),
        _make_observation("gyrfal:L3", 43.5910, -79.3290),
    ]
    calls: list[tuple[str, dict[str, str]]] = []

    async def fake_fetch_json(url: str, headers: dict[str, str]) -> Any:
        calls.append((url, headers))
        # Open-Meteo returns a single JSON object (dict) when 1 coordinate is requested,
        # with model-shifted coordinates that must match positionally rather than by re-rounding.
        return {
            "latitude": 43.6241,
            "longitude": -79.3512,
            "current": {
                "temperature_2m": -1.5,
                "precipitation": 0.0,
                "wind_speed_10m": 22.0,
                "wind_direction_10m": 315.0,
                "wind_gusts_10m": 38.0,
                "weather_code": 3,
            },
        }

    result = await fetch_weather_for_observations(observations, fake_fetch_json)

    assert len(calls) == 1
    request_url, request_headers = calls[0]
    assert request_url.startswith(f"{OPEN_METEO_FORECAST_URL}?")
    assert "latitude=43.6&longitude=-79.3" in request_url
    assert "wind_speed_unit=kmh" in request_url
    assert request_headers == {"Accept": "application/json"}

    assert set(result.keys()) == {"snwowl1:L1", "varthr:L2", "gyrfal:L3"}
    expected = WeatherContext(
        temperature_c=-1.5,
        wind_speed_kmh=22.0,
        wind_gusts_kmh=38.0,
        wind_cardinal="NW",
        precipitation_mm=0.0,
        summary="Overcast, -1.5°C, NW 22 km/h (gusts 38)",
    )
    for obs in observations:
        assert result[obs.alert_id] == expected


async def test_fetch_weather_caps_unique_grid_cells_at_max_cells() -> None:
    observations = [
        _make_observation(f"sp:{idx}", 42.0 + (idx // 10) * 0.2, -82.0 + (idx % 10) * 0.2)
        for idx in range(100)
    ]
    calls: list[str] = []

    async def fake_fetch_json(url: str, headers: dict[str, str]) -> Any:
        calls.append(url)
        return [
            {
                "latitude": 42.0,
                "longitude": -82.0,
                "current": {
                    "temperature_2m": 1.0,
                    "precipitation": 0.0,
                    "wind_speed_10m": 10.0,
                    "wind_direction_10m": 180.0,
                    "wind_gusts_10m": 14.0,
                    "weather_code": 0,
                },
            }
            for _ in range(80)
        ]

    result = await fetch_weather_for_observations(observations, fake_fetch_json, max_cells=80)

    assert len(calls) == 1
    lat_param = calls[0].split("latitude=", maxsplit=1)[1].split("&", maxsplit=1)[0]
    assert len(lat_param.split(",")) == 80
    assert len(result) == 80
    assert "sp:0" in result
    assert "sp:79" in result
    assert "sp:80" not in result


async def test_multi_location_open_meteo_response_with_sample_fixture() -> None:
    raw_records = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    ingest = normalize_ebird_observations(raw_records)
    grid_cells = deduplicate_weather_grid([(obs.lat, obs.lng) for obs in ingest.observations])
    assert len(grid_cells) == 9

    async def fake_fetch_json(url: str, headers: dict[str, str]) -> Any:
        return [
            {
                "latitude": lat + 0.02,
                "longitude": lng - 0.02,
                "current": {
                    "temperature_2m": -3.0 + idx,
                    "precipitation": 0.6 if idx == 0 else 0.0,
                    "wind_speed_10m": 15.0 + idx,
                    "wind_direction_10m": (idx * 45) % 360,
                    "wind_gusts_10m": 25.0 + idx,
                    "weather_code": 71 if idx == 0 else 2,
                },
            }
            for idx, (lat, lng) in enumerate(grid_cells)
        ]

    weather_by_alert = await fetch_weather_for_observations(ingest.observations, fake_fetch_json)
    assert len(weather_by_alert) == len(ingest.observations)
    first_alert = ingest.observations[0]
    first_weather = weather_by_alert[first_alert.alert_id]
    assert first_weather.wind_cardinal == "N"
    assert first_weather.precipitation_mm == 0.6
    assert "Snow" in first_weather.summary


def test_parse_open_meteo_payload_skips_corrupt_item_and_preserves_siblings() -> None:
    cells = [(43.6, -79.3), (45.4, -75.9)]
    payload = [
        {"latitude": 43.6, "longitude": -79.3, "current": {"temperature_2m": "bad"}},
        {
            "latitude": 45.4,
            "longitude": -75.9,
            "current": {
                "temperature_2m": -5.0,
                "precipitation": 0.0,
                "wind_speed_10m": 0.0,
                "wind_direction_10m": None,
                "wind_gusts_10m": None,
                "weather_code": 0,
            },
        },
    ]

    parsed = parse_open_meteo_payload(payload, cells)
    assert list(parsed.keys()) == [(45.4, -75.9)]
    ctx = parsed[(45.4, -75.9)]
    assert ctx.wind_cardinal == "N"
    assert ctx.wind_gusts_kmh == 0.0
    assert ctx.summary == "Clear, -5.0°C, N 0 km/h"


def test_quantize_and_url_avoid_negative_zero() -> None:
    cell = quantize_weather_grid(-0.02, -0.02)
    assert cell == (0.0, 0.0)
    url = build_open_meteo_url([cell])
    assert "latitude=0.0&longitude=0.0" in url


@pytest.mark.parametrize(
    ("degrees", "expected"),
    [
        (0.0, "N"),
        (22.4, "N"),
        (22.5, "NE"),
        (45.0, "NE"),
        (67.5, "E"),
        (90.0, "E"),
        (135.0, "SE"),
        (180.0, "S"),
        (225.0, "SW"),
        (270.0, "W"),
        (315.0, "NW"),
        (337.4, "NW"),
        (337.5, "N"),
        (360.0, "N"),
        (-45.0, "NW"),
    ],
)
def test_degrees_to_cardinal_compass_boundaries(degrees: float, expected: str) -> None:
    assert degrees_to_cardinal(degrees) == expected


@pytest.mark.parametrize("bad_deg", [True, float("nan"), float("inf"), "north", None])
def test_degrees_to_cardinal_rejects_invalid_values(bad_deg: Any) -> None:
    with pytest.raises(ValueError):
        degrees_to_cardinal(bad_deg)


def test_summary_fallback_labels_when_weather_code_unknown() -> None:
    cells = [(43.6, -79.3), (44.1, -76.6)]
    payload = [
        {
            "current": {
                "temperature_2m": 4.2,
                "precipitation": 1.4,
                "wind_speed_10m": 12.0,
                "wind_direction_10m": 200.0,
                "wind_gusts_10m": 18.0,
                "weather_code": 999,
            }
        },
        {
            "current": {
                "temperature_2m": 1.0,
                "precipitation": 0.2,
                "wind_speed_10m": 28.0,
                "wind_direction_10m": 270.0,
                "wind_gusts_10m": 42.0,
            }
        },
    ]

    parsed = parse_open_meteo_payload(payload, cells)
    assert parsed[(43.6, -79.3)].summary == "Precipitation, 4.2°C, S 12 km/h"
    assert parsed[(44.1, -76.6)].summary == "Windy, 1.0°C, W 28 km/h (gusts 42), 0.2 mm"


@pytest.mark.parametrize(
    "failure",
    [
        TimeoutError("request timed out"),
        RuntimeError("HTTP 503 Service Unavailable"),
        ValueError("invalid JSON"),
        {"error": True, "reason": "invalid latitude"},
        None,
        "<html>502 Bad Gateway</html>",
    ],
)
async def test_fetch_weather_returns_empty_mapping_on_upstream_failures(
    failure: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def fake_fetch_json(url: str, headers: dict[str, str]) -> Any:
        if isinstance(failure, Exception):
            raise failure
        return failure

    with caplog.at_level(logging.WARNING, logger="twitch_desk.weather"):
        result = await fetch_weather_for_grid_cells([(43.6, -79.3)], fake_fetch_json)

    assert result == {}
    assert len(caplog.records) >= 1
