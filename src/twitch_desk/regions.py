"""Deterministic Ontario sub-region classifier and map bounding boxes."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

RegionBounds = tuple[float, float, float, float]

ONTARIO_BOUNDS: RegionBounds = (41.67, -95.16, 56.86, -74.32)

REGION_BOUNDS: dict[str, RegionBounds] = {
    "Greater Toronto Area / York Region": (43.30, -80.16, 44.52, -78.39),
    "Southwestern Ontario": (41.67, -83.15, 45.30, -78.90),
    "Algonquin / Muskoka": (44.10, -80.60, 46.45, -77.30),
    "Eastern Ontario": (43.75, -78.95, 46.35, -74.32),
    "Northern Ontario": (45.55, -95.16, 56.86, -79.00),
}

_GTA_YORK = "Greater Toronto Area / York Region"
_SOUTHWESTERN = "Southwestern Ontario"
_ALGONQUIN_MUSKOKA = "Algonquin / Muskoka"
_EASTERN = "Eastern Ontario"
_NORTHERN = "Northern Ontario"

_ADMIN_PREFIXES: tuple[str, ...] = (
    "regional municipality of ",
    "united counties of ",
    "district municipality of ",
    "municipality of ",
    "city of ",
    "county of ",
    "district of ",
)

_ADMIN_SUFFIXES: tuple[str, ...] = (
    " district municipality",
    " regional municipality",
    " united counties",
    " municipality",
    " county",
    " district",
    " region",
)


@dataclass(frozen=True, slots=True)
class _DivisionSpec:
    canonical_name: str
    ontario_region: str
    codes: tuple[str, ...]
    aliases: tuple[str, ...] = ()


_DIVISION_SPECS: tuple[_DivisionSpec, ...] = (
    # Greater Toronto Area / York Region
    _DivisionSpec("Toronto", _GTA_YORK, ("CA-ON-TO",)),
    _DivisionSpec("York", _GTA_YORK, ("CA-ON-YO",)),
    _DivisionSpec("Peel", _GTA_YORK, ("CA-ON-PL",)),
    _DivisionSpec("Durham", _GTA_YORK, ("CA-ON-DR",)),
    _DivisionSpec("Halton", _GTA_YORK, ("CA-ON-HT",)),
    # Southwestern Ontario
    _DivisionSpec(
        "Hamilton", _SOUTHWESTERN, ("CA-ON-HA", "CA-ON-HW", "CA-ON-HM"), ("hamilton wentworth",)
    ),
    _DivisionSpec("Niagara", _SOUTHWESTERN, ("CA-ON-NI", "CA-ON-NG")),
    _DivisionSpec("Haldimand", _SOUTHWESTERN, ("CA-ON-HD",)),
    _DivisionSpec("Norfolk", _SOUTHWESTERN, ("CA-ON-NF",)),
    _DivisionSpec("Haldimand-Norfolk", _SOUTHWESTERN, ("CA-ON-HN",), ("haldimand norfolk",)),
    _DivisionSpec("Brant", _SOUTHWESTERN, ("CA-ON-BN", "CA-ON-BR"), ("brantford",)),
    _DivisionSpec("Waterloo", _SOUTHWESTERN, ("CA-ON-WT",)),
    _DivisionSpec("Wellington", _SOUTHWESTERN, ("CA-ON-WL",)),
    _DivisionSpec("Dufferin", _SOUTHWESTERN, ("CA-ON-DF", "CA-ON-DU")),
    _DivisionSpec("Oxford", _SOUTHWESTERN, ("CA-ON-OX",)),
    _DivisionSpec("Perth", _SOUTHWESTERN, ("CA-ON-PT",)),
    _DivisionSpec("Middlesex", _SOUTHWESTERN, ("CA-ON-MI",)),
    _DivisionSpec("Elgin", _SOUTHWESTERN, ("CA-ON-EL",)),
    _DivisionSpec(
        "Chatham-Kent", _SOUTHWESTERN, ("CA-ON-KT", "CA-ON-CK"), ("chatham kent", "kent")
    ),
    _DivisionSpec("Essex", _SOUTHWESTERN, ("CA-ON-ES",)),
    _DivisionSpec("Lambton", _SOUTHWESTERN, ("CA-ON-LM",)),
    _DivisionSpec("Huron", _SOUTHWESTERN, ("CA-ON-HU",)),
    _DivisionSpec("Bruce", _SOUTHWESTERN, ("CA-ON-BC",)),
    _DivisionSpec("Grey", _SOUTHWESTERN, ("CA-ON-GR",)),
    # Algonquin / Muskoka
    _DivisionSpec("Muskoka", _ALGONQUIN_MUSKOKA, ("CA-ON-MU",)),
    _DivisionSpec("Haliburton", _ALGONQUIN_MUSKOKA, ("CA-ON-HB", "CA-ON-HL")),
    _DivisionSpec("Parry Sound", _ALGONQUIN_MUSKOKA, ("CA-ON-PS",)),
    _DivisionSpec("Nipissing", _ALGONQUIN_MUSKOKA, ("CA-ON-NP",)),
    _DivisionSpec("Simcoe", _ALGONQUIN_MUSKOKA, ("CA-ON-SC",)),
    _DivisionSpec("Kawartha Lakes", _ALGONQUIN_MUSKOKA, ("CA-ON-VI", "CA-ON-KL"), ("victoria",)),
    # Eastern Ontario
    _DivisionSpec("Ottawa", _EASTERN, ("CA-ON-OT",)),
    _DivisionSpec("Peterborough", _EASTERN, ("CA-ON-PB",)),
    _DivisionSpec("Northumberland", _EASTERN, ("CA-ON-NU",)),
    _DivisionSpec("Prince Edward", _EASTERN, ("CA-ON-PE",)),
    _DivisionSpec("Hastings", _EASTERN, ("CA-ON-HS",)),
    _DivisionSpec("Lennox and Addington", _EASTERN, ("CA-ON-LA",)),
    _DivisionSpec("Frontenac", _EASTERN, ("CA-ON-FR",)),
    _DivisionSpec("Leeds and Grenville", _EASTERN, ("CA-ON-LG",)),
    _DivisionSpec("Lanark", _EASTERN, ("CA-ON-LN",)),
    _DivisionSpec("Renfrew", _EASTERN, ("CA-ON-RN",)),
    _DivisionSpec("Prescott and Russell", _EASTERN, ("CA-ON-PR",)),
    _DivisionSpec("Stormont, Dundas and Glengarry", _EASTERN, ("CA-ON-SD",)),
    # Northern Ontario
    _DivisionSpec("Algoma", _NORTHERN, ("CA-ON-AL",)),
    _DivisionSpec("Cochrane", _NORTHERN, ("CA-ON-CO",)),
    _DivisionSpec("Kenora", _NORTHERN, ("CA-ON-KR", "CA-ON-KE")),
    _DivisionSpec("Manitoulin", _NORTHERN, ("CA-ON-MA",)),
    _DivisionSpec("Rainy River", _NORTHERN, ("CA-ON-RR",)),
    _DivisionSpec("Sudbury", _NORTHERN, ("CA-ON-SU", "CA-ON-SB")),
    _DivisionSpec("Greater Sudbury", _NORTHERN, ("CA-ON-GS",)),
    _DivisionSpec("Thunder Bay", _NORTHERN, ("CA-ON-TB",)),
    _DivisionSpec("Timiskaming", _NORTHERN, ("CA-ON-TI",)),
)


def _normalize_division_name(raw_name: str) -> str:
    cleaned = raw_name.strip().lower().replace("&", " and ")
    cleaned = re.sub(r"[,.\-/]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    for prefix in _ADMIN_PREFIXES:
        if cleaned.startswith(prefix):
            cleaned = cleaned[len(prefix) :].strip()
            break
    for suffix in _ADMIN_SUFFIXES:
        if cleaned.endswith(suffix):
            cleaned = cleaned[: -len(suffix)].strip()
            break
    return cleaned


def _normalize_division_code(raw_code: str) -> str:
    return raw_code.strip().upper().replace(".", "-")


_CODE_TO_REGION: dict[str, str] = {}
_CODE_TO_CANONICAL_NAME: dict[str, str] = {}
_NAME_TO_REGION: dict[str, str] = {}

for _spec in _DIVISION_SPECS:
    for _code in _spec.codes:
        _CODE_TO_REGION[_code] = _spec.ontario_region
        _CODE_TO_CANONICAL_NAME[_code] = _spec.canonical_name
    _NAME_TO_REGION[_normalize_division_name(_spec.canonical_name)] = _spec.ontario_region
    for _alias in _spec.aliases:
        _NAME_TO_REGION[_normalize_division_name(_alias)] = _spec.ontario_region


def resolve_county_name(
    *,
    subnational2_code: str | None = None,
    subnational2_name: str | None = None,
) -> str:
    """Return a clean Ontario county or census division display name."""
    if subnational2_name is not None:
        cleaned_name = subnational2_name.strip()
        if cleaned_name:
            return cleaned_name
    if subnational2_code is not None:
        normalized_code = _normalize_division_code(subnational2_code)
        if normalized_code in _CODE_TO_CANONICAL_NAME:
            return _CODE_TO_CANONICAL_NAME[normalized_code]
    return ""


def classify_region_by_coords(lat: float, lng: float) -> str:
    """Fallback Ontario sub-region classification using WGS84 bounding boxes."""
    if not (math.isfinite(lat) and math.isfinite(lng)):
        raise ValueError(f"Coordinates must be finite, got lat={lat!r}, lng={lng!r}")
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lng <= 180.0):
        raise ValueError(f"Coordinates out of range, got lat={lat!r}, lng={lng!r}")

    if lat >= 46.35 or lng <= -83.5 or (lat >= 45.55 and lng <= -80.55):
        return _NORTHERN
    if 44.45 <= lat < 46.35 and -80.55 <= lng <= -77.55:
        return _ALGONQUIN_MUSKOKA
    if 43.32 <= lat < 44.45 and -80.02 <= lng <= -78.45:
        return _GTA_YORK
    if lng > -78.45:
        return _EASTERN
    return _SOUTHWESTERN


def classify_ontario_region(
    *,
    subnational2_code: str | None = None,
    subnational2_name: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Classify an Ontario observation into one of the five PRD sub-regions."""
    if subnational2_name is not None:
        normalized_name = _normalize_division_name(subnational2_name)
        if normalized_name in _NAME_TO_REGION:
            return _NAME_TO_REGION[normalized_name]

    if subnational2_code is not None:
        normalized_code = _normalize_division_code(subnational2_code)
        if normalized_code in _CODE_TO_REGION:
            return _CODE_TO_REGION[normalized_code]

    if lat is not None and lng is not None:
        return classify_region_by_coords(lat, lng)

    raise ValueError(
        "Unable to classify Ontario region: unrecognized county metadata and missing coordinates"
    )
