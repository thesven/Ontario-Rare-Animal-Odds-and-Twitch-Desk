#!/usr/bin/env bash
# Build step for Cloudflare Workers Builds. The test suite runs first and any failure stops the
# build, so a broken main is never deployed. The real KV and D1 IDs are filled in afterwards,
# because the tests read the placeholder IDs in wrangler.jsonc.
set -euo pipefail
cd "$(dirname "$0")/.."

uv run pytest
python3 scripts/set_cloudflare_ids.py
