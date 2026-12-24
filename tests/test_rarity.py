"""Tests for which animals the desk calls rare and which count as hard to find."""

from dataclasses import replace
from typing import Any

import pytest

from twitch_desk.briefing import build_fallback_briefing, select_briefing_candidates
from twitch_desk.merge import select_inat_candidates
from twitch_desk.models import BoardAlert, NormalizedObservation
from twitch_desk.rarity import (
    IRRUPTIVE_SPECIES,
    MEGA_SPECIES,
    classify_rarity_tier,
    hard_to_find_reason,
    is_owl,
)
from twitch_desk.scoring import score_alert

NOW = "2026-12-24T18:00:00+00:00"


def _obs(scientific_name: str, **overrides: Any) -> NormalizedObservation:
    values: dict[str, Any] = {
        "alert_id": f"{scientific_name}:L1",
        "species_code": "code",
        "common_name": scientific_name,
        "scientific_name": scientific_name,
        "hotspot_id": "L1",
        "hotspot_name": "Test Marsh",
        "county_name": "Toronto",
        "ontario_region": "Greater Toronto Area / York Region",
        "lat": 43.6,
        "lng": -79.3,
        "is_private_location": False,
        "first_seen_at": "2026-12-24T15:00:00+00:00",
        "last_seen_at": "2026-12-24T15:00:00+00:00",
        **overrides,
    }
    return NormalizedObservation(**values)


def _inat(scientific_name: str, **overrides: Any) -> NormalizedObservation:
    return _obs(
        scientific_name,
        **{
            "alert_id": f"inat:{scientific_name}",
            "species_code": "inat-1",
            "data_source": "inaturalist",
            "is_reviewed_valid": True,
            **overrides,
        },
    )


def _alert(observation: NormalizedObservation) -> BoardAlert:
    alert = score_alert(observation, now_utc=NOW).alert
    assert alert is not None
    return alert


@pytest.mark.parametrize(
    "scientific_name",
    [
        "Bubo scandiacus",  # Snowy
        "Bubo virginianus",  # Great Horned
        "Strix nebulosa",  # Great Gray
        "Strix varia",  # Barred
        "Surnia ulula",  # Northern Hawk
        "Aegolius funereus",  # Boreal
        "Aegolius acadicus",  # Northern Saw-whet
        "Asio otus",  # Long-eared
        "Asio flammeus",  # Short-eared
        "Megascops asio",  # Eastern Screech
        "Athene cunicularia",  # Burrowing
        "Tyto alba",  # Barn
        "Tyto furcata",  # Barn, newer name
    ],
)
def test_every_ontario_owl_is_hard_to_find_from_either_source(scientific_name: str) -> None:
    assert hard_to_find_reason(_obs(scientific_name)) == "owl"
    assert hard_to_find_reason(_inat(scientific_name, is_reviewed_valid=False)) == "owl"
    # Being seen a lot doesn't stop an owl from counting.
    assert hard_to_find_reason(_obs(scientific_name, confirmation_count=40)) == "owl"


def test_an_owlet_moth_is_not_an_owl() -> None:
    moth = _inat("Noctua pronuba", common_name="Large Yellow Owlet Moth", taxon_group="insects")

    assert not is_owl(moth.scientific_name)
    assert hard_to_find_reason(moth) is None
    briefing = build_fallback_briefing(_alert(moth), generated_at=NOW)
    assert "owls" not in briefing.field_considerations


@pytest.mark.parametrize("species", sorted(MEGA_SPECIES | IRRUPTIVE_SPECIES))
def test_every_listed_species_matches_from_either_source(species: str) -> None:
    name = species.capitalize()

    for observation in (_obs(name), _inat(name), _obs(f"{name} subspecies")):
        assert hard_to_find_reason(observation) is not None


def test_both_lists_hold_plain_two_word_names() -> None:
    assert not MEGA_SPECIES & IRRUPTIVE_SPECIES
    for species in MEGA_SPECIES | IRRUPTIVE_SPECIES:
        assert species == species.lower()
        assert len(species.split()) == 2


def test_crossbill_types_count_whatever_their_ebird_code() -> None:
    for code in ("redcro", "redcro4", "redcro39"):
        crossbill = _obs("Loxia curvirostra", species_code=code)
        assert hard_to_find_reason(crossbill) == "winter_wanderer"
        assert classify_rarity_tier(crossbill) == "irruptive"


def test_popular_or_threatened_species_are_not_rare_for_that_reason() -> None:
    popular = _obs("Anser caerulescens", confirmation_count=14, observer_count=10)
    threatened = _inat("Clangula hyemalis", is_threatened=True, global_obs_count=28_496)

    for observation in (popular, threatened):
        assert hard_to_find_reason(observation) is None
        assert classify_rarity_tier(observation) == "notable"


def test_a_stray_needs_confirmation_for_the_mega_label_but_not_for_the_highlight() -> None:
    gyrfalcon = _obs("Falco rusticolus")

    assert hard_to_find_reason(gyrfalcon) == "stray"
    assert classify_rarity_tier(gyrfalcon) == "notable"
    assert classify_rarity_tier(replace(gyrfalcon, is_reviewed_valid=True)) == "mega"
    assert classify_rarity_tier(replace(gyrfalcon, confirmation_count=2)) == "mega"


def test_few_records_covers_vertebrates_only() -> None:
    lynx = _inat("Lynx canadensis", taxon_group="mammals", global_obs_count=2_808)
    salamander = _inat("Ambystoma jeffersonianum", taxon_group="amphibians", global_obs_count=2_750)
    for observation in (lynx, salamander):
        assert hard_to_find_reason(observation) == "few_records"
        assert classify_rarity_tier(observation) == "mega"

    not_hard_to_find = (
        replace(lynx, taxon_group="insects"),
        replace(lynx, global_obs_count=4_001),
        replace(lynx, global_obs_count=None),
        replace(lynx, is_reviewed_valid=False),
        # A subspecies has few records of its own even when the species is common.
        _inat("Vulpes vulpes fulva", taxon_group="mammals", global_obs_count=3_136),
        _inat("Larus smithsonianus \u00d7 marinus", global_obs_count=59),
    )
    for observation in not_hard_to_find:
        assert hard_to_find_reason(observation) is None
        assert classify_rarity_tier(observation) == "notable"


def test_the_odds_do_not_depend_on_being_hard_to_find() -> None:
    owl = _alert(_obs("Asio flammeus"))
    duck = _alert(_obs("Anas acuta"))

    assert (owl.hard_to_find, duck.hard_to_find) == ("owl", None)
    assert owl.refind_probability == duck.refind_probability


def test_hard_to_find_animals_get_ai_briefings_first() -> None:
    ducks = [
        replace(_alert(_obs("Anas acuta", alert_id=f"duck:{n}")), refind_probability=0.9)
        for n in range(4)
    ]
    owl = replace(_alert(_obs("Asio flammeus")), refind_probability=0.2, trend_direction="steady")

    selected, overflow = select_briefing_candidates([*ducks, owl], max_calls=2)

    assert selected[0] == owl
    assert len(overflow) == 3


def test_an_owl_is_kept_when_the_inaturalist_list_is_trimmed() -> None:
    rare_beetles = [
        _inat(
            "Nudobius cephalus",
            alert_id=f"inat:beetle:{n}",
            taxon_group="insects",
            is_threatened=True,
            global_obs_count=n,
        )
        for n in range(5)
    ]
    owl = _inat("Megascops asio", is_reviewed_valid=False, global_obs_count=60_000)

    kept, cut = select_inat_candidates([*rare_beetles, owl], limit=2)

    assert owl in kept
    assert cut == 4
