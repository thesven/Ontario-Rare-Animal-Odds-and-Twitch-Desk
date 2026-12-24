"""Which animals the desk calls rare, and which ones count as hard to find.

Species are matched on scientific name because it is the only name both sources share: eBird
gives each form its own code (``redcro``, ``redcro4``) and iNaturalist codes are taxon numbers.
"""

from __future__ import annotations

from twitch_desk.config import FEW_RECORDS_MAX_OBSERVATIONS
from twitch_desk.models import HardToFindReason, NormalizedObservation, RarityTier

_HYBRID_SIGN = "\u00d7"

OWL_GENERA: frozenset[str] = frozenset(
    {
        "aegolius",  # Boreal and Northern Saw-whet Owls
        "asio",  # Long-eared and Short-eared Owls
        "athene",  # Burrowing Owl
        "bubo",  # Great Horned and Snowy Owls
        "megascops",  # Eastern Screech-Owl
        "strix",  # Barred and Great Gray Owls
        "surnia",  # Northern Hawk Owl
        "tyto",  # Barn Owls
    }
)

# Northern birds that reach southern Ontario in numbers only in some winters.
IRRUPTIVE_SPECIES: frozenset[str] = frozenset(
    {
        "bubo scandiacus",  # Snowy Owl
        "strix nebulosa",  # Great Gray Owl
        "surnia ulula",  # Northern Hawk Owl
        "aegolius funereus",  # Boreal Owl
        "bombycilla garrulus",  # Bohemian Waxwing
        "pinicola enucleator",  # Pine Grosbeak
        "hesperiphona vespertina",  # Evening Grosbeak
        "coccothraustes vespertinus",  # Evening Grosbeak, older name
        "loxia curvirostra",  # Red Crossbill
        "loxia leucoptera",  # White-winged Crossbill
        "acanthis flammea",  # Common Redpoll
        "acanthis hornemanni",  # Hoary Redpoll
        "picoides dorsalis",  # American Three-toed Woodpecker
        "picoides arcticus",  # Black-backed Woodpecker
    }
)

# Birds that only stray into Ontario.
MEGA_SPECIES: frozenset[str] = frozenset(
    {
        "ixoreus naevius",  # Varied Thrush
        "myadestes townsendi",  # Townsend's Solitaire
        "falco rusticolus",  # Gyrfalcon
        "pagophila eburnea",  # Ivory Gull
        "rhodostethia rosea",  # Ross's Gull
        "larus schistisagus",  # Slaty-backed Gull
        "mergellus albellus",  # Smew
        "aythya fuligula",  # Tufted Duck
        "spatula querquedula",  # Garganey
        "turdus pilaris",  # Fieldfare
        "turdus iliacus",  # Redwing
        "fringilla montifringilla",  # Brambling
        "pyrocephalus rubinus",  # Vermilion Flycatcher
        "pyrocephalus obscurus",  # Vermilion Flycatcher, newer name
        "tyrannus savana",  # Fork-tailed Flycatcher
        "piranga ludoviciana",  # Western Tanager
        "passerina ciris",  # Painted Bunting
        "passerina amoena",  # Lazuli Bunting
        "leucosticte tephrocotis",  # Gray-crowned Rosy-Finch
        "synthliboramphus antiquus",  # Ancient Murrelet
    }
)


def canonical_binomial(scientific_name: str) -> str:
    """Normalize a binomial or trinomial scientific name to lowercase genus + species.

    Hybrid names (``Anas platyrhynchos x rubripes``, written with ``x`` or the U+00D7
    sign) return an empty key so they never merge into either parent species.
    """
    parts = scientific_name.strip().lower().split()
    if len(parts) < 2 or any(part == "x" or _HYBRID_SIGN in part for part in parts):
        return ""
    return f"{parts[0]} {parts[1]}"


def is_owl(scientific_name: str) -> bool:
    """Return True for any owl. Common names can't decide this: owlet moths are insects."""
    genus = scientific_name.strip().lower().partition(" ")[0]
    return genus in OWL_GENERA


def _has_few_records(observation: NormalizedObservation) -> bool:
    # Insects are left out because many have few records only because few people can identify
    # them. A subspecies name is left out because its count misses records of the full species.
    return (
        observation.taxon_group != "insects"
        and observation.is_reviewed_valid
        and observation.global_obs_count is not None
        and observation.global_obs_count <= FEW_RECORDS_MAX_OBSERVATIONS
        and canonical_binomial(observation.scientific_name)
        == observation.scientific_name.strip().lower()
    )


def hard_to_find_reason(observation: NormalizedObservation) -> HardToFindReason | None:
    """Say why an animal counts as hard to find, or return None when it doesn't.

    This is about the animal, not the sighting: the refind odds are scored without it, and a
    popular or threatened species isn't hard to find for that reason alone.
    """
    species = canonical_binomial(observation.scientific_name)
    if is_owl(observation.scientific_name):
        return "owl"
    if species in MEGA_SPECIES:
        return "stray"
    if species in IRRUPTIVE_SPECIES:
        return "winter_wanderer"
    if _has_few_records(observation):
        return "few_records"
    return None


def classify_rarity_tier(observation: NormalizedObservation) -> RarityTier:
    """Classify an Ontario alert into irruptive, mega, or notable rarity tiers."""
    species = canonical_binomial(observation.scientific_name)
    if species in IRRUPTIVE_SPECIES:
        return "irruptive"
    # One unreviewed report of a stray may be a mistaken ID, so the top label waits for more.
    is_confirmed = observation.is_reviewed_valid or observation.confirmation_count >= 2
    if (species in MEGA_SPECIES and is_confirmed) or _has_few_records(observation):
        return "mega"
    return "notable"
