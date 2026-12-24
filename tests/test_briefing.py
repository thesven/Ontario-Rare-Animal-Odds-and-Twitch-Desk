"""Unit tests for event-gated OpenAI structured JSON briefings and fallbacks."""

import json
from typing import Any

import pytest

from twitch_desk.briefing import (
    FIELD_BRIEFING_JSON_SCHEMA,
    BriefingValidationError,
    build_fallback_briefing,
    build_openai_responses_payload,
    enrich_alerts_with_briefings,
    extract_and_validate_briefing,
    generate_field_briefing,
)
from twitch_desk.models import BoardAlert, ScoringFactor, TrendDirection, WeatherContext


def _make_alert(
    *,
    alert_id: str = "snwowl1:L123456",
    species_code: str = "snwowl1",
    common_name: str = "Snowy Owl",
    is_private_location: bool = False,
    refind_probability: float = 0.78,
    trend_direction: TrendDirection = "new",
    probability_delta: float = 0.0,
) -> BoardAlert:
    return BoardAlert(
        alert_id=alert_id,
        species_code=species_code,
        common_name=common_name,
        scientific_name="Bubo scandiacus",
        hotspot_id=None if is_private_location else "L123456",
        hotspot_name="Private Location (Niagara)" if is_private_location else "Tommy Thompson Park",
        county_name="Toronto",
        ontario_region="Greater Toronto Area / York Region",
        lat=43.6215,
        lng=-79.3365,
        is_private_location=is_private_location,
        rarity_tier="irruptive",
        first_seen_at="2026-12-03T11:15:00+00:00",
        last_seen_at="2026-12-03T13:50:00+00:00",
        confirmation_count=3,
        observer_count=2,
        refind_probability=refind_probability,
        implied_odds="-355",
        trend_direction=trend_direction,
        probability_delta=probability_delta,
        scoring_factors=(
            ScoringFactor("Seen 40m ago", 0.30),
            ScoringFactor("Public hotspot", 0.06),
        ),
        weather=WeatherContext(
            temperature_c=-1.5,
            wind_speed_kmh=22.0,
            wind_gusts_kmh=38.0,
            wind_cardinal="NW",
            precipitation_mm=0.0,
            summary="Clear, -1.5°C, NW 22 km/h (gusts 38)",
        ),
    )


def test_build_openai_responses_payload_strict_schema() -> None:
    alert = _make_alert()
    payload = build_openai_responses_payload(alert)
    assert payload["model"] == "gpt-6-luna"
    assert payload["reasoning"] == {"effort": "none"}
    assert payload["max_output_tokens"] == 900
    assert not {"temperature", "top_p"} & payload.keys()
    assert payload["text"]["format"] == FIELD_BRIEFING_JSON_SCHEMA
    assert payload["text"]["format"]["strict"] is True
    assert payload["text"]["format"]["schema"]["additionalProperties"] is False
    parsed_input = json.loads(payload["input"])
    assert parsed_input["alert_id"] == "snwowl1:L123456"


def test_extract_and_validate_briefing_supports_output_text_and_nested_blocks() -> None:
    valid_json = json.dumps(
        {
            "headline": "Snowy Owl holding steady on the outer spit.",
            "odds_rationale": "Three checklists confirm active roosting.",
            "weather_and_habitat_notes": "NW gusts 38 km/h favor leeward rocks.",
            "field_considerations": "Keep 50m distance on main gravel trail.",
        }
    )

    from_direct = extract_and_validate_briefing(
        {"output_text": valid_json},
        generated_at="2026-12-03T14:30:00+00:00",
    )
    assert from_direct.is_fallback is False
    assert from_direct.model_name == "gpt-6-luna"

    from_nested = extract_and_validate_briefing(
        {"output": [{"type": "message", "content": [{"type": "output_text", "text": valid_json}]}]},
        generated_at="2026-12-03T14:30:00+00:00",
    )
    assert from_nested.headline == from_direct.headline


def test_extract_and_validate_briefing_ignores_commentary_messages() -> None:
    valid_json = json.dumps(
        {
            "headline": "Snowy Owl holding steady on the outer spit.",
            "odds_rationale": "Three checklists confirm active roosting.",
            "weather_and_habitat_notes": "NW gusts 38 km/h favor leeward rocks.",
            "field_considerations": "Keep 50m distance on main gravel trail.",
        }
    )
    commentary = {
        "type": "message",
        "phase": "commentary",
        "content": [{"type": "output_text", "text": "We need output JSON schema."}],
    }
    final_answer = {
        "type": "message",
        "phase": "final_answer",
        "content": [{"type": "output_text", "text": valid_json}],
    }

    briefing = extract_and_validate_briefing(
        {"output": [commentary, final_answer]},
        generated_at="2026-12-03T14:30:00+00:00",
    )
    assert briefing.headline == "Snowy Owl holding steady on the outer spit."
    assert briefing.is_fallback is False

    with pytest.raises(BriefingValidationError):
        extract_and_validate_briefing(
            {"output": [commentary]}, generated_at="2026-12-03T14:30:00+00:00"
        )


