<div align="center">

<img src="docs/assets/readme-header.png" alt="Ontario Wildlife & Rare Bird Odds Desk" width="100%" />

<p>
  <a href="https://wildlife-twitch.mikesvendsen.net/">
    <img src="https://img.shields.io/badge/Live%20App-wildlife--twitch.mikesvendsen.net-4ec994?style=for-the-badge" alt="Live App" />
  </a>
  <img src="https://img.shields.io/badge/Python-3.14-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python 3.14" />
  <img src="https://img.shields.io/badge/Cloudflare-Python%20Workers-F38020?style=for-the-badge&logo=cloudflare&logoColor=white" alt="Cloudflare Python Workers" />
  <img src="https://img.shields.io/badge/Tests-216%20passing-d4af64?style=for-the-badge" alt="216 tests passing" />
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/License-MIT-75356c?style=for-the-badge" alt="MIT License" />
  </a>
</p>

<p>
  <strong>Real-time wildlife sightings, deterministic refind-probability ("odds") scoring, and event-gated AI field briefings across Ontario (<code>CA-ON</code>).</strong>
</p>

<p>
  <a href="https://wildlife-twitch.mikesvendsen.net/">Live App</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#architecture">Architecture</a> ·
  <a href="#refind-scoring-model">Scoring Model</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#api-endpoints">API</a>
</p>

</div>

---

## Why This Exists

For wildlife photographers and birders, seeing a dot on a map is only half the story. You still have to guess whether an animal was seen 20 minutes ago or 2 days ago, whether multiple observers confirmed it, and whether local wind or weather makes a trip worthwhile.

**Ontario Wildlife & Rare Bird Odds Desk** pulls notable bird reports from **eBird** and photo-backed wildlife sightings across four taxa (**Birds**, **Mammals**, **Amphibians**, **Insects**) from **iNaturalist**, enriches them with **Open-Meteo** weather telemetry, and prices every sighting into an intuitive **refind probability (`%`) and American odds line**—all served from Cloudflare's edge with **zero** upstream API, database, or LLM calls per visitor page load. Opening a briefing asks Open-Meteo for a light forecast from the visitor's own browser.

## Screenshots

<table>
  <tr>
    <td width="50%" align="center">
      <img src="docs/assets/preview-desktop.png" alt="Live refind odds board and Ontario corridor map" width="100%" />
      <br />
      <sub><strong>Live Odds Board &amp; Corridor Map</strong> — 9 Ontario corridors, dual-verified badges, trend sparklines, and clustered MapLibre markers.</sub>
    </td>
    <td width="50%" align="center">
      <img src="docs/assets/preview-briefing.png" alt="Species briefing drawer with observation photo and factor breakdown" width="100%" />
      <br />
      <sub><strong>Species Briefing Drawer</strong> — Field observation photo, line movement history, deterministic factor waterfall, and weather context.</sub>
    </td>
  </tr>
</table>

## Key Features

- **Multi-Source Wildlife Ingestion:** Combines **eBird API 2.0** (`CA-ON` notable birds) with **iNaturalist v1** (`Aves`, `Mammalia`, `Amphibia`, `Insecta` with photos) and **Open-Meteo** weather every 30 minutes, cross-merging duplicate reports into dual-verified lines.
- **Deterministic Refind Odds:** Pure-Python scoring engine (`src/twitch_desk/scoring.py`) models recency decay, confirmation count, observer count, multi-day persistence, and weather impact—testable natively in CPython with `pytest`.
- **Event-Gated AI Field Briefings:** Calls OpenAI (`gpt-6-luna` structured JSON outputs) *only* during background cron runs when a new alert appears or `refind_probability` shifts past threshold, with automatic deterministic fallback copy if unavailable.
- **Zero-Origin-Hit Visitor Reads:** Every cron run publishes a pre-computed JSON snapshot to **Workers KV** (`BOARD_KV`). Visitor requests to `/api/board` hit KV with `ETag` (`304`) and `stale-while-revalidate` caching—never touching D1, upstream APIs, or OpenAI.
- **Privacy-First Telemetry:** Optional GA4 instrumentation (`public/analytics.js`) respects `Do Not Track`, `Global Privacy Control`, and `localhost` exclusion ([docs/ANALYTICS.md](docs/ANALYTICS.md)).

## Architecture

