"""Cloudflare Python Worker entrypoint for Ontario Rare Bird Odds & Twitch Desk."""

import asyncio
import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from http import HTTPMethod
from typing import Any
from urllib.parse import urlparse

from workers import Response, WorkerEntrypoint, fetch

from twitch_desk.board import build_empty_board_snapshot
from twitch_desk.config import (
    BOARD_SCHEMA_VERSION,
    BOARD_SNAPSHOT_KV_KEY,
    DEFAULT_PROBABILITY_SHIFT_THRESHOLD,
    OPENAI_MODEL,
    REGION_CODE,
)
from twitch_desk.inaturalist import normalize_inaturalist_observations
from twitch_desk.pipeline import run_ingestion_pipeline

_BOARD_CACHE_CONTROL = "public, max-age=60, stale-while-revalidate=300"
_MAX_INGEST_OBSERVATIONS = 350


def _compute_weak_etag(payload_text: str) -> str:
    digest = hashlib.sha256(payload_text.encode("utf-8")).hexdigest()[:16]
    return f'W/"{digest}"'


def _get_header(headers: Any, name: str) -> str | None:
    if headers is None:
        return None
    target = name.lower()
    if hasattr(headers, "get"):
        direct = headers.get(name) or headers.get(target)
        if direct is not None:
            return str(direct)
    if hasattr(headers, "items"):
        for key, value in headers.items():
            if str(key).lower() == target:
                return str(value)
    return None


def _etag_matches(if_none_match: str | None, etag: str) -> bool:
    if not if_none_match:
        return False
    cleaned = if_none_match.strip()
    if cleaned == "*":
        return True
    candidates = [item.strip() for item in cleaned.split(",") if item.strip()]
    return etag in candidates or etag.removeprefix("W/") in [
        c.removeprefix("W/") for c in candidates
    ]


def _json_response(
    payload: object,
    *,
    status: int = 200,
    headers: dict[str, str] | None = None,
    head_only: bool = False,
) -> Response:
    response_headers = {
        "content-type": "application/json; charset=utf-8",
        "x-content-type-options": "nosniff",
    }
    if headers:
        response_headers.update(headers)
    body = "" if head_only else json.dumps(payload)
    return Response(body, status=status, headers=response_headers)


async def _fetch_json_worker(
    url: str,
    headers: dict[str, str],
    *,
    timeout_seconds: float = 10.0,
) -> Any:
    resp = await asyncio.wait_for(
        fetch(url, method=HTTPMethod.GET, headers=headers),
        timeout=timeout_seconds,
    )
    if int(resp.status) < 200 or int(resp.status) >= 300:
        raise RuntimeError(f"GET {url} failed with HTTP {resp.status}")
    return json.loads(await resp.text())


async def _post_json_worker(
    url: str,
    headers: dict[str, str],
    body: dict[str, Any],
    timeout_seconds: float,
) -> Any:
    resp = await asyncio.wait_for(
        fetch(url, method=HTTPMethod.POST, headers=headers, body=json.dumps(body)),
        timeout=timeout_seconds,
    )
    if int(resp.status) < 200 or int(resp.status) >= 300:
        raise RuntimeError(f"POST {url} failed with HTTP {resp.status}")
    return json.loads(await resp.text())


