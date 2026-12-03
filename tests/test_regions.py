"""Unit tests for Ontario sub-region classification and map bounds."""

import pytest

from twitch_desk.config import ONTARIO_REGIONS
from twitch_desk.regions import (
    ONTARIO_BOUNDS,
    REGION_BOUNDS,
    classify_ontario_region,
    classify_region_by_coords,
    resolve_county_name,
)

ALL_ONTARIO_DIVISIONS: list[tuple[str, str, str]] = [
    ("CA-ON-TO", "Toronto", "Greater Toronto Area / York Region"),
    ("CA-ON-YO", "York", "Greater Toronto Area / York Region"),
    ("CA-ON-PL", "Peel", "Greater Toronto Area / York Region"),
    ("CA-ON-DR", "Durham", "Greater Toronto Area / York Region"),
    ("CA-ON-HT", "Halton", "Greater Toronto Area / York Region"),
    ("CA-ON-HA", "Hamilton", "Southwestern Ontario"),
    ("CA-ON-NI", "Niagara", "Southwestern Ontario"),
    ("CA-ON-HD", "Haldimand", "Southwestern Ontario"),
    ("CA-ON-NF", "Norfolk", "Southwestern Ontario"),
    ("CA-ON-BN", "Brant", "Southwestern Ontario"),
    ("CA-ON-WT", "Waterloo", "Southwestern Ontario"),
    ("CA-ON-WL", "Wellington", "Southwestern Ontario"),
    ("CA-ON-DF", "Dufferin", "Southwestern Ontario"),
    ("CA-ON-OX", "Oxford", "Southwestern Ontario"),
    ("CA-ON-PT", "Perth", "Southwestern Ontario"),
    ("CA-ON-MI", "Middlesex", "Southwestern Ontario"),
    ("CA-ON-EL", "Elgin", "Southwestern Ontario"),
    ("CA-ON-KT", "Chatham-Kent", "Southwestern Ontario"),
    ("CA-ON-ES", "Essex", "Southwestern Ontario"),
    ("CA-ON-LM", "Lambton", "Southwestern Ontario"),
    ("CA-ON-HU", "Huron", "Southwestern Ontario"),
    ("CA-ON-BC", "Bruce", "Southwestern Ontario"),
    ("CA-ON-GR", "Grey", "Southwestern Ontario"),
    ("CA-ON-MU", "Muskoka", "Algonquin / Muskoka"),
    ("CA-ON-HB", "Haliburton", "Algonquin / Muskoka"),
    ("CA-ON-PS", "Parry Sound", "Algonquin / Muskoka"),
    ("CA-ON-NP", "Nipissing", "Algonquin / Muskoka"),
    ("CA-ON-SC", "Simcoe", "Algonquin / Muskoka"),
    ("CA-ON-VI", "Kawartha Lakes", "Algonquin / Muskoka"),
    ("CA-ON-OT", "Ottawa", "Eastern Ontario"),
    ("CA-ON-PB", "Peterborough", "Eastern Ontario"),
    ("CA-ON-NU", "Northumberland", "Eastern Ontario"),
    ("CA-ON-PE", "Prince Edward", "Eastern Ontario"),
    ("CA-ON-HS", "Hastings", "Eastern Ontario"),
    ("CA-ON-LA", "Lennox and Addington", "Eastern Ontario"),
    ("CA-ON-FR", "Frontenac", "Eastern Ontario"),
    ("CA-ON-LG", "Leeds and Grenville", "Eastern Ontario"),
    ("CA-ON-LN", "Lanark", "Eastern Ontario"),
    ("CA-ON-RN", "Renfrew", "Eastern Ontario"),
    ("CA-ON-PR", "Prescott and Russell", "Eastern Ontario"),
    ("CA-ON-SD", "Stormont, Dundas and Glengarry", "Eastern Ontario"),
    ("CA-ON-AL", "Algoma", "Northern Ontario"),
    ("CA-ON-CO", "Cochrane", "Northern Ontario"),
    ("CA-ON-KR", "Kenora", "Northern Ontario"),
    ("CA-ON-MA", "Manitoulin", "Northern Ontario"),
    ("CA-ON-RR", "Rainy River", "Northern Ontario"),
    ("CA-ON-SU", "Sudbury", "Northern Ontario"),
    ("CA-ON-GS", "Greater Sudbury", "Northern Ontario"),
    ("CA-ON-TB", "Thunder Bay", "Northern Ontario"),
    ("CA-ON-TI", "Timiskaming", "Northern Ontario"),
]


