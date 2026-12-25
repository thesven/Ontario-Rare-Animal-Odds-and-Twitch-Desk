# AGENTS.md

Instructions for AI coding agents working in this repo. Keep it short: every line is loaded into every session.

## What this is

Real-time birding intelligence and refind-probability ("odds") board for notable and rare bird sightings across Ontario (`CA-ON`), running on Cloudflare Python Workers, D1, Workers KV, Cron Triggers, and Static Assets with event-gated OpenAI structured JSON briefings. Full product spec: `docs/PRD.md`.

## Commands

Run these yourself; don't ask the user to.

| Task | Command |
|---|---|
| Install | `uv sync` |
| Test (all) | `uv run pytest` |
| Test (one) | `uv run pytest tests/test_board.py -k name` |
| Lint + format | `uv run ruff check --fix . && uv run ruff format .` |
| Type check | `uv run pyright` |
| Dead code | `uv run vulture && uv run deptry .` |
| Migrate D1 (local) | `npx --yes wrangler d1 migrations apply DB --local -y` |
| Sync Worker deps | `uv run pywrangler sync` |
| Run locally | `uv run pywrangler dev` |
| Trigger cron locally | `curl "http://localhost:8787/cdn-cgi/local/scheduled"` |

## Layout

- `src/entry.py`: Cloudflare `WorkerEntrypoint` (`fetch` edge API + `scheduled` cron trigger)
- `src/twitch_desk/`: Pure-Python domain package (`config.py`, `board.py`, and future `ingest`, `scoring`, `briefing`, `storage` modules)
- `public/`: Single-page web frontend served by Cloudflare Workers Static Assets
- `migrations/`: D1 SQLite schema migrations
- `tests/`: `pytest` unit and Worker handler tests mirroring `src/`
- `tests/js/`: Node tests for browser modules in `public/`. `tests/test_light.py` runs them, so `uv run pytest` covers them and needs Node on the path
- `docs/PRD.md`, `docs/STORIES.md`: Product Requirements Document and ordered V1 implementation stories
- `mcp/`: Separate TypeScript Worker, the read-only MCP server over the shareable board copy. It has its own `package.json`, `wrangler.jsonc`, migrations, tests and `README.md`; run `npm ci && npm run check` there
- `.agents/`, `.codex/`, `.claude/`: Shared hooks, skills, guardrails, and MCP configs for Antigravity, OpenAI Codex, and Claude Code (`CLAUDE.md` imports `AGENTS.md`)

## Rules

- Verify by running: a change is done when `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`, `uv run pyright`, `uv run vulture`, and `uv run deptry .` all pass, not when the code looks right.
- Add or update a test with every behaviour change. Fix flaky tests; never retry them until green.
- Don't add a dependency for what Python stdlib or Workers Web APIs can do; runtime packages must be pure-Python or Pyodide-supported wheels. Ask before adding one.
- Comments describe what the code does and why, never edit history ("added", "fixed", ticket numbers).
- Never read or print secrets (`.env`, `.dev.vars`, keys). Use `.dev.vars.example` for variable names.
- The repo is public: never commit an MCP key, a test key or a real KV or D1 ID. `mcp/` tests make their keys at run time.
- When the shareable copy's layout changes, raise `SHAREABLE_SCHEMA_VERSION` and update `mcp/src/board.ts` with it.
- Never force-push, rewrite shared history, or commit to `main` directly (use feature branches).
- Keep agent customizations compatible across all three supported harnesses: Antigravity (`.agents/`), OpenAI Codex (`.codex/`), and Claude Code (`.claude/`, `CLAUDE.md`).
- Zero LLM calls on visitor requests: OpenAI calls run only inside `scheduled` ingestion when a new alert appears or `refind_probability` moves past threshold, using strict JSON Schema validation, timeouts, and fallback copy.
- Frontend reads hit pre-computed KV (`BOARD_KV`) snapshots; D1 (`DB`) stores normalized state, probability history, and cached briefings.
- Keep `ONTARIO_REGIONS` (`src/twitch_desk/config.py`) and `REGION_BOUNDS` (`src/twitch_desk/regions.py`) as the single source of truth for the 9 Ontario birding corridors across ingestion, UI filters, and map bounds; verify eBird `CA-ON-*` codes against Statoids HASC (`CA-ON-PL` = Peel vs `CA-ON-PE` = Prince Edward; `CA-ON-DR` = Durham vs `CA-ON-DF` = Dufferin).

## Gotchas

- Cloudflare Python Workers execute `src/entry.py` with `src/` on `sys.path` in Pyodide (Python 3.14). Always import local packages as `from twitch_desk... import ...`, never `from src.twitch_desk...`.
- `workers`, `js`, and `pyodide` are injected by the Cloudflare runtime in production; keep `workers-runtime-sdk`, `workers-py`, and `uv>=0.13.4` (so `.venv/bin/uv` satisfies `pywrangler`) in `[dependency-groups].dev` only—never in `[project].dependencies`.
- Keep deterministic scoring, state-change diffs, and schema validation pure-Python inside `src/twitch_desk/` (free of `js`/`workers` bindings) so `pytest` runs natively in CPython.
- Pyodide in `workerd` does not bundle IANA `tzdata`, so `zoneinfo.ZoneInfo(...)` passes in host CPython `pytest` but crashes the Worker at import time with `ZoneInfoNotFoundError`; use `ONTARIO_TIMEZONE` (`src/twitch_desk/ebird.py`) or `datetime.UTC` in `src/`.
- `.agents/hooks/format.sh` runs `ruff check --fix` after every individual `edit_file` call—even when multiple edits to the same file are issued in parallel in one turn—and immediately strips unused imports (`F401`); always place the usage edit before the top-level import edit, or combine them.
