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
   npx --yes wrangler d1 migrations apply DB --local -y
   ```

3. Start the local Worker runtime (`workerd` + Pyodide):

   ```bash
   uv run pywrangler dev
   ```

4. Trigger the scheduled `CA-ON` ingestion cron locally:

   ```bash
   curl "http://localhost:8787/cdn-cgi/local/scheduled"
   ```
   *(Note: With Static Assets enabled in Wrangler 4.170+, `/__scheduled` returns `404`; Local Explorer is also available at `http://localhost:8787/cdn-cgi/local/explorer`.)*

5. Check edge endpoints:
   - `GET http://localhost:8787/api/health`
   - `GET http://localhost:8787/api/board`
6. When stopping a background `pywrangler dev` session outside the host task manager, verify no `node`/`workerd` child processes remain bound to `:8787` (`lsof -iTCP:8787 -sTCP:LISTEN`), as `pkill -P` on the outer `uv` process leaves grandchildren running.

## D1 Migrations

- Place incremental SQL migrations in `migrations/` (`0002_<name>.sql`, etc.).
- Test locally with `npx --yes wrangler d1 migrations apply DB --local -y` and inspect tables with:

  ```bash
  npx --yes wrangler d1 execute DB --local --command "SELECT name FROM sqlite_master WHERE type='table';"
  ```

## Adding Dependencies Safely

- Prefer Python stdlib or Workers Web APIs (`js.fetch` / `workers`) over new dependencies.
- Keep `workers-runtime-sdk`, `workers-py`, and `uv>=0.13.4` in `[dependency-groups].dev` only (`pywrangler` requires `uv >= 0.13.4`, which `.venv/bin/uv` provides even when host `uv` is older).
- Any runtime dependency added to `[project].dependencies` must be pure-Python (`py3-none-any`) or a Pyodide-supported wheel.
- After changing dependencies in `pyproject.toml`, run `uv run pywrangler sync` to regenerate `pylock.toml` (committed). Keep generated `.venv-workers/` and `python_modules/` gitignored and excluded in `[tool.ruff]`, `[tool.pyright]`, and `[tool.deptry]`.
- Keep domain logic under `src/twitch_desk/` free of `workers`/`js`/`pyodide` imports so `uv run pytest` runs natively in CPython 3.14.

## Pyodide, `workers-runtime-sdk`, & D1 Pitfalls

- Base Pyodide in `workerd` has no `/usr/share/zoneinfo` or `tzdata` package: `zoneinfo.ZoneInfo("America/Toronto")` succeeds in host CPython `pytest` yet fails in `pywrangler dev` with `ZoneInfoNotFoundError`. Reuse `twitch_desk.ebird.ONTARIO_TIMEZONE` (pure-Python `datetime.tzinfo`) or `datetime.UTC` in `src/`, and smoke-test new `src/` modules against `uv run pywrangler dev` (`GET /api/health`).
- `workers.Response.json` is an async instance method (`await resp.json()`), not a factory classmethod — build JSON responses with `Response(json.dumps(payload), headers={"content-type": "application/json; charset=utf-8"})`.
- Inside `Default(WorkerEntrypoint)`, always read bindings from `self.env` (`self.env.DB`, `self.env.BOARD_KV`) rather than the raw `env` parameter in `scheduled(self, controller, env, ctx)`, because `WorkerEntrypoint` wraps `self.env` for Python/JS marshaling.
- D1/SQLite `ALTER TABLE` supports only one `ADD COLUMN` per statement, and any `NOT NULL` column added via `ALTER TABLE` must declare a constant `DEFAULT`.
- When testing pure-Python import isolation in `src/twitch_desk/`, inspect AST import nodes (`ast.parse`) rather than substring matching (`"import js"` false-positives on `import json`).