<p align="center">
  <img src="docs/assets/architecture.png" alt="Event-gated edge data pipeline architecture on Cloudflare Python Workers" width="100%" />
</p>

| Component | Technology | Role |
|---|---|---|
| **Edge Runtime & Cron** | Cloudflare Python Workers (`src/entry.py`) | Serves `/api/*`, static assets, and `*/30 * * * *` scheduled ingestion |
| **Domain Engine** | Pure Python (`src/twitch_desk/`) | Ingestion, cross-source merge, deterministic scoring, and schema validation |
| **State & History** | Cloudflare D1 (`migrations/`) | Normalized alerts, probability snapshots, and cached AI briefings |
| **Edge Snapshot** | Workers KV (`BOARD_KV`) | Pre-computed board payload served to all visitors, plus a trimmed shareable copy (`src/twitch_desk/shareable.py`) that the MCP server reads |
| **MCP Server** | TypeScript Worker (`mcp/`) | Read-only tools for AI agents, with keys and limits. Deployed separately ([mcp/README.md](mcp/README.md)) |
| **Frontend** | Vanilla ES Modules (`public/`) | Self-hosted fonts, MapLibre GL map, custom SVG charts, native `<dialog>` |

## Refind Scoring Model

Each active sighting starts from a rarity-aware base prior (`BASE_REFIND_PRIOR` in `src/twitch_desk/config.py`) and is adjusted deterministically:

1. **Recency Decay:** Hours elapsed since the latest observation smoothly decay the prior.
2. **Observer & Confirmation Momentum:** Multiple checklists, independent observers, and multi-day persistence boost the line.
3. **Cross-Source & Quality Signals:** Research-grade iNaturalist IDs and dual-verified (eBird + iNaturalist) sightings add confidence.
4. **Weather Context:** High wind gusts or adverse precipitation apply a modest field-detectability penalty.
5. **Odds Mapping:** Clamped `refind_probability` (`0.05`–`0.95`) converts directly to American odds (e.g. `75%` → `-300`, `40%` → `+150`) and records line movement against prior D1 snapshots.

### Hard-to-find animals

Owls and other hard-to-find animals are pinned above the board, badged in the list, and ringed on the map, where they never join a cluster. They are also first in line for AI briefings and weather, and are never the ones cut when the iNaturalist list is trimmed. The rule is in `src/twitch_desk/rarity.py`:

- every owl;
- the strays and winter wanderers listed there, matched on scientific name;
- birds, mammals and amphibians with a research-grade ID and at most 4,000 iNaturalist observations worldwide (`FEW_RECORDS_MAX_OBSERVATIONS`).

Insects are left out of the last rule, because many have few records only because few people can identify them. Being popular or threatened doesn't count by itself. None of this changes the odds, so a pinned owl can still be a long shot.

### Good light for photos

Every sighting shows its next good light: the times when the sun is up but less than 6 degrees above the horizon. The briefing lists the next four, with where to stand so the sun is behind you, and an arrow on the map points from the selected sighting toward the sun. It is worked out in the visitor's browser (`public/light.js`) from the sighting's position, so it adds no work for the cron runs.

Times are in the sighting's own clock time. Ontario west of 90° W has kept UTC-5 all year since November 1, 2026 ([O. Reg. 333/26](https://www.ontario.ca/laws/regulation/r26333)), so in summer those times are an hour behind Toronto and are marked "local time". The desk can't know about trees or buildings, so it says where the sun is and doesn't promise a photo.

