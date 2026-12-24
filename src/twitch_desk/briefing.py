"""Event-gated OpenAI Responses API structured briefings and deterministic fallback copy."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any

from twitch_desk.config import (
    BRIEFING_BODY_MAX_CHARS,
    BRIEFING_HEADLINE_MAX_CHARS,
    MAX_BRIEFINGS_PER_RUN,
    OPENAI_MAX_OUTPUT_TOKENS,
    OPENAI_MODEL,
    OPENAI_REASONING_EFFORT,
    OPENAI_RESPONSES_URL,
    OPENAI_TIMEOUT_SECONDS,
)
from twitch_desk.models import BoardAlert, FieldBriefing

logger = logging.getLogger(__name__)

PostJsonCallable = Callable[[str, dict[str, str], dict[str, Any], float], Awaitable[Any]]

_REQUIRED_BRIEFING_KEYS: tuple[str, ...] = (
    "headline",
    "odds_rationale",
    "weather_and_habitat_notes",
    "field_considerations",
)

FIELD_BRIEFING_JSON_SCHEMA: dict[str, Any] = {
    "type": "json_schema",
    "name": "field_briefing",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "headline": {"type": "string"},
            "odds_rationale": {"type": "string"},
            "weather_and_habitat_notes": {"type": "string"},
            "field_considerations": {"type": "string"},
        },
        "required": list(_REQUIRED_BRIEFING_KEYS),
        "additionalProperties": False,
    },
}

_ANALYST_INSTRUCTIONS = (
    "You are the Ontario Wildlife & Rare Bird Odds Desk analyst covering birds, mammals, "
    "amphibians, and insects. Write concise, factual field briefings grounded strictly in the "
    "provided alert JSON. Never invent sightings, counts, directions, or habitat details not "
    "present in the input. For private or obscured locations, remind observers not to trespass "
    "or seek exact coordinates. For owls or roosting birds, emphasize safe distance and zero "
    "playback or baiting; for threatened taxa and amphibians, advise against handling or "
    "disturbing cover objects and wetland margins. Keep the headline under 200 characters and "
    "every other field under 400 characters."
)


class BriefingValidationError(ValueError):
    """Raised when an OpenAI Responses API payload fails strict schema validation."""


@dataclass(frozen=True, slots=True)
class BriefingBatchResult:
    """Result of enriching active BoardAlerts with cached, OpenAI, or fallback briefings."""

    alerts: tuple[BoardAlert, ...]
    openai_calls: int
    fallback_briefings: int
    cached_briefings: int
    updated_alert_ids: frozenset[str]


def _truncate_text(text: str, max_chars: int) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max_chars - 1].rstrip() + "…"


def _is_owl_or_roost_species(alert: BoardAlert) -> bool:
    code = alert.species_code.strip().lower()
    return "owl" in alert.common_name.lower() or code in {"snwowl1", "grgowl", "nohowl", "borowl"}


def build_openai_responses_payload(
    alert: BoardAlert,
    *,
    model_name: str = OPENAI_MODEL,
) -> dict[str, Any]:
    """Build an OpenAI Responses API strict JSON Schema request body for one alert."""
    alert_context = {
        "alert_id": alert.alert_id,
        "species": {
            "common_name": alert.common_name,
            "scientific_name": alert.scientific_name,
            "rarity_tier": alert.rarity_tier,
            "taxon_group": alert.taxon_group,
            "data_source": alert.data_source,
            "is_threatened": alert.is_threatened,
        },
        "location": {
            "hotspot_name": alert.hotspot_name,
            "county_name": alert.county_name,
            "ontario_region": alert.ontario_region,
            "is_private_location": alert.is_private_location,
        },
        "sightings": {
            "first_seen_at": alert.first_seen_at,
            "last_seen_at": alert.last_seen_at,
            "confirmation_count": alert.confirmation_count,
            "observer_count": alert.observer_count,
        },
        "odds": {
            "refind_probability": alert.refind_probability,
            "implied_odds": alert.implied_odds,
            "trend_direction": alert.trend_direction,
            "probability_delta": alert.probability_delta,
            "scoring_factors": [factor.to_dict() for factor in alert.scoring_factors],
        },
        "weather": alert.weather.to_dict() if alert.weather is not None else None,
    }
    return {
        "model": model_name,
        "instructions": _ANALYST_INSTRUCTIONS,
        "input": json.dumps(alert_context, ensure_ascii=False),
        "text": {"format": FIELD_BRIEFING_JSON_SCHEMA},
        # Reasoning tokens count toward max_output_tokens and add latency, so the default
        # effort could use up the reply budget or the request timeout before any JSON.
        "reasoning": {"effort": OPENAI_REASONING_EFFORT},
        "max_output_tokens": OPENAI_MAX_OUTPUT_TOKENS,
        "store": False,
    }


def _extract_output_text(response_payload: Any) -> str:
    if not isinstance(response_payload, Mapping):
        raise BriefingValidationError("OpenAI response payload must be a JSON object")

    direct_text = response_payload.get("output_text")
    if isinstance(direct_text, str) and direct_text.strip():
        return direct_text

    output_items = response_payload.get("output")
    if not isinstance(output_items, Sequence) or isinstance(output_items, (str, bytes)):
        raise BriefingValidationError("OpenAI response missing output text")

    text_chunks: list[str] = []
    for item in output_items:
        if not isinstance(item, Mapping):
            continue
        # Working notes can arrive as a separate message ahead of the final JSON answer.
        if item.get("phase") == "commentary":
            continue
        content_blocks = item.get("content")
        if not isinstance(content_blocks, Sequence) or isinstance(content_blocks, (str, bytes)):
            continue
        for block in content_blocks:
            if not isinstance(block, Mapping):
                continue
            if block.get("type") == "refusal":
                raise BriefingValidationError("OpenAI response contained a refusal block")
            text_val = block.get("text")
            if isinstance(text_val, str) and text_val.strip():
                text_chunks.append(text_val)

    if not text_chunks:
        raise BriefingValidationError("OpenAI response contained no text output")
    return "".join(text_chunks)


def extract_and_validate_briefing(
    response_payload: Any,
    *,
    generated_at: str,
    model_name: str = OPENAI_MODEL,
) -> FieldBriefing:
    """Extract and strictly validate a structured FieldBriefing from OpenAI output."""
    raw_text = _extract_output_text(response_payload)
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise BriefingValidationError(f"Invalid briefing JSON: {exc}") from exc

    if not isinstance(parsed, Mapping):
        raise BriefingValidationError("Parsed briefing JSON must be an object")

    expected_keys = set(_REQUIRED_BRIEFING_KEYS)
    actual_keys = set(parsed.keys())
    if actual_keys != expected_keys:
        raise BriefingValidationError(
            f"Unexpected briefing keys: {sorted(actual_keys)} != {sorted(expected_keys)}"
        )

    cleaned: dict[str, str] = {}
    for key in _REQUIRED_BRIEFING_KEYS:
        val = parsed.get(key)
        if not isinstance(val, str) or not val.strip():
            raise BriefingValidationError(f"Field '{key}' must be a non-empty string")
        normalized = " ".join(val.split())
        max_len = BRIEFING_HEADLINE_MAX_CHARS if key == "headline" else BRIEFING_BODY_MAX_CHARS
        if len(normalized) > max_len:
            raise BriefingValidationError(
                f"Field '{key}' exceeds max length ({len(normalized)} > {max_len})"
            )
        cleaned[key] = normalized

    return FieldBriefing(
        headline=cleaned["headline"],
        odds_rationale=cleaned["odds_rationale"],
        weather_and_habitat_notes=cleaned["weather_and_habitat_notes"],
        field_considerations=cleaned["field_considerations"],
        generated_at=generated_at,
        is_fallback=False,
        model_name=model_name,
    )


def build_fallback_briefing(alert: BoardAlert, *, generated_at: str) -> FieldBriefing:
    """Synthesize a deterministic, factual FieldBriefing from scoring factors and weather."""
    pct = round(alert.refind_probability * 100)
    headline = _truncate_text(
        f"{alert.common_name} at {alert.hotspot_name}: {pct}% refind odds ({alert.implied_odds}).",
        BRIEFING_HEADLINE_MAX_CHARS,
    )

    factor_summary = (
        ", ".join(f"{factor.label} ({factor.impact:+.2f})" for factor in alert.scoring_factors[:4])
        if alert.scoring_factors
        else "Standard recency and access weighting"
    )
    odds_rationale = _truncate_text(
        f"{alert.confirmation_count} checklist(s) from {alert.observer_count} observer(s) "
        f"in {alert.ontario_region}; key drivers: {factor_summary}.",
        BRIEFING_BODY_MAX_CHARS,
    )

    if alert.weather is not None:
        weather_notes = _truncate_text(
            f"Current telemetry: {alert.weather.summary}.",
            BRIEFING_BODY_MAX_CHARS,
        )
    else:
        weather_notes = (
            "Local Open-Meteo telemetry unavailable for this cycle; verify wind and precipitation "
            "conditions locally before heading out."
        )

    considerations: list[str] = []
    if alert.is_private_location:
        if alert.data_source == "inaturalist":
            considerations.append(
                "Obscured or restricted location: coordinates are coarsened to protect sensitive "
                "habitat or observer privacy; do not trespass or solicit exact pins."
            )
        else:
            considerations.append(
                "Private property sighting: view strictly from public roadsides and respect "
                "homeowner privacy."
            )
    else:
        considerations.append(
            "Public hotspot: stay on designated trails and park only in marked areas."
        )
    if _is_owl_or_roost_species(alert):
        considerations.append(
            "Maintain generous distance from roosting owls and avoid playback or baiting."
        )
    if alert.is_threatened:
        considerations.append(
            "Sensitive/threatened taxon: minimize disturbance and avoid sharing exact "
            "micro-habitat."
        )
    if alert.taxon_group == "amphibians":
        considerations.append(
            "Avoid handling amphibians or disturbing cover logs and vernal pool margins."
        )
    field_considerations = _truncate_text(" ".join(considerations), BRIEFING_BODY_MAX_CHARS)

    return FieldBriefing(
        headline=headline,
        odds_rationale=odds_rationale,
        weather_and_habitat_notes=weather_notes,
        field_considerations=field_considerations,
        generated_at=generated_at,
        is_fallback=True,
        model_name="deterministic-fallback",
    )


def select_briefing_candidates(
    eligible_alerts: Sequence[BoardAlert],
    *,
    max_calls: int = MAX_BRIEFINGS_PER_RUN,
) -> tuple[tuple[BoardAlert, ...], tuple[BoardAlert, ...]]:
    """Prioritize new high-probability alerts and largest line moves within max_calls."""
    if max_calls <= 0:
        return ((), tuple(eligible_alerts))

    prioritized = sorted(
        eligible_alerts,
        key=lambda alert: (
            0 if alert.trend_direction == "new" else 1,
            -alert.refind_probability
            if alert.trend_direction == "new"
            else -abs(alert.probability_delta),
            -alert.refind_probability,
            alert.alert_id,
        ),
    )
    return (tuple(prioritized[:max_calls]), tuple(prioritized[max_calls:]))


async def generate_field_briefing(
    alert: BoardAlert,
    *,
    api_key: str | None,
    post_json: PostJsonCallable,
    generated_at: str,
    model_name: str = OPENAI_MODEL,
    url: str = OPENAI_RESPONSES_URL,
    timeout_seconds: float = OPENAI_TIMEOUT_SECONDS,
) -> FieldBriefing:
    """Generate an OpenAI briefing for one alert, falling back cleanly on any failure."""
    if not isinstance(api_key, str) or not api_key.strip():
        return build_fallback_briefing(alert, generated_at=generated_at)

    headers = {
        "Authorization": f"Bearer {api_key.strip()}",
        "Content-Type": "application/json",
    }
    payload = build_openai_responses_payload(alert, model_name=model_name)

    try:
        response = await post_json(url, headers, payload, timeout_seconds)
        return extract_and_validate_briefing(
            response,
            generated_at=generated_at,
            model_name=model_name,
        )
    except Exception as exc:
        logger.warning(
            "Falling back to deterministic briefing alert_id=%s reason=%s",
            alert.alert_id,
            exc,
        )
        return build_fallback_briefing(alert, generated_at=generated_at)


async def enrich_alerts_with_briefings(
    alerts: Sequence[BoardAlert],
    *,
    needs_briefing_ids: frozenset[str] | set[str],
    api_key: str | None,
    post_json: PostJsonCallable,
    generated_at: str,
    model_name: str = OPENAI_MODEL,
    url: str = OPENAI_RESPONSES_URL,
    timeout_seconds: float = OPENAI_TIMEOUT_SECONDS,
    max_calls: int = MAX_BRIEFINGS_PER_RUN,
) -> BriefingBatchResult:
    """Attach cached, live OpenAI (capped at max_calls), or fallback briefings to alerts."""
    eligible = [alert for alert in alerts if alert.alert_id in needs_briefing_ids]
    selected, overflow = select_briefing_candidates(eligible, max_calls=max_calls)

    generated_by_id: dict[str, FieldBriefing] = {}
    openai_calls = 0
    fallback_count = 0
    has_key = isinstance(api_key, str) and bool(api_key.strip())

    for alert in selected:
        if has_key:
            openai_calls += 1
        briefing = await generate_field_briefing(
            alert,
            api_key=api_key,
            post_json=post_json,
            generated_at=generated_at,
            model_name=model_name,
            url=url,
            timeout_seconds=timeout_seconds,
        )
        generated_by_id[alert.alert_id] = briefing
        if briefing.is_fallback:
            fallback_count += 1

    for alert in overflow:
        generated_by_id[alert.alert_id] = build_fallback_briefing(alert, generated_at=generated_at)
        fallback_count += 1

    enriched: list[BoardAlert] = []
    cached_count = 0
    updated_ids: set[str] = set()

    for alert in alerts:
        if alert.alert_id in generated_by_id:
            enriched.append(replace(alert, briefing=generated_by_id[alert.alert_id]))
            updated_ids.add(alert.alert_id)
        elif alert.briefing is not None:
            enriched.append(alert)
            cached_count += 1
        else:
            # Ensure every active card always carries a briefing even if D1 lacked a row.
            enriched.append(
                replace(
                    alert,
                    briefing=build_fallback_briefing(alert, generated_at=generated_at),
                )
            )
            fallback_count += 1
            updated_ids.add(alert.alert_id)

    return BriefingBatchResult(
        alerts=tuple(enriched),
        openai_calls=openai_calls,
        fallback_briefings=fallback_count,
        cached_briefings=cached_count,
        updated_alert_ids=frozenset(updated_ids),
    )
