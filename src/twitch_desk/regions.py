"""Deterministic Ontario sub-region classifier and map bounding boxes."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

RegionBounds = tuple[float, float, float, float]

ONTARIO_BOUNDS: RegionBounds = (41.67, -95.16, 56.86, -74.32)

_GTA_YORK = "Greater Toronto Area / York Region"
_HAMILTON_NIAGARA = "Hamilton & Niagara"
_SOUTHWESTERN = "Southwestern Ontario"
_BRUCE_GREY_HURON_WATERLOO = "Bruce-Grey & Huron-Waterloo"
_ALGONQUIN_MUSKOKA = "Algonquin / Muskoka"
_KINGSTON_LAKE_ONTARIO_EAST = "Kingston & Lake Ontario East"
_OTTAWA_VALLEY_EASTERN = "Ottawa Valley & Eastern Ontario"
_NORTHEASTERN = "Northeastern Ontario"
_NORTHWESTERN = "Northwestern Ontario"

REGION_BOUNDS: dict[str, RegionBounds] = {
    _GTA_YORK: (43.30, -80.16, 44.52, -78.39),
    _HAMILTON_NIAGARA: (42.78, -80.62, 43.48, -78.88),
    _SOUTHWESTERN: (41.67, -83.15, 43.40, -80.00),
    _BRUCE_GREY_HURON_WATERLOO: (43.25, -81.85, 45.35, -79.90),
    _ALGONQUIN_MUSKOKA: (44.10, -80.60, 46.45, -77.50),
    _KINGSTON_LAKE_ONTARIO_EAST: (43.75, -78.65, 45.30, -76.20),
    _OTTAWA_VALLEY_EASTERN: (44.35, -77.90, 46.30, -74.32),
    _NORTHEASTERN: (45.50, -85.60, 56.86, -79.45),
    _NORTHWESTERN: (48.00, -95.16, 56.86, -85.20),
}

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
    # Hamilton & Niagara
    _DivisionSpec(
        "Hamilton",
        _HAMILTON_NIAGARA,
        ("CA-ON-HA", "CA-ON-HW", "CA-ON-HM"),
        ("hamilton wentworth",),
    ),
    _DivisionSpec("Niagara", _HAMILTON_NIAGARA, ("CA-ON-NI", "CA-ON-NG")),
    _DivisionSpec("Haldimand", _HAMILTON_NIAGARA, ("CA-ON-HD",)),
    _DivisionSpec("Brant", _HAMILTON_NIAGARA, ("CA-ON-BN", "CA-ON-BR"), ("brantford",)),
    # Southwestern Ontario
    _DivisionSpec("Norfolk", _SOUTHWESTERN, ("CA-ON-NF",)),
    _DivisionSpec("Haldimand-Norfolk", _SOUTHWESTERN, ("CA-ON-HN",), ("haldimand norfolk",)),
    _DivisionSpec("Oxford", _SOUTHWESTERN, ("CA-ON-OX",)),
    _DivisionSpec("Middlesex", _SOUTHWESTERN, ("CA-ON-MI",)),
    _DivisionSpec("Elgin", _SOUTHWESTERN, ("CA-ON-EL",)),
    _DivisionSpec(
        "Chatham-Kent", _SOUTHWESTERN, ("CA-ON-KT", "CA-ON-CK"), ("chatham kent", "kent")
    ),
    _DivisionSpec("Essex", _SOUTHWESTERN, ("CA-ON-ES",)),
    _DivisionSpec("Lambton", _SOUTHWESTERN, ("CA-ON-LM",)),
    # Bruce-Grey & Huron-Waterloo
    _DivisionSpec("Bruce", _BRUCE_GREY_HURON_WATERLOO, ("CA-ON-BC",)),
    _DivisionSpec("Grey", _BRUCE_GREY_HURON_WATERLOO, ("CA-ON-GR",)),
    _DivisionSpec("Huron", _BRUCE_GREY_HURON_WATERLOO, ("CA-ON-HU",)),
    _DivisionSpec("Perth", _BRUCE_GREY_HURON_WATERLOO, ("CA-ON-PT",)),
    _DivisionSpec("Waterloo", _BRUCE_GREY_HURON_WATERLOO, ("CA-ON-WT",)),
    _DivisionSpec("Wellington", _BRUCE_GREY_HURON_WATERLOO, ("CA-ON-WL",)),
    _DivisionSpec("Dufferin", _BRUCE_GREY_HURON_WATERLOO, ("CA-ON-DF", "CA-ON-DU")),
    # Algonquin / Muskoka
    _DivisionSpec("Muskoka", _ALGONQUIN_MUSKOKA, ("CA-ON-MU",)),
    _DivisionSpec("Haliburton", _ALGONQUIN_MUSKOKA, ("CA-ON-HB", "CA-ON-HL")),
    _DivisionSpec("Parry Sound", _ALGONQUIN_MUSKOKA, ("CA-ON-PS",)),
    _DivisionSpec("Nipissing", _ALGONQUIN_MUSKOKA, ("CA-ON-NP",)),
    _DivisionSpec("Simcoe", _ALGONQUIN_MUSKOKA, ("CA-ON-SC",)),
    _DivisionSpec("Kawartha Lakes", _ALGONQUIN_MUSKOKA, ("CA-ON-VI", "CA-ON-KL"), ("victoria",)),
    # Kingston & Lake Ontario East
    _DivisionSpec("Peterborough", _KINGSTON_LAKE_ONTARIO_EAST, ("CA-ON-PB",)),
    _DivisionSpec("Northumberland", _KINGSTON_LAKE_ONTARIO_EAST, ("CA-ON-NU",)),
    _DivisionSpec("Prince Edward", _KINGSTON_LAKE_ONTARIO_EAST, ("CA-ON-PE",)),
    _DivisionSpec("Hastings", _KINGSTON_LAKE_ONTARIO_EAST, ("CA-ON-HS",)),
    _DivisionSpec("Lennox and Addington", _KINGSTON_LAKE_ONTARIO_EAST, ("CA-ON-LA",)),
    _DivisionSpec("Frontenac", _KINGSTON_LAKE_ONTARIO_EAST, ("CA-ON-FR",)),
    # Ottawa Valley & Eastern Ontario
    _DivisionSpec("Ottawa", _OTTAWA_VALLEY_EASTERN, ("CA-ON-OT",)),
    _DivisionSpec("Lanark", _OTTAWA_VALLEY_EASTERN, ("CA-ON-LN",)),
    _DivisionSpec("Leeds and Grenville", _OTTAWA_VALLEY_EASTERN, ("CA-ON-LG",)),
    _DivisionSpec("Renfrew", _OTTAWA_VALLEY_EASTERN, ("CA-ON-RN",)),
    _DivisionSpec("Prescott and Russell", _OTTAWA_VALLEY_EASTERN, ("CA-ON-PR",)),
    _DivisionSpec("Stormont, Dundas and Glengarry", _OTTAWA_VALLEY_EASTERN, ("CA-ON-SD",)),
    # Northeastern Ontario
    _DivisionSpec("Algoma", _NORTHEASTERN, ("CA-ON-AL",)),
    _DivisionSpec("Cochrane", _NORTHEASTERN, ("CA-ON-CO",)),
    _DivisionSpec("Manitoulin", _NORTHEASTERN, ("CA-ON-MA",)),
    _DivisionSpec("Sudbury", _NORTHEASTERN, ("CA-ON-SU", "CA-ON-SB")),
    _DivisionSpec("Greater Sudbury", _NORTHEASTERN, ("CA-ON-GS",)),
    _DivisionSpec("Timiskaming", _NORTHEASTERN, ("CA-ON-TI",)),
    # Northwestern Ontario
    _DivisionSpec("Kenora", _NORTHWESTERN, ("CA-ON-KR", "CA-ON-KE")),
    _DivisionSpec("Rainy River", _NORTHWESTERN, ("CA-ON-RR",)),
    _DivisionSpec("Thunder Bay", _NORTHWESTERN, ("CA-ON-TB",)),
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

    if lng <= -85.5:
        return _NORTHWESTERN
    if lat >= 46.35 or lng <= -83.5 or (lat >= 45.55 and lng <= -80.55):
        return _NORTHEASTERN
    if 44.45 <= lat < 46.35 and -80.55 <= lng <= -77.55:
        return _ALGONQUIN_MUSKOKA
    if 43.32 <= lat < 44.45 and -80.02 <= lng <= -78.45:
        return _GTA_YORK
    if lng >= -76.15 or (lat >= 44.85 and lng > -77.55):
        return _OTTAWA_VALLEY_EASTERN
    if lng > -78.45:
        return _KINGSTON_LAKE_ONTARIO_EAST
    if 42.78 <= lat < 43.35 and lng >= -80.32:
        return _HAMILTON_NIAGARA
    if lat >= 43.35:
        return _BRUCE_GREY_HURON_WATERLOO
    return _SOUTHWESTERN


def classify_ontario_region(
    *,
    subnational2_code: str | None = None,
    subnational2_name: str | None = None,
    lat: float | None = None,
    lng: float | None = None,
) -> str:
    """Classify an Ontario observation into one of the nine Ontario birding corridors."""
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
