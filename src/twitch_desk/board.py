"""Deterministic odds formatting and board snapshot helpers."""

from typing import Any

from twitch_desk.config import REGION_CODE
from twitch_desk.models import BoardSnapshot

_MIN_PROBABILITY = 0.01
_MAX_PROBABILITY = 0.99


def probability_to_american_odds(probability: float) -> str:
    """Convert a 0..1 refind probability into an implied American odds display string."""
    if not 0.0 <= probability <= 1.0:
        raise ValueError(f"probability must be between 0.0 and 1.0, got {probability!r}")

    clamped = min(max(probability, _MIN_PROBABILITY), _MAX_PROBABILITY)
    if clamped >= 0.5:
        moneyline = -round((clamped / (1.0 - clamped)) * 100)
        return "+100" if moneyline == -100 else f"{moneyline}"

    moneyline = round(((1.0 - clamped) / clamped) * 100)
    return f"+{moneyline}"


def build_empty_board_snapshot(
    generated_at: str,
    region_code: str = REGION_CODE,
) -> dict[str, Any]:
    """Return a schema-consistent quiet-state board payload when no KV snapshot is cached."""
    snapshot = BoardSnapshot(
        generated_at=generated_at,
        status="quiet",
        message="No active notable bird alerts cached yet. Next scheduled check runs every 30m.",
        alerts=(),
        region=region_code,
    )
    return snapshot.to_dict()