@pytest.mark.parametrize(("code", "name", "expected_region"), ALL_ONTARIO_DIVISIONS)
def test_all_ontario_census_divisions_classify_consistently(
    code: str,
    name: str,
    expected_region: str,
) -> None:
    assert classify_ontario_region(subnational2_code=code) == expected_region
    assert classify_ontario_region(subnational2_name=name) == expected_region


@pytest.mark.parametrize(
    ("raw_name", "expected_region"),
    [
        ("Regional Municipality of Peel", "Greater Toronto Area / York Region"),
        ("York Region", "Greater Toronto Area / York Region"),
        ("Essex County", "Southwestern Ontario"),
        ("Thunder Bay District", "Northern Ontario"),
        ("Stormont, Dundas & Glengarry United Counties", "Eastern Ontario"),
        ("Muskoka District Municipality", "Algonquin / Muskoka"),
        ("City of Toronto", "Greater Toronto Area / York Region"),
    ],
)
def test_administrative_suffixes_and_prefixes_normalize(
    raw_name: str,
    expected_region: str,
) -> None:
    assert classify_ontario_region(subnational2_name=raw_name) == expected_region


def test_collision_prone_codes_map_distinctly() -> None:
    assert classify_ontario_region(subnational2_code="CA-ON-PL") == (
        "Greater Toronto Area / York Region"
    )
    assert classify_ontario_region(subnational2_code="CA-ON-PE") == "Eastern Ontario"
    assert classify_ontario_region(subnational2_code="CA-ON-DR") == (
        "Greater Toronto Area / York Region"
    )
    assert classify_ontario_region(subnational2_code="CA-ON-DF") == "Southwestern Ontario"
    assert classify_ontario_region(subnational2_code="CA-ON-HT") == (
        "Greater Toronto Area / York Region"
    )
    assert classify_ontario_region(subnational2_code="CA-ON-HA") == "Southwestern Ontario"
    assert classify_ontario_region(subnational2_code="CA-ON-HB") == "Algonquin / Muskoka"
    assert classify_ontario_region(subnational2_code="CA-ON-HS") == "Eastern Ontario"


@pytest.mark.parametrize(
    ("lat", "lng", "expected_region"),
    [
        (43.6215, -79.3365, "Greater Toronto Area / York Region"),  # Toronto
        (43.4475, -79.6877, "Greater Toronto Area / York Region"),  # Oakville
        (43.2557, -79.8711, "Southwestern Ontario"),  # Hamilton
        (43.1592, -79.2469, "Southwestern Ontario"),  # Niagara
        (41.9469, -82.5177, "Southwestern Ontario"),  # Point Pelee
        (45.2528, -81.6626, "Southwestern Ontario"),  # Tobermory / Bruce Peninsula
        (45.5882, -78.3709, "Algonquin / Muskoka"),  # Algonquin Park
        (45.3679, -75.8902, "Eastern Ontario"),  # Ottawa
        (44.0005, -77.7219, "Eastern Ontario"),  # Presqu'ile
        (48.3529, -89.2226, "Northern Ontario"),  # Thunder Bay
        (45.7755, -82.4573, "Northern Ontario"),  # Manitoulin
        (51.2725, -80.6431, "Northern Ontario"),  # Moosonee
    ],
)
def test_coordinate_fallback_reaches_all_regions(
    lat: float,
    lng: float,
    expected_region: str,
) -> None:
    assert classify_region_by_coords(lat, lng) == expected_region
    assert (
        classify_ontario_region(
            subnational2_code="CA-ON-UNKNOWN",
            subnational2_name="",
            lat=lat,
            lng=lng,
        )
        == expected_region
    )


def test_resolve_county_name() -> None:
    assert resolve_county_name(subnational2_code="CA-ON-TO", subnational2_name="Toronto") == (
        "Toronto"
    )
    assert resolve_county_name(subnational2_code="CA-ON-ES", subnational2_name="  ") == "Essex"
    assert resolve_county_name(subnational2_code="CA-ON-UNKNOWN") == ""


def test_region_bounds_cover_all_prd_regions() -> None:
    assert set(REGION_BOUNDS.keys()) == set(ONTARIO_REGIONS)
    on_min_lat, on_min_lng, on_max_lat, on_max_lng = ONTARIO_BOUNDS
    for min_lat, min_lng, max_lat, max_lng in REGION_BOUNDS.values():
        assert on_min_lat <= min_lat < max_lat <= on_max_lat
        assert on_min_lng <= min_lng < max_lng <= on_max_lng


def test_classifier_rejects_missing_or_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="Unable to classify"):
        classify_ontario_region()
    with pytest.raises(ValueError, match="finite"):
        classify_region_by_coords(float("nan"), -79.3)
    with pytest.raises(ValueError, match="out of range"):
        classify_region_by_coords(95.0, -79.3)
