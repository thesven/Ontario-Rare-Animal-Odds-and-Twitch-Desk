"""Pure-Python batched Open-Meteo weather and wind telemetry client."""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping, Sequence
from typing import Any

from twitch_desk.config import (
    OPEN_METEO_FORECAST_URL,
    WEATHER_GRID_PRECISION,
    WEATHER_MAX_GRID_CELLS,
)
from twitch_desk.ebird import FetchJsonCallable
from twitch_desk.models import NormalizedObservation, WeatherContext

logger = logging.getLogger(__name__)

WeatherGridCell = tuple[float, float]

CARDINAL_DIRECTIONS: tuple[str, ...] = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")

_CURRENT_PARAMS = (
    "temperature_2m,precipitation,wind_speed_10m,wind_direction_10m,wind_gusts_10m,weather_code"
)

_WMO_DESCRIPTIONS: dict[int, str] = {
    0: "Clear",
    1: "Mostly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Fog",
    51: "Drizzle",
    53: "Drizzle",
    55: "Drizzle",
    56: "Freezing drizzle",
    57: "Freezing drizzle",
    61: "Rain",
    63: "Rain",
    65: "Rain",
    66: "Freezing rain",
    67: "Freezing rain",
    71: "Snow",
    73: "Snow",
    75: "Snow",
    77: "Snow",
    80: "Rain showers",
    81: "Rain showers",
    82: "Rain showers",
    85: "Snow showers",
    86: "Snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm",
    99: "Thunderstorm",
}

_PRECIP_LABEL_TOKENS = ("drizzle", "rain", "snow", "thunderstorm", "precipitation")


def _normalize_zero(value: float) -> float:
    return 0.0 if value == 0.0 else value


def _parse_finite_float(
    value: Any,
    *,
    name: str,
    min_val: float | None = None,
    max_val: float | None = None,
) -> float:
    if value is None or isinstance(value, bool):
        raise ValueError(f"{name} must be a finite float")
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite float") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{name} must be finite")
    if min_val is not None and parsed < min_val:
        raise ValueError(f"{name} must be >= {min_val}")
    if max_val is not None and parsed > max_val:
        raise ValueError(f"{name} must be <= {max_val}")
    return parsed


def quantize_weather_grid(lat: float, lng: float) -> WeatherGridCell:
    """Quantize a WGS84 coordinate pair to a 0.1-degree weather grid cell."""
    lat_val = _parse_finite_float(lat, name="lat", min_val=-90.0, max_val=90.0)
    lng_val = _parse_finite_float(lng, name="lng", min_val=-180.0, max_val=180.0)
    return (
        _normalize_zero(round(lat_val, WEATHER_GRID_PRECISION)),
        _normalize_zero(round(lng_val, WEATHER_GRID_PRECISION)),
    )


def deduplicate_weather_grid(
    coords: Sequence[tuple[float, float]],
    *,
    max_cells: int = WEATHER_MAX_GRID_CELLS,
) -> tuple[WeatherGridCell, ...]:
    """Deduplicate coordinates into ordered 0.1-degree grid cells up to max_cells."""
    if isinstance(max_cells, bool) or max_cells < 1:
        raise ValueError(f"max_cells must be >= 1, got {max_cells!r}")

    unique: list[WeatherGridCell] = []
    seen: set[WeatherGridCell] = set()
    for lat, lng in coords:
        cell = quantize_weather_grid(lat, lng)
        if cell in seen:
            continue
        seen.add(cell)
        unique.append(cell)
        if len(unique) == max_cells:
            break
    return tuple(unique)


def build_open_meteo_url(
    grid_cells: Sequence[WeatherGridCell],
    *,
    base_url: str = OPEN_METEO_FORECAST_URL,
) -> str:
    """Build a batched Open-Meteo current-conditions forecast URL for grid_cells."""
    if not grid_cells:
        raise ValueError("grid_cells must not be empty")
    lats = ",".join(f"{lat:.1f}" for lat, _ in grid_cells)
    lngs = ",".join(f"{lng:.1f}" for _, lng in grid_cells)
    return (
        f"{base_url}?latitude={lats}&longitude={lngs}&current={_CURRENT_PARAMS}&wind_speed_unit=kmh"
    )