@pytest.mark.parametrize(
    "bad_payload",
    [
        {"output_text": "not json"},
        {"output_text": json.dumps({"headline": "Only one key"})},
        {
            "output_text": json.dumps(
                {
                    "headline": "",
                    "odds_rationale": "ok",
                    "weather_and_habitat_notes": "ok",
                    "field_considerations": "ok",
                }
            )
        },
        {
            "output_text": json.dumps(
                {
                    "headline": "x" * 281,
                    "odds_rationale": "ok",
                    "weather_and_habitat_notes": "ok",
                    "field_considerations": "ok",
                }
            )
        },
        {"output": [{"content": [{"type": "refusal", "refusal": "no"}]}]},
    ],
)
def test_extract_and_validate_briefing_rejects_invalid_shapes(bad_payload: dict[str, Any]) -> None:
    with pytest.raises(BriefingValidationError):
        extract_and_validate_briefing(bad_payload, generated_at="2026-12-03T14:30:00+00:00")


async def test_generate_field_briefing_falls_back_on_missing_key_timeout_and_errors() -> None:
    alert = _make_alert(is_private_location=True)
    calls = 0

    async def fail_post(
        url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
    ) -> Any:
        nonlocal calls
        calls += 1
        raise TimeoutError("timed out")

    no_key = await generate_field_briefing(
        alert,
        api_key=None,
        post_json=fail_post,
        generated_at="2026-12-03T14:30:00+00:00",
    )
    assert calls == 0
    assert no_key.is_fallback is True
    assert "Private property" in no_key.field_considerations
    assert "owls" in no_key.field_considerations

    timed_out = await generate_field_briefing(
        alert,
        api_key="sk-test",
        post_json=fail_post,
        generated_at="2026-12-03T14:30:00+00:00",
    )
    assert calls == 1
    assert timed_out.is_fallback is True
    assert timed_out.model_name == "deterministic-fallback"


async def test_enrich_alerts_caps_12_eligible_alerts_at_5_openai_calls() -> None:
    alerts = [
        _make_alert(
            alert_id=f"sp{i}:L{i}",
            common_name=f"Species {i}",
            refind_probability=round(0.40 + i * 0.04, 2),
            trend_direction="new" if i < 6 else "rising",
            probability_delta=0.0 if i < 6 else round(0.10 + i * 0.01, 2),
        )
        for i in range(12)
    ]
    called_alert_ids: list[str] = []

    async def mock_post(
        url: str, headers: dict[str, str], body: dict[str, Any], timeout: float
    ) -> dict[str, Any]:
        input_obj = json.loads(body["input"])
        called_alert_ids.append(input_obj["alert_id"])
        return {
            "output_text": json.dumps(
                {
                    "headline": f"Live note for {input_obj['alert_id']}",
                    "odds_rationale": "Strong recent activity.",
                    "weather_and_habitat_notes": "NW wind along shoreline.",
                    "field_considerations": "Stay on public trails.",
                }
            )
        }

    result = await enrich_alerts_with_briefings(
        alerts,
        needs_briefing_ids={a.alert_id for a in alerts},
        api_key="sk-test",
        post_json=mock_post,
        generated_at="2026-12-03T14:30:00+00:00",
    )

    assert result.openai_calls == 5
    assert result.fallback_briefings == 7
    assert result.cached_briefings == 0
    assert len(called_alert_ids) == 5
    # Highest-probability new alerts (sp5..sp1) are prioritized first
    assert called_alert_ids == ["sp5:L5", "sp4:L4", "sp3:L3", "sp2:L2", "sp1:L1"]
    assert all(a.briefing is not None for a in result.alerts)
    assert sum(1 for a in result.alerts if a.briefing and not a.briefing.is_fallback) == 5
    assert sum(1 for a in result.alerts if a.briefing and a.briefing.is_fallback) == 7
    # Overflow fallback respects length limits
    fallback_sample = build_fallback_briefing(alerts[0], generated_at="2026-12-03T14:30:00+00:00")
    assert len(fallback_sample.headline) <= 280
