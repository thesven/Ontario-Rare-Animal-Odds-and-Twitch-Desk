---
name: cloudflare-worker-dev
description: >-
  Use when developing, migrating D1, testing cron ingestion, or adding packages
  to this Cloudflare Python Worker repository.
---

# Cloudflare Python Worker Development

Use this workflow for local development and verification in `ontario-rare-birds-twitch-desk`.

## Local Dev & Cron Triggering

1. Ensure `.dev.vars` exists locally (copy from `.dev.vars.example`; never read or print `.dev.vars`).
2. Apply local D1 migrations before starting the Worker:

   ```bash
   npx wrangler d1 migrations apply DB --local
   ```

3. Start the local Worker runtime (`workerd` + Pyodide):

   ```bash
   uv run pywrangler dev
   ```

4. Trigger the scheduled `CA-ON` ingestion cron locally:

   ```bash
   curl "http://localhost:8787/__scheduled?cron=*/30+*+*+*+*"
   ```

5. Check edge endpoints:
   - `GET http://localhost:8787/api/health`
   - `GET http://localhost:8787/api/board`

## D1 Migrations

- Place incremental SQL migrations in `migrations/` (`0002_<name>.sql`, etc.).
- Test locally with `npx wrangler d1 migrations apply DB --local` and inspect tables with:

  ```bash
  npx wrangler d1 execute DB --local --command "SELECT name FROM sqlite_master WHERE type='table';"
  ```

## Adding Dependencies Safely

- Prefer Python stdlib or Workers Web APIs (`js.fetch` / `workers`) over new dependencies.
- Keep `workers-runtime-sdk` and `workers-py` in `[dependency-groups].dev` only.
- Any runtime dependency added to `[project].dependencies` must be pure-Python (`py3-none-any`) or a Pyodide-supported wheel.
- Keep domain logic under `src/twitch_desk/` free of `workers`/`js`/`pyodide` imports so `uv run pytest` runs natively in CPython 3.14.