def degrees_to_cardinal(degrees: float) -> str:
    """Convert meteorological wind direction in degrees to an 8-point cardinal string."""
    deg = _parse_finite_float(degrees, name="wind_direction_10m")
    normalized = deg % 360.0
    index = int((normalized + 22.5) // 45.0) % 8
    return CARDINAL_DIRECTIONS[index]


def _build_weather_summary(
    *,
    temperature_c: float,
    wind_speed_kmh: float,
    wind_gusts_kmh: float,
    wind_cardinal: str,
    precipitation_mm: float,
    weather_code: int | None,
) -> str:
    if weather_code is not None and weather_code in _WMO_DESCRIPTIONS:
        condition = _WMO_DESCRIPTIONS[weather_code]
    elif precipitation_mm >= 0.3:
        condition = "Precipitation"
    elif wind_gusts_kmh >= 35.0 or wind_speed_kmh >= 25.0:
        condition = "Windy"
    else:
        condition = "Fair"

    summary = f"{condition}, {temperature_c:.1f}°C, {wind_cardinal} {round(wind_speed_kmh)} km/h"
    if wind_gusts_kmh >= 25.0 or (wind_gusts_kmh - wind_speed_kmh) >= 10.0:
        summary += f" (gusts {round(wind_gusts_kmh)})"
    if precipitation_mm > 0.0 and not any(
        token in condition.lower() for token in _PRECIP_LABEL_TOKENS
    ):
        summary += f", {precipitation_mm:.1f} mm"
    return summary


def _parse_current_block(current: Mapping[str, Any]) -> WeatherContext:
    temperature_c = _normalize_zero(
        round(_parse_finite_float(current.get("temperature_2m"), name="temperature_2m"), 1)
    )
    wind_speed_kmh = _normalize_zero(
        round(
            _parse_finite_float(current.get("wind_speed_10m"), name="wind_speed_10m", min_val=0.0),
            1,
        )
    )

    raw_gusts = current.get("wind_gusts_10m")
    if raw_gusts is None:
        wind_gusts_kmh = wind_speed_kmh
    else:
        wind_gusts_kmh = _normalize_zero(
            round(_parse_finite_float(raw_gusts, name="wind_gusts_10m", min_val=0.0), 1)
        )

    raw_direction = current.get("wind_direction_10m")
    if raw_direction is None:
        if wind_speed_kmh == 0.0:
            wind_cardinal = "N"
        else:
            raise ValueError("wind_direction_10m must be a finite float")
    else:
        wind_cardinal = degrees_to_cardinal(raw_direction)

    raw_precip = current.get("precipitation")
    if raw_precip is None:
        precipitation_mm = 0.0
    else:
        precipitation_mm = _normalize_zero(
            round(_parse_finite_float(raw_precip, name="precipitation", min_val=0.0), 2)
        )

    raw_code = current.get("weather_code")
    weather_code = (
        raw_code if isinstance(raw_code, int) and not isinstance(raw_code, bool) else None
    )

    summary = _build_weather_summary(
        temperature_c=temperature_c,
        wind_speed_kmh=wind_speed_kmh,
        wind_gusts_kmh=wind_gusts_kmh,
        wind_cardinal=wind_cardinal,
        precipitation_mm=precipitation_mm,
        weather_code=weather_code,
    )

    return WeatherContext(
        temperature_c=temperature_c,
        wind_speed_kmh=wind_speed_kmh,
        wind_gusts_kmh=wind_gusts_kmh,
        wind_cardinal=wind_cardinal,
        precipitation_mm=precipitation_mm,
        summary=summary,
    )


def parse_open_meteo_payload(
    payload: Any,
    grid_cells: Sequence[WeatherGridCell],
) -> dict[WeatherGridCell, WeatherContext]:
    """Normalize a 1-location dict or N-location list Open-Meteo response by grid cell."""
    if isinstance(payload, Mapping):
        if payload.get("error") is True or "current" not in payload:
            logger.warning("Open-Meteo returned error or missing current block")
            return {}
        items: Sequence[Any] = [payload]
    elif isinstance(payload, list):
        items = payload
    else:
        logger.warning("Open-Meteo returned unexpected payload type=%s", type(payload).__name__)
        return {}

    parsed: dict[WeatherGridCell, WeatherContext] = {}
    for cell, item in zip(grid_cells, items, strict=False):
        if not isinstance(item, Mapping):
            logger.warning("Skipped non-mapping Open-Meteo item for cell=%s", cell)
            continue
        current = item.get("current")
        if not isinstance(current, Mapping):
            logger.warning("Skipped Open-Meteo item missing current block for cell=%s", cell)
            continue
        try:
            parsed[cell] = _parse_current_block(current)
        except ValueError as exc:
            logger.warning(
                "Skipped malformed Open-Meteo current block cell=%s reason=%s", cell, exc
            )
    return parsed


async def fetch_weather_for_grid_cells(
    coords: Sequence[tuple[float, float]],
    fetch_json: FetchJsonCallable,
    *,
    max_cells: int = WEATHER_MAX_GRID_CELLS,
    base_url: str = OPEN_METEO_FORECAST_URL,
) -> dict[WeatherGridCell, WeatherContext]:
    """Fetch current weather for deduplicated 0.1-degree grid cells in one HTTP call."""
    grid_cells = deduplicate_weather_grid(coords, max_cells=max_cells)
    if not grid_cells:
        return {}

    url = build_open_meteo_url(grid_cells, base_url=base_url)
    try:
        payload = await fetch_json(url, {"Accept": "application/json"})
    except Exception as exc:
        logger.warning("Open-Meteo fetch failed for %d grid cells: %s", len(grid_cells), exc)
        return {}

    return parse_open_meteo_payload(payload, grid_cells)


async def fetch_weather_for_observations(
    observations: Sequence[NormalizedObservation],
    fetch_json: FetchJsonCallable,
    *,
    max_cells: int = WEATHER_MAX_GRID_CELLS,
    base_url: str = OPEN_METEO_FORECAST_URL,
) -> dict[str, WeatherContext]:
    """Fetch batched weather telemetry for normalized observations keyed by alert_id."""
    if not observations:
        return {}

    coords = [(obs.lat, obs.lng) for obs in observations]
    cell_weather = await fetch_weather_for_grid_cells(
        coords,
        fetch_json,
        max_cells=max_cells,
        base_url=base_url,
    )
    if not cell_weather:
        return {}

    result: dict[str, WeatherContext] = {}
    for obs in observations:
        cell = quantize_weather_grid(obs.lat, obs.lng)
        if cell in cell_weather:
            result[obs.alert_id] = cell_weather[cell]
    return result
