#!/usr/bin/env bash
# Build step for this Worker in Cloudflare Workers Builds. The type check and tests run first and
# any failure stops the build. The real IDs are filled in afterwards, so tests never see them.
set -euo pipefail
cd "$(dirname "$0")/.."

npm ci
npm run check
node scripts/set-ids.ts
