# Ontario Rare Bird Odds & Twitch Desk

Real-time birding intelligence and refind-probability ("odds") board for notable and rare bird sightings across Ontario (`CA-ON`), built on Cloudflare's Free Tier with Python Workers, D1, Workers KV, Cron Triggers, Static Assets, and event-gated OpenAI structured JSON briefings.

See [docs/PRD.md](docs/PRD.md) for the full product specification, [docs/STORIES.md](docs/STORIES.md) for the ordered V1 implementation stories, and [AGENTS.md](AGENTS.md) for agent commands and engineering rules.

## Architecture Overview

- **Edge API & Cron (`src/entry.py`):** Cloudflare Python Worker (`WorkerEntrypoint`) serving `/api/health`, `/api/board` (read directly from Workers KV), static assets from `public/`, and a `scheduled` cron trigger for background ingestion.
- **Domain Logic (`src/twitch_desk/`):** Pure-Python scoring, implied odds calculation, state-change detection, and snapshot serialization—testable natively with `pytest`.
- **Persistence (`migrations/`):** Cloudflare D1 (SQLite) tables for normalized alerts, probability history snapshots, and cached AI briefings.
- **Frontend (`public/`):** Single-page web UI served via Cloudflare Workers Static Assets.

## Local Setup

1. Install Python dependencies (Python 3.14 via `uv`):

   ```bash
   uv sync
   ```

2. Create your local Worker secrets file (never committed):

   ```bash
   cp .dev.vars.example .dev.vars
   ```

3. Apply local D1 migrations:

   ```bash
   npx --yes wrangler d1 migrations apply DB --local -y
   ```

4. Run the Worker locally:

   ```bash
   uv run pywrangler dev
   ```

5. Trigger the local cron handler:

   ```bash
   curl "http://localhost:8787/__scheduled?cron=*/30+*+*+*+*"
   ```

## Verification

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run vulture && uv run deptry .
```

## AI Coding Agents (Antigravity, OpenAI Codex, Claude Code)

All three agents share the same instructions, hook scripts, and workspace skills:

| Capability | Antigravity | OpenAI Codex | Claude Code |
|---|---|---|---|
| Instructions | `AGENTS.md` | `AGENTS.md` | `CLAUDE.md` (`@AGENTS.md`) |
| Lifecycle Hooks | `.agents/hooks.json` | `.codex/hooks.json` | `.claude/settings.json` |
| Shared Hook Scripts | `.agents/hooks/` | `.agents/hooks/` | `.agents/hooks/` |
| Secret & Command Guards | `guard.sh` (`run_command` + `read_file`) | `.codex/rules/guard.rules` + `guard.sh` | `permissions.deny` + `guard.sh` |
| Workspace Skills | `.agents/skills/` | `.agents/skills/` | `.claude/skills/` (symlinked) |
| Context7 MCP | Global/plugin config | `.codex/config.toml` | `.mcp.json` |

- **Antigravity:** Enable the Context7 and Cloudflare plugins if not already active globally.
- **OpenAI Codex:** Trust this repository and approve project hooks (`/hooks`) on first session.
- **Claude Code:** Install `pyright` globally (`npm i -g pyright`) if using `pyright-lsp`.
