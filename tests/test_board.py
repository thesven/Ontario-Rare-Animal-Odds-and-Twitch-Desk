"""Unit tests for pure-Python board and odds helpers."""

import pytest

from twitch_desk.board import build_empty_board_snapshot, probability_to_american_odds
from twitch_desk.config import ONTARIO_REGIONS, REGION_CODE


@pytest.mark.parametrize(
    ("probability", "expected"),
    [
        (0.8, "-400"),
        (0.5, "+100"),
        (0.25, "+300"),
        (0.0, "+9900"),
        (1.0, "-9900"),
    ],
)
def test_probability_to_american_odds(probability: float, expected: str) -> None:
    assert probability_to_american_odds(probability) == expected


@pytest.mark.parametrize("bad_value", [-0.01, 1.01])
def test_probability_to_american_odds_rejects_out_of_range(bad_value: float) -> None:
    with pytest.raises(ValueError, match=r"between 0\.0 and 1\.0"):
        probability_to_american_odds(bad_value)


def test_build_empty_board_snapshot() -> None:
    snapshot = build_empty_board_snapshot("2026-12-03T12:00:00+00:00")
    assert snapshot["schema_version"] == 1
    assert snapshot["region"] == REGION_CODE
    assert snapshot["status"] == "quiet"
    assert snapshot["generated_at"] == "2026-12-03T12:00:00+00:00"
    assert snapshot["regions"] == list(ONTARIO_REGIONS)
    assert snapshot["alerts"] == []
