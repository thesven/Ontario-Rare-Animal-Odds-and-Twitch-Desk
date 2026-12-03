# PRD: Ontario Rare Bird Odds & Twitch Desk

**Status:** Draft for Build  
**Target Platform:** Cloudflare Free Tier (Workers, D1, KV, Cron Triggers, Pages/Static Assets)  
**AI Provider:** OpenAI API (Structured JSON Outputs, Event-Gated)  
**Geographic Scope:** Ontario, Canada (`CA-ON`)

---

## 1. Overview & Purpose

Ontario Rare Bird Odds & Twitch Desk is a real-time birding intelligence and probability board for Ontario. Instead of presenting a static list of recent sightings, the application models and visualizes the likelihood of refinding or encountering notable, rare, or irruptive birds across Ontario hotspots, styled with the clarity, live line movement, and analytical depth of a real-time odds and telemetry board.

From an engineering standpoint, this project serves as a practical build ahead of an AI Forward Deployed Engineer (FDE) role at Hard Rock Digital. It mirrors core real-world FDE patterns on a zero-cost stack:

- Scheduled ingestion of live external feeds and environmental telemetry
- Deterministic probability scoring and state-change detection
- Cost-controlled, schema-validated LLM enrichment behind strict idempotency and caching gates
- Low-latency edge serving with a polished interactive frontend

## 2. Target Users & Core Jobs-to-Be-Done

- **Primary User:** Ontario birders, naturalists, and wildlife photographers looking to decide where to go, what is actively sticking around vs. passing through, and how recent conditions affect sighting chances.
- **Jobs-to-Be-Done:**
  1. Scan active notable and rare bird alerts across Ontario and filter by region or hotspot.
  2. Assess refind probability ("Odds" / "Twitch Score") and see whether momentum is rising or fading over recent hours.
  3. Read a concise, structured AI field briefing explaining why an alert matters, including weather/wind context, observer confirmation, and responsible viewing notes, without waiting on slow live LLM calls.

## 3. Scope & MVP Features

### In Scope (V1)

- **Ontario-Wide Live Odds Board:** Ranked and filterable cards showing species common/scientific name, hotspot name, Ontario sub-region/county, last-seen timestamp, confirmation count, calculated Refind Probability, implied odds display, and recent trend direction.
- **Interactive Ontario Map:** Visual map of Ontario displaying sighting clusters/pins color-coded by rarity/alert tier, synchronized with board selection and regional filters (e.g., Greater Toronto Area / York Region, Hamilton & Niagara, Southwestern Ontario, Bruce-Grey & Huron-Waterloo, Algonquin / Muskoka, Kingston & Lake Ontario East, Ottawa Valley & Eastern Ontario, Northeastern Ontario, Northwestern Ontario).
- **Event-Gated AI "Desk Analyst" Briefings:** Structured JSON field briefings generated via the OpenAI API only when a new alert appears or a sighting's probability shifts meaningfully, cached in D1 and baked into KV snapshots.
- **Single-Page Web Frontend:** Clean, responsive, high-contrast web UI (dark-mode trading/telemetry aesthetic or crisp modern field dashboard) hosted on Cloudflare.

### Out of Scope for V1

- User accounts, authentication, or paid subscriptions
- Native iOS/Android mobile apps
- Unbounded public LLM chat that could spike OpenAI spend
- Heavy multi-tenant enterprise infrastructure

## 4. Architecture & Cloudflare Free-Tier Design

The entire application runs within Cloudflare's Free plan limits by separating background ingestion/enrichment from edge reads:

- **Frontend (Cloudflare Pages / Workers Assets):** Serves the single-page UI (interactive map, odds board, filter bar, briefing drawer).
- **Scheduled Ingest & Scoring (Cloudflare Worker + Cron Trigger):** Runs on a regular interval (e.g., every 30–60 minutes). Fetches eBird Ontario notable observations and local weather data, computes deterministic probabilities, updates D1, triggers gated OpenAI briefings, and writes a pre-serialized JSON snapshot to KV.
- **Relational Store (Cloudflare D1):** Stores normalized sightings/alerts state, historical probability snapshots for line movement, and cached AI briefing fields.
- **Edge Read Cache (Cloudflare Workers KV):** Stores the latest board payload so frontend read requests hit KV directly with minimal latency and zero per-visitor D1 query overhead.
- **LLM Enrichment (OpenAI API via `OPENAI_API_KEY` secret):** Generates structured JSON field briefings only on state changes (new alert or probability delta above threshold), with request timeouts and schema validation.

### Key Free-Tier Engineering Constraints

- **CPU & Subrequest Discipline:** Keep Worker execution lean and batch external/DB calls cleanly so cron runs stay well within Cloudflare Worker CPU and subrequest limits.
- **Zero LLM Calls on Page Load:** Visitors never trigger OpenAI calls directly during normal browsing; all served briefings come from pre-computed D1/KV state.

## 5. Probability Scoring & AI Briefing Flow

1. **Ingest & Normalize:** Pull recent notable observations for `CA-ON` from eBird (plus optional weather context for active locations) and normalize species, hotspot, coordinates, observation time, and observer count.
2. **Score Deterministically:** Compute a transparent `refind_probability` (`0–100%`) and display odds using recency decay, repeat/multi-observer confirmations, and location/weather modifiers.
3. **Detect State Change:** Compare new state against the previous stored record in D1:
   - *No meaningful change:* Update `last_checked` metadata; do not call OpenAI.
   - *New alert or probability shift above threshold:* Call OpenAI using a strict JSON schema to produce a concise field briefing (`headline`, `odds_rationale`, `weather_and_habitat_notes`, `field_considerations`), then persist to D1.
4. **Publish Snapshot:** Write the updated board state to Workers KV for fast edge reads.

## 6. Success Criteria & Risks

### Success Criteria

- **End-to-End Live Pipeline:** Cron job reliably ingests Ontario notable sightings, updates D1, gates OpenAI calls properly, and refreshes the KV board snapshot.
- **Polished Frontend UX:** Users can filter Ontario alerts, inspect map locations, see probability/trend indicators, and read structured AI field briefings smoothly on desktop and mobile viewports.
- **Cost & Quota Safety:** Runs at \$0 Cloudflare hosting cost with predictable, bounded OpenAI token usage.

### Primary Risks & Mitigations

- **Sparse or Delayed Sighting Data:** Some regions or hours have few notable updates; show clear timestamps, empty/quiet-state messaging, and transparent scoring factors rather than implying certainty.
- **OpenAI Latency or Schema Drift:** Use strict structured outputs (JSON Schema), request timeouts, and fallback copy so a slow or failed LLM call never breaks cron ingestion or board publishing.
- **Free-Tier Limits:** Enforce idempotent upserts, KV read caching, and rate-limited API endpoints.