Opening a briefing also asks [Open-Meteo](https://open-meteo.com/) for the next three days of cloud, rain and wind there (`public/forecast.js`), and rates each time:

| Light | When |
|---|---|
| **Poor** | Rain or snow of 0.1 mm or more in an hour, or low or middle cloud over 85% of the sky |
| **Soft** | Low or middle cloud over 40% of the sky, or high cloud over 80% |
| **Warm** | Anything clearer |

The request goes from the visitor's browser, with the position rounded to 0.1 degrees, and is kept for half an hour. Nothing is asked while someone only looks at the board. If it fails, the briefing says so and still shows the sun times. The free service is for non-commercial use.

### Keeping score

Each morning the first run after 6 AM Ontario time copies every active line into the D1 table `odds_grades`. On the following mornings the first report after it is added. Unlike the 14-day line history, these rows are never pruned, so the odds can be graded against what happened. A missing report means nobody reported the animal there again, not that it had left. Raise `SCORING_VERSION` in `src/twitch_desk/config.py` whenever the scoring changes.

## Quick Start

### Prerequisites

- Python 3.14 (`uv` recommended)
- Node.js 22.18 or later (for the Wrangler CLI and the page's JavaScript tests, which `pytest` runs)
- An [eBird API 2.0 key](https://ebird.org/api/keygen) (free)

### Local Development

```bash
# 1. Install Python & dev dependencies
uv sync

# 2. Configure local Worker secrets (never committed)
cp .dev.vars.example .dev.vars
# Edit .dev.vars and set EBIRD_API_KEY (OPENAI_API_KEY is optional)

# 3. Apply local D1 SQLite migrations
npx --yes wrangler d1 migrations apply DB --local -y

# 4. Sync Pyodide Worker runtime modules and start the dev server
uv run pywrangler sync
uv run pywrangler dev

# 5. In another terminal, trigger local ingestion to populate D1 + KV
curl "http://localhost:8787/cdn-cgi/local/scheduled"
```

Then open **http://localhost:8787/** in your browser.

<details>
<summary><strong>Deploying to Your Own Cloudflare Account</strong></summary>

`wrangler.jsonc` intentionally uses placeholder IDs (`00000000...`) for `BOARD_KV` and `DB` so account-specific resource IDs are not committed.

1. Create a D1 database (`ontario-twitch-desk-db`) and a KV namespace (`BOARD_KV`) in Cloudflare and fill in their IDs.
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

</details>

<details>
<summary><strong>Deploying from <code>main</code> with Cloudflare Workers Builds</strong></summary>

Once the Worker exists, Cloudflare can deploy every push to `main`. In the Cloudflare dashboard, open the Worker, go to **Settings → Builds → Connect**, choose the repository, and set:

| Setting | Value |
|---|---|
| Git branch | `main` |
| Build command | `bash scripts/build.sh` |
| Deploy command | `uv run pywrangler deploy` |
| Build variable `BOARD_KV_ID` | ID of the `BOARD_KV` namespace |
| Build variable `TWITCH_DESK_D1_ID` | ID of the `ontario-twitch-desk-db` database |

The build command runs the test suite, then fills in the placeholder IDs. A failing test or a missing ID stops the build, so nothing is deployed and the live version stays as it was. Secrets stay on the Worker and are not needed in the build. Migrations are not applied by a build: run `npx --yes wrangler d1 migrations apply DB --remote -y` before merging a change that adds one.

</details>

## API Endpoints

| Method | Path | Source | Description |
|---|---|---|---|
| `GET` / `HEAD` | `/api/board` | Workers KV | Pre-computed `CA-ON` board snapshot with `ETag` (`304`) and SWR caching |
| `GET` / `HEAD` | `/api/health` | Worker | Health check returning `status`, `region`, and `schema_version` |
| `GET` / `HEAD` | `/api/config` | Worker env | Public runtime config (`ga_measurement_id`) cached for 5 minutes |

## Verification & Quality Gates

All domain logic is pure Python so the entire suite runs natively in CPython:

```bash
uv run pytest                                       # Unit, handler, E2E & frontend contract tests
uv run ruff check . && uv run ruff format --check . # Lint & formatting
uv run pyright                                      # Static type checking
uv run vulture && uv run deptry .                   # Dead code & dependency hygiene
```

## Project Documentation

- [docs/PRD.md](docs/PRD.md) — Product requirements and system constraints
- [docs/STORIES.md](docs/STORIES.md) — Ordered implementation milestones
- [docs/ANALYTICS.md](docs/ANALYTICS.md) — GA4 event taxonomy and privacy guardrails
- [AGENTS.md](AGENTS.md) — Engineering conventions and agent tooling setup

## Data Attribution

- **eBird API 2.0** — Notable and rare bird observations across `CA-ON`
- **iNaturalist API v1** — Photo-backed observations across `Aves`, `Mammalia`, `Amphibia`, and `Insecta`
- **Open-Meteo** — Weather forecast telemetry used under **CC-BY 4.0**
- **MapLibre GL & OpenFreeMap** — Vector basemap tiles (`OpenMapTiles` / `OpenStreetMap`)

## License

Released under the [MIT License](LICENSE).
