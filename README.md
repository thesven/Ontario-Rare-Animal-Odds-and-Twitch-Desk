# Ontario Wildlife & Rare Bird Odds Desk

Real-time wildlife sightings and refind-probability ("odds") board across Ontario (`CA-ON`), running on **Cloudflare Python Workers**, **D1**, **Workers KV**, **Cron Triggers**, and **Static Assets** with event-gated **OpenAI** structured JSON briefings.

**Live site:** [wildlife-twitch.mikesvendsen.net](https://wildlife-twitch.mikesvendsen.net/)

## Key Features

- **Multi-Source Wildlife Ingestion:** Pulls notable bird observations from **eBird API 2.0**, photo-backed sightings across 4 taxa (**Birds**, **Mammals**, **Amphibians**, **Insects**) from **iNaturalist v1**, and local weather context from **Open-Meteo** every 30 minutes.
- **Deterministic Refind Odds:** Computes recency-weighted refind probabilities, American odds equivalents, and line-movement trends across 9 Ontario corridors (`CA-ON-*`) in pure Python (`src/twitch_desk/`).
- **Event-Gated AI Briefings:** Calls OpenAI (`gpt-4.1-mini` structured JSON outputs) *only* during scheduled cron runs when a new alert appears or `refind_probability` shifts past threshold—never on visitor requests.
- **Zero-Origin-Hit Visitor Reads:** Visitor traffic on `/api/board` reads exclusively from pre-computed **Workers KV** snapshots with `ETag` (`304`) and `stale-while-revalidate` headers, triggering **0** upstream API, D1, or LLM calls per visit.
- **Interactive Edge Frontend:** Dark-mode editorial UI with self-hosted typography, MapLibre GL corridor map, SVG market telemetry charts, and a native `<dialog>` species briefing drawer.
- **Privacy-First Telemetry:** Optional GA4 instrumentation (`public/analytics.js`) respecting `Do Not Track`, `Global Privacy Control`, and `localhost` exclusion ([docs/ANALYTICS.md](docs/ANALYTICS.md)).

## Architecture Overview

```text
Cron (*/30 * * * *)
  ├── eBird API 2.0 (CA-ON notable birds)
  ├── iNaturalist v1 (Aves, Mammalia, Amphibia, Insecta w/ photos)
  └── Open-Meteo (local weather telemetry)
        │
        ▼
Cloudflare Python Worker (src/entry.py + src/twitch_desk/)
  ├── Normalize, cross-source merge & deterministic scoring
  ├── Persist state, odds history & cached briefings -> Cloudflare D1
  ├── Generate event-gated briefings -> OpenAI (only on new/shifted lines)
  └── Publish pre-computed board snapshot -> Workers KV (BOARD_KV)
        │
        ▼
Visitor Requests (https://wildlife-twitch.mikesvendsen.net/)
  ├── /           -> Static Assets (public/)
  ├── /api/board  -> Workers KV snapshot (0 D1 / API / LLM calls)
  └── /api/config -> Public runtime config (GA4 Measurement ID)
```

## Repository Layout

- `src/entry.py`: Cloudflare `WorkerEntrypoint` (`fetch` edge API + `scheduled` cron trigger)
- `src/twitch_desk/`: Pure-Python domain package (`board.py`, `briefing.py`, `config.py`, `ebird.py`, `inaturalist.py`, `merge.py`, `models.py`, `pipeline.py`, `regions.py`, `scoring.py`, `storage.py`, `weather.py`)
- `public/`: Single-page frontend (`index.html`, `app.js`, `charts.js`, `map.js`, `analytics.js`, `styles.css`, self-hosted `fonts/`)
- `migrations/`: Cloudflare D1 SQLite migrations (`0001`–`0004`)
- `tests/`: `pytest` unit, Worker handler, end-to-end pipeline, and frontend contract tests
- `docs/`: [PRD.md](docs/PRD.md), [STORIES.md](docs/STORIES.md), and [ANALYTICS.md](docs/ANALYTICS.md)

## Local Setup

1. Install Python dependencies (Python 3.14 via `uv`):

   ```bash
   uv sync
   ```

2. Create your local Worker secrets file (never committed):

   ```bash
   cp .dev.vars.example .dev.vars
   # Add your EBIRD_API_KEY (required) and OPENAI_API_KEY (optional; deterministic fallback used if omitted)
   ```

3. Apply local D1 migrations:

   ```bash
   npx --yes wrangler d1 migrations apply DB --local -y
   ```

4. Sync Worker runtime modules and run locally:

   ```bash
   uv run pywrangler sync
   uv run pywrangler dev
   ```

5. Trigger the local cron handler to populate local D1 and KV:

   ```bash
   curl "http://localhost:8787/cdn-cgi/local/scheduled"
   ```

## Verification

Run the full test and quality suite:

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run pyright
uv run vulture && uv run deptry .
```

## Deploying to Cloudflare

`wrangler.jsonc` intentionally uses placeholder IDs (`00000000...`) for `BOARD_KV` and `DB` so account-specific resource IDs are not committed. To deploy to your own Cloudflare account:

1. Create a D1 database (`ontario-twitch-desk-db`) and KV namespace (`BOARD_KV`) in Cloudflare and update their IDs in your local/deploy config.
2. Apply remote D1 migrations:

   ```bash
   npx --yes wrangler d1 migrations apply DB --remote -y
   ```

3. Set production secrets:

   ```bash
   npx --yes wrangler secret put EBIRD_API_KEY
   npx --yes wrangler secret put OPENAI_API_KEY
   ```

4. Deploy:

   ```bash
   uv run pywrangler sync
   uv run pywrangler deploy
   ```

## Data Attribution

- **eBird API 2.0:** Notable and rare bird observations for `CA-ON`.
- **iNaturalist API v1:** Community wildlife observations with photos across `Aves`, `Mammalia`, `Amphibia`, and `Insecta`.
- **Open-Meteo:** Weather forecast data used under **CC-BY 4.0**.

## AI Coding Agents

Antigravity, OpenAI Codex, and Claude Code share the same project instructions ([AGENTS.md](AGENTS.md), [CLAUDE.md](CLAUDE.md)), lifecycle hooks (`.agents/hooks/`), and guardrails.

## License

[MIT](LICENSE)