class Default(WorkerEntrypoint):
    """Edge HTTP router and scheduled ingestion entrypoint."""

    async def fetch(self, request) -> Response:
        """Serve edge API endpoints from KV and fall back to static assets."""
        path = urlparse(request.url).path
        method = str(getattr(request, "method", "GET") or "GET").upper()

        if path == "/api/ingest-inat":
            if method != "POST":
                return _json_response(
                    {"error": "Method Not Allowed"},
                    status=405,
                    headers={"allow": "POST"},
                )
            return await self._handle_ingest_inat(request)

        if path.startswith("/api/") and method not in ("GET", "HEAD"):
            return _json_response(
                {"error": "Method Not Allowed"},
                status=405,
                headers={"allow": "GET, HEAD"},
            )

        is_head = method == "HEAD"

        if path == "/api/health":
            return _json_response(
                {
                    "status": "ok",
                    "region": REGION_CODE,
                    "schema_version": BOARD_SCHEMA_VERSION,
                },
                head_only=is_head,
            )

        if path == "/api/config":
            raw_id = getattr(self.env, "GA_MEASUREMENT_ID", "")
            ga_id = str(raw_id).strip() if isinstance(raw_id, str) else ""
            return _json_response(
                {"ga_measurement_id": ga_id},
                headers={"cache-control": "public, max-age=300"},
                head_only=is_head,
            )

        if path == "/api/board":
            board_kv = getattr(self.env, "BOARD_KV", None)
            cached: str | None = None
            if board_kv is not None:
                cached = await board_kv.get(BOARD_SNAPSHOT_KV_KEY)

            body_text = (
                cached
                if cached
                else json.dumps(build_empty_board_snapshot(datetime.now(UTC).isoformat()))
            )
            etag = _compute_weak_etag(body_text)
            headers = {
                "content-type": "application/json; charset=utf-8",
                "cache-control": _BOARD_CACHE_CONTROL,
                "etag": etag,
                "x-content-type-options": "nosniff",
            }
            if_none_match = _get_header(getattr(request, "headers", None), "if-none-match")
            if _etag_matches(if_none_match, etag):
                return Response("", status=304, headers=headers)
            return Response("" if is_head else body_text, status=200, headers=headers)

        if path.startswith("/api/"):
            return _json_response({"error": "Not Found"}, status=404, head_only=is_head)

        assets = getattr(self.env, "ASSETS", None)
        if assets is not None:
            return await assets.fetch(request)

        return Response("Not Found", status=404, headers={"x-content-type-options": "nosniff"})

    async def _handle_ingest_inat(self, request: Any) -> Response:
        secret = getattr(self.env, "INGEST_SECRET", None)
        if not isinstance(secret, str) or not secret.strip():
            return _json_response({"error": "INGEST_SECRET not configured"}, status=503)

        auth_header = _get_header(getattr(request, "headers", None), "authorization") or ""
        prefix = "Bearer "
        token = auth_header[len(prefix) :].strip() if auth_header.startswith(prefix) else ""
        if not token or not hmac.compare_digest(token, secret.strip()):
            return _json_response({"error": "Unauthorized"}, status=401)

        ebird_api_key = getattr(self.env, "EBIRD_API_KEY", None)
        if not isinstance(ebird_api_key, str) or not ebird_api_key.strip():
            return _json_response({"error": "EBIRD_API_KEY not configured"}, status=503)

        try:
            raw_body = await request.text()
            payload = json.loads(raw_body)
        except Exception:
            return _json_response({"error": "Invalid JSON body"}, status=400)

        observations = payload.get("observations") if isinstance(payload, Mapping) else None
        if not isinstance(observations, list):
            return _json_response({"error": "Missing 'observations' list"}, status=400)

        deduped: list[Mapping[str, Any]] = []
        seen_ids: set[int] = set()
        for item in observations[:_MAX_INGEST_OBSERVATIONS]:
            if not isinstance(item, Mapping):
                continue
            obs_id = item.get("id")
            if isinstance(obs_id, int) and not isinstance(obs_id, bool):
                if obs_id in seen_ids:
                    continue
                seen_ids.add(obs_id)
            deduped.append(item)

        now_dt = datetime.now(UTC)
        inat_result = normalize_inaturalist_observations(deduped, now_utc=now_dt)

        openai_api_key = getattr(self.env, "OPENAI_API_KEY", None)
        openai_model = str(getattr(self.env, "OPENAI_MODEL", None) or OPENAI_MODEL)
        raw_threshold = getattr(self.env, "PROBABILITY_SHIFT_THRESHOLD", None)
        try:
            shift_threshold = (
                float(raw_threshold)
                if raw_threshold is not None
                else DEFAULT_PROBABILITY_SHIFT_THRESHOLD
            )
        except TypeError, ValueError:
            shift_threshold = DEFAULT_PROBABILITY_SHIFT_THRESHOLD

        try:
            result = await run_ingestion_pipeline(
                ebird_api_key=ebird_api_key,
                openai_api_key=openai_api_key if isinstance(openai_api_key, str) else None,
                db=getattr(self.env, "DB", None),
                board_kv=getattr(self.env, "BOARD_KV", None),
                fetch_json=_fetch_json_worker,
                post_json=_post_json_worker,
                now_utc=now_dt,
                inat_result_override=inat_result,
                openai_model=openai_model,
                shift_threshold=shift_threshold,
            )
        except Exception as exc:
            return _json_response({"error": f"Ingest failed: {exc}"}, status=502)

        return _json_response(
            {
                "status": "ok",
                "active_alerts": result.active_alerts,
                "inat_fetched": result.inat_fetched_raw,
                "cross_merged": result.cross_merged,
                "duration_ms": result.duration_ms,
                "grades_error": result.grades_error,
            }
        )

    async def scheduled(self, controller, env, ctx) -> None:
        """Run periodic CA-ON sighting ingestion, scoring, and KV snapshot publishing."""
        _ = (env, ctx)
        cron_expr = getattr(controller, "cron", "manual")
        ebird_api_key = getattr(self.env, "EBIRD_API_KEY", None)
        if not isinstance(ebird_api_key, str) or not ebird_api_key.strip():
            print(
                json.dumps(
                    {
                        "event": "cron_skipped",
                        "reason": "missing_ebird_api_key",
                        "region": REGION_CODE,
                        "cron": cron_expr,
                    }
                )
            )
            return

        openai_api_key = getattr(self.env, "OPENAI_API_KEY", None)
        openai_model = str(getattr(self.env, "OPENAI_MODEL", None) or OPENAI_MODEL)
        raw_threshold = getattr(self.env, "PROBABILITY_SHIFT_THRESHOLD", None)
        try:
            shift_threshold = (
                float(raw_threshold)
                if raw_threshold is not None
                else DEFAULT_PROBABILITY_SHIFT_THRESHOLD
            )
        except TypeError, ValueError:
            shift_threshold = DEFAULT_PROBABILITY_SHIFT_THRESHOLD

        try:
            result = await run_ingestion_pipeline(
                ebird_api_key=ebird_api_key,
                openai_api_key=openai_api_key if isinstance(openai_api_key, str) else None,
                db=getattr(self.env, "DB", None),
                board_kv=getattr(self.env, "BOARD_KV", None),
                fetch_json=_fetch_json_worker,
                post_json=_post_json_worker,
                openai_model=openai_model,
                shift_threshold=shift_threshold,
            )
        except Exception as exc:
            print(
                json.dumps(
                    {
                        "event": "cron_error",
                        "region": REGION_CODE,
                        "cron": cron_expr,
                        "error": str(exc),
                    }
                )
            )
            return

        print(
            json.dumps(
                {
                    "event": "cron_complete",
                    "region": REGION_CODE,
                    "cron": cron_expr,
                    "fetched": result.fetched_raw,
                    "inat_fetched": result.inat_fetched_raw,
                    "cross_merged": result.cross_merged,
                    "inat_carried_forward": result.inat_carried_forward,
                    "inat_capped": result.inat_capped,
                    "estimated_d1_rows_written": result.estimated_rows_written,
                    "skipped_malformed": result.skipped_malformed,
                    "active_alerts": result.active_alerts,
                    "openai_calls": result.openai_calls,
                    "fallback_briefings": result.fallback_briefings,
                    "cached_briefings": result.cached_briefings,
                    "d1_statements": result.d1_statements,
                    "grades_error": result.grades_error,
                    "duration_ms": result.duration_ms,
                }
            )
        )
