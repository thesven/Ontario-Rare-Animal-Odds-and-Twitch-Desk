"""Cloudflare Python Worker entrypoint for Ontario Rare Bird Odds & Twitch Desk."""

import json
from datetime import UTC, datetime
from urllib.parse import urlparse

from workers import Response, WorkerEntrypoint

from twitch_desk.board import build_empty_board_snapshot
from twitch_desk.config import BOARD_SNAPSHOT_KV_KEY, REGION_CODE


def _json_response(payload: object, *, cache_control: str | None = None) -> Response:
    headers = {"content-type": "application/json; charset=utf-8"}
    if cache_control is not None:
        headers["cache-control"] = cache_control
    return Response(json.dumps(payload), headers=headers)


class Default(WorkerEntrypoint):
    """Edge HTTP router and scheduled ingestion entrypoint."""

    async def fetch(self, request) -> Response:
        """Serve edge API endpoints from KV and fall back to static assets."""
        path = urlparse(request.url).path

        if path == "/api/health":
            return _json_response({"status": "ok", "region": REGION_CODE})

        if path == "/api/board":
            board_kv = getattr(self.env, "BOARD_KV", None)
            if board_kv is not None:
                cached = await board_kv.get(BOARD_SNAPSHOT_KV_KEY)
                if cached:
                    return Response(
                        cached,
                        headers={
                            "content-type": "application/json; charset=utf-8",
                            "cache-control": "public, max-age=60",
                        },
                    )

            payload = build_empty_board_snapshot(datetime.now(UTC).isoformat())
            return _json_response(payload)

        assets = getattr(self.env, "ASSETS", None)
        if assets is not None:
            return await assets.fetch(request)

        return Response("Not Found", status=404)

    async def scheduled(self, controller, env, ctx) -> None:
        """Run periodic CA-ON sighting ingestion, scoring, and KV snapshot publishing."""
        _ = (env, ctx)
        print(f"Scheduled tick for {REGION_CODE} (cron={controller.cron})")
