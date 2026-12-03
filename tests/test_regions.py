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
    ("CA-ON-HA", "Hamilton", "Hamilton & Niagara"),
    ("CA-ON-NI", "Niagara", "Hamilton & Niagara"),
    ("CA-ON-HD", "Haldimand", "Hamilton & Niagara"),
    ("CA-ON-BN", "Brant", "Hamilton & Niagara"),
    ("CA-ON-NF", "Norfolk", "Southwestern Ontario"),
    ("CA-ON-OX", "Oxford", "Southwestern Ontario"),
    ("CA-ON-MI", "Middlesex", "Southwestern Ontario"),
    ("CA-ON-EL", "Elgin", "Southwestern Ontario"),
    ("CA-ON-KT", "Chatham-Kent", "Southwestern Ontario"),
    ("CA-ON-ES", "Essex", "Southwestern Ontario"),
    ("CA-ON-LM", "Lambton", "Southwestern Ontario"),
    ("CA-ON-BC", "Bruce", "Bruce-Grey & Huron-Waterloo"),
    ("CA-ON-GR", "Grey", "Bruce-Grey & Huron-Waterloo"),
    ("CA-ON-HU", "Huron", "Bruce-Grey & Huron-Waterloo"),
    ("CA-ON-PT", "Perth", "Bruce-Grey & Huron-Waterloo"),
    ("CA-ON-WT", "Waterloo", "Bruce-Grey & Huron-Waterloo"),
    ("CA-ON-WL", "Wellington", "Bruce-Grey & Huron-Waterloo"),
    ("CA-ON-DF", "Dufferin", "Bruce-Grey & Huron-Waterloo"),
    ("CA-ON-MU", "Muskoka", "Algonquin / Muskoka"),
    ("CA-ON-HB", "Haliburton", "Algonquin / Muskoka"),
    ("CA-ON-PS", "Parry Sound", "Algonquin / Muskoka"),
    ("CA-ON-NP", "Nipissing", "Algonquin / Muskoka"),
    ("CA-ON-SC", "Simcoe", "Algonquin / Muskoka"),
    ("CA-ON-VI", "Kawartha Lakes", "Algonquin / Muskoka"),
    ("CA-ON-PB", "Peterborough", "Kingston & Lake Ontario East"),
    ("CA-ON-NU", "Northumberland", "Kingston & Lake Ontario East"),
    ("CA-ON-PE", "Prince Edward", "Kingston & Lake Ontario East"),
    ("CA-ON-HS", "Hastings", "Kingston & Lake Ontario East"),
    ("CA-ON-LA", "Lennox and Addington", "Kingston & Lake Ontario East"),
    ("CA-ON-FR", "Frontenac", "Kingston & Lake Ontario East"),
    ("CA-ON-OT", "Ottawa", "Ottawa Valley & Eastern Ontario"),
    ("CA-ON-LN", "Lanark", "Ottawa Valley & Eastern Ontario"),
    ("CA-ON-LG", "Leeds and Grenville", "Ottawa Valley & Eastern Ontario"),
    ("CA-ON-RN", "Renfrew", "Ottawa Valley & Eastern Ontario"),
    ("CA-ON-PR", "Prescott and Russell", "Ottawa Valley & Eastern Ontario"),
    ("CA-ON-SD", "Stormont, Dundas and Glengarry", "Ottawa Valley & Eastern Ontario"),
    ("CA-ON-AL", "Algoma", "Northeastern Ontario"),
    ("CA-ON-CO", "Cochrane", "Northeastern Ontario"),
    ("CA-ON-MA", "Manitoulin", "Northeastern Ontario"),
    ("CA-ON-SU", "Sudbury", "Northeastern Ontario"),
    ("CA-ON-GS", "Greater Sudbury", "Northeastern Ontario"),
    ("CA-ON-TI", "Timiskaming", "Northeastern Ontario"),
    ("CA-ON-KR", "Kenora", "Northwestern Ontario"),
    ("CA-ON-RR", "Rainy River", "Northwestern Ontario"),
    ("CA-ON-TB", "Thunder Bay", "Northwestern Ontario"),
]

COORD_CASES: list[tuple[float, float, str]] = [
    (43.6215, -79.3365, "Greater Toronto Area / York Region"),  # Toronto
    (43.4475, -79.6877, "Greater Toronto Area / York Region"),  # Oakville
    (43.2557, -79.8711, "Hamilton & Niagara"),  # Hamilton
    (43.1592, -79.2469, "Hamilton & Niagara"),  # Niagara
    (41.9469, -82.5177, "Southwestern Ontario"),  # Point Pelee
    (42.5833, -80.4000, "Southwestern Ontario"),  # Long Point
    (43.4643, -80.5204, "Bruce-Grey & Huron-Waterloo"),  # Waterloo
    (45.2528, -81.6626, "Bruce-Grey & Huron-Waterloo"),  # Tobermory / Bruce Peninsula
    (45.5882, -78.3709, "Algonquin / Muskoka"),  # Algonquin Park
    (44.0005, -77.7219, "Kingston & Lake Ontario East"),  # Presqu'ile
    (44.1486, -76.6572, "Kingston & Lake Ontario East"),  # Amherst Island
    (45.3679, -75.8902, "Ottawa Valley & Eastern Ontario"),  # Ottawa
    (45.5542, -74.8886, "Ottawa Valley & Eastern Ontario"),  # Alfred
    (45.7755, -82.4573, "Northeastern Ontario"),  # Manitoulin
    (51.2725, -80.6431, "Northeastern Ontario"),  # Moosonee
    (48.3529, -89.2226, "Northwestern Ontario"),  # Thunder Bay
    (49.7670, -94.4894, "Northwestern Ontario"),  # Kenora
]


def test_divisions_cover_all_nine_regions() -> None:
    assert {region for _, _, region in ALL_ONTARIO_DIVISIONS} == set(ONTARIO_REGIONS)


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
        ("City of Hamilton", "Hamilton & Niagara"),
        ("Essex County", "Southwestern Ontario"),
        ("Waterloo Region", "Bruce-Grey & Huron-Waterloo"),
        ("Muskoka District Municipality", "Algonquin / Muskoka"),
        ("Prince Edward County", "Kingston & Lake Ontario East"),
        ("Stormont, Dundas & Glengarry United Counties", "Ottawa Valley & Eastern Ontario"),
        ("Greater Sudbury", "Northeastern Ontario"),
        ("Thunder Bay District", "Northwestern Ontario"),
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
    assert classify_ontario_region(subnational2_code="CA-ON-PE") == ("Kingston & Lake Ontario East")
    assert classify_ontario_region(subnational2_code="CA-ON-DR") == (
        "Greater Toronto Area / York Region"
    )
    assert classify_ontario_region(subnational2_code="CA-ON-DF") == ("Bruce-Grey & Huron-Waterloo")
    assert classify_ontario_region(subnational2_code="CA-ON-HT") == (
        "Greater Toronto Area / York Region"
    )
    assert classify_ontario_region(subnational2_code="CA-ON-HA") == "Hamilton & Niagara"
    assert classify_ontario_region(subnational2_code="CA-ON-HB") == "Algonquin / Muskoka"
    assert classify_ontario_region(subnational2_code="CA-ON-HS") == ("Kingston & Lake Ontario East")


def test_coordinate_cases_cover_all_nine_regions() -> None:
    assert {region for _, _, region in COORD_CASES} == set(ONTARIO_REGIONS)


@pytest.mark.parametrize(("lat", "lng", "expected_region"), COORD_CASES)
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
