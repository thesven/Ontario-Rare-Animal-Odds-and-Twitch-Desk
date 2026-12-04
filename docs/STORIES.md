# V1 Implementation Stories: Ontario Rare Bird Odds & Twitch Desk

This document breaks down [docs/PRD.md](PRD.md) into **8 ordered, agent-executable engineering stories** (`Story 01` through `Story 08`). Each story is scoped to fit comfortably within a single feature branch, includes exact file targets, API/runtime contracts, edge cases, acceptance criteria, and verification commands, and is designed so **Antigravity**, **OpenAI Codex**, or **Claude Code** can execute it end-to-end.

---

## 1. Agent Execution Protocol

Before starting any story:

1. **Branch off `main`:** `git checkout -b feat/story-XX-<slug>` (never commit directly to `main`).
2. **Load applicable skills:**
   - Worker/Wrangler/D1/KV changes: read `.agents/skills/cloudflare-worker-dev/SKILL.md` and the `workers-best-practices` skill.
   - Any HTML/CSS/client-side JS changes (`public/`): execute `modern-web-guidance` **first** before writing UI code.
3. **Preserve runtime boundaries:**
   - Keep pure-Python domain logic (`src/twitch_desk/`) free of `workers`, `js`, or `pyodide` imports so `uv run pytest` runs natively in CPython 3.14.
   - Do **not** add third-party packages to `[project].dependencies` (`requests`, `httpx`, `openai`, `pydantic`, etc.); use Python stdlib (`json`, `dataclasses`, `datetime`, `hashlib`, `math`, `urllib`) and `workers.fetch` in `src/entry.py`.
   - Inside `Default(WorkerEntrypoint)` (`src/entry.py`), always access bindings through `self.env.DB` and `self.env.BOARD_KV` (never raw `env` in `scheduled`), because `WorkerEntrypoint` wraps `self.env` for automatic `python_to_rpc` / `python_from_rpc` marshaling.
4. **Verify before finishing:** Every story is complete only when all checks pass:
   ```bash
   uv run pytest
   uv run ruff check . && uv run ruff format --check .
   uv run pyright
   uv run vulture && uv run deptry .
   ```

---

## 2. PRD Traceability Matrix

| PRD Requirement / Risk Mitigation | Story Coverage |
|---|---|
| **Ontario-Wide Live Odds Board** (species, hotspot, sub-region/county, last-seen, confirmations, Refind Probability, implied odds, trend) | `Story 01`, `Story 02`, `Story 04`, `Story 07` |
| **9 Ontario Sub-Regions** (`Greater Toronto Area / York Region`, `Hamilton & Niagara`, `Southwestern Ontario`, `Bruce-Grey & Huron-Waterloo`, `Algonquin / Muskoka`, `Kingston & Lake Ontario East`, `Ottawa Valley & Eastern Ontario`, `Northeastern Ontario`, `Northwestern Ontario`) | `Story 01`, `Story 07`, `Story 08` |
| **Interactive Ontario Map** (clusters/pins color-coded by rarity/tier, synced with board & region filters) | `Story 08` |
| **Event-Gated AI "Desk Analyst" Briefings** (OpenAI Structured JSON Outputs on new alert or probability shift, cached in D1 + KV) | `Story 04`, `Story 05`, `Story 06`, `Story 07` |
| **Single-Page Dark Telemetry Web UI** (responsive desktop & mobile, high contrast, Cloudflare Static Assets) | `Story 07`, `Story 08` |
| **Cloudflare Free-Tier Separation** (`scheduled` cron write path vs `BOARD_KV` edge read path, zero visitor D1/LLM calls) | `Story 06` |
| **Weather & Environmental Context** (batched Open-Meteo wind/gusts/precipitation/temp affecting probability & briefings) | `Story 03`, `Story 04`, `Story 05` |
| **Risk: Sparse / Delayed Data** (clear timestamps, quiet/empty-state UI, transparent scoring factors) | `Story 01`, `Story 04`, `Story 07` |
| **Risk: OpenAI Latency / Schema Drift** (strict `json_schema`, `8s` timeout, pure-Python validation, deterministic fallback copy) | `Story 05` |
| **Risk: Free-Tier Limits** (`<= 7` external subrequests/run, `DB.batch()`, 1 KV write/cron, `ETag` + `Cache-Control`, `405` on non-GET) | `Story 03`, `Story 05`, `Story 06` |
| **Birding Ethics & Location Privacy** (redact `locationPrivate` hotspots, round private coordinates, responsible viewing notes) | `Story 02`, `Story 05`, `Story 07` |

---

## 3. Architecture & Cloudflare Free-Tier Budget

```mermaid
flowchart LR
    cron["Cron Trigger (*/30 * * * *)"] --> sched["WorkerEntrypoint.scheduled (src/entry.py)"]
    sched -->|"1 fetch"| ebird["eBird API 2.0 (CA-ON Notable)"]
    sched -->|"1 batched fetch"| meteo["Open-Meteo (0.1 deg Grid)"]
    sched -->|"Read & DB.batch"| d1["Cloudflare D1 (DB)"]
    sched -->|"<= 5 gated calls"| openai["OpenAI Responses API (Strict JSON)"]
    sched -->|"1 put (board:ca-on:v1)"| kv["Workers KV (BOARD_KV)"]

    user["Visitor Browser"] -->|"GET /"| assets["Static Assets (public/)"]
    user -->|"GET /api/board"| edge["WorkerEntrypoint.fetch"]
    edge -->|"1 KV get (0 D1, 0 LLM)"| kv
```

### Free-Tier Resource Envelope

| Resource | Cloudflare Free Limit | Target Usage in V1 |
|---|---|---|
| **Worker CPU Time** | `10 ms` active CPU / invocation | Pure-Python stdlib only (no heavy SDKs); I/O wait does not count toward CPU. |
| **External Subrequests** | `50` / invocation | **`<= 12` per cron run**: `1` eBird + `5` iNaturalist (4 taxa + threatened) + `1` Open-Meteo + `<= 5` OpenAI (`MAX_BRIEFINGS_PER_RUN = 5`). |
| **Workers KV Writes** | `1,000` writes / day | **`48` writes / day** (1 write to `board:ca-on:v2` per 30-min cron; never per-alert keys). |
| **Workers KV Reads** | `100,000` reads / day | `1` KV read per `GET /api/board` (mitigated further by `Cache-Control` + `ETag` `304`). |
| **Cloudflare D1 Queries** | `50` queries / invocation (a `batch()` counts as one); `100K` rows written/day; `5M` rows read/day | `<= 4` round-trips per cron run via `self.env.DB.batch([...])`; `0` D1 queries on visitor reads. iNat-only alerts capped at `MAX_INAT_ALERTS_PER_RUN = 150`; unchanged alerts skip their writes, so the logged `estimated_d1_rows_written` stays `<= ~1,000` per run (`< 48K`/day). Previous-state reads cover only active and last-72h alerts; inactive alerts older than 14 days are pruned. |
| **Hosting Cost** | `\$0` / month | All bindings (`Workers`, `D1`, `KV`, `Assets`, `Cron`) fit within Free Tier. |

---

## 4. Canonical `BoardSnapshot` JSON Contract (`board:ca-on:v1`)

All backend persistence (`Story 01`, `Story 06`) and frontend rendering (`Story 07`, `Story 08`) share this exact JSON shape served by `GET /api/board`:

```json
{
  "schema_version": 1,
  "region": "CA-ON",
  "generated_at": "2026-12-03T14:30:00+00:00",
  "status": "live",
  "message": "14 active notable alerts across Ontario.",
  "regions": [
    "Greater Toronto Area / York Region",
    "Hamilton & Niagara",
    "Southwestern Ontario",
    "Bruce-Grey & Huron-Waterloo",
    "Algonquin / Muskoka",
    "Kingston & Lake Ontario East",
    "Ottawa Valley & Eastern Ontario",
    "Northeastern Ontario",
    "Northwestern Ontario"
  ],
  "alerts": [
    {
      "alert_id": "snwowl1:L123456",
      "species_code": "snwowl1",
      "common_name": "Snowy Owl",
      "scientific_name": "Bubo scandiacus",
      "hotspot_id": "L123456",
      "hotspot_name": "Tommy Thompson Park",
      "county_name": "Toronto",
      "ontario_region": "Greater Toronto Area / York Region",
      "lat": 43.6215,
      "lng": -79.3365,
      "is_private_location": false,
      "rarity_tier": "notable",
      "first_seen_at": "2026-12-03T11:15:00+00:00",
      "last_seen_at": "2026-12-03T13:50:00+00:00",
      "confirmation_count": 4,
      "observer_count": 3,
      "refind_probability": 0.78,
      "implied_odds": "-355",
      "trend_direction": "rising",
      "probability_delta": 0.12,
      "probability_history": [
        { "recorded_at": "2026-12-03T12:00:00+00:00", "refind_probability": 0.66 },
        { "recorded_at": "2026-12-03T14:30:00+00:00", "refind_probability": 0.78 }
      ],
      "scoring_factors": [
        { "label": "Seen 40m ago", "impact": 0.28 },
        { "label": "4 checklists (3 observers)", "impact": 0.18 },
        { "label": "Public hotspot", "impact": 0.06 },
        { "label": "Gusts 38 km/h", "impact": -0.04 }
      ],
      "weather": {
        "temperature_c": -1.5,
        "wind_speed_kmh": 22.0,
        "wind_gusts_kmh": 38.0,
        "wind_cardinal": "NW",
        "precipitation_mm": 0.0,
        "summary": "Clear/Overcast, -1.5°C, NW 22 km/h (gusts 38)"
      },
      "briefing": {
        "headline": "Multiple confirmations keep Snowy Owl odds strong on the Spit.",
        "odds_rationale": "Four independent checklists within 3 hours indicate the bird is actively loafing near the endspit.",
        "weather_and_habitat_notes": "NW gusts at 38 km/h favor open-lakefront perches along the breakwater.",
        "field_considerations": "Maintain at least 50m distance from roosting owls; stay on main gravel trails.",
        "is_fallback": false,
        "generated_at": "2026-12-03T14:30:00+00:00"
      }
    }
  ]
}
```

---

## 5. Detailed Development Stories

### Story 01: Domain Data Contracts, Ontario Region Classifier, & D1 Schema Evolution

- **ID:** `STORY-01`
- **Branch:** `feat/story-01-domain-contracts`
- **Depends On:** None (builds on bootstrap `0dc3d06` / `909cc9a`)
- **PRD Alignment:** Sections 3, 4, 5, 6 (Ontario sub-regions, normalized alert state, probability history, cached briefings)
- **Applicable Skills:** `cloudflare-worker-dev`

#### Objective & Context
Establish the strongly typed pure-Python domain models, deterministic Ontario sub-region classifier, D1 migration extending `migrations/0001_initial.sql`, and realistic `CA-ON` test fixtures so all downstream ingestion, scoring, AI briefing, and UI stories build on one shared contract.

#### Files to Create / Modify
- Create `src/twitch_desk/models.py`
- Create `src/twitch_desk/regions.py`
- Create `migrations/0002_enrich_alerts_telemetry.sql`
- Create `tests/fixtures/ebird_ca_on_sample.json`
- Create `tests/test_models.py` & `tests/test_regions.py`
- Update `src/twitch_desk/board.py` & `src/twitch_desk/__init__.py` (keep `build_empty_board_snapshot` aligned with `schema_version: 1`)

#### Technical Specification
1. **`src/twitch_desk/models.py`:**
   - Pure-Python `@dataclass(frozen=True, slots=True)` types: `ScoringFactor`, `WeatherContext`, `ProbabilityPoint`, `FieldBriefing`, `NormalizedObservation`, `BoardAlert`, `BoardSnapshot`.
   - `to_dict()` / `BoardSnapshot.to_json()` serialization producing the exact Section 4 contract.
2. **`src/twitch_desk/regions.py`:**
   - Map eBird `subnational2Code` / `subnational2Name` (Ontario's 49 census divisions, e.g., `CA-ON-TO` Toronto, `CA-ON-YO` York, `CA-ON-PL` Peel, `CA-ON-DR` Durham, `CA-ON-HT` Halton, `CA-ON-HA` Hamilton, `CA-ON-NI` Niagara, `CA-ON-ES` Essex/Point Pelee, `CA-ON-BC` Bruce, `CA-ON-NP` Nipissing, `CA-ON-LA` Lennox & Addington, `CA-ON-OT` Ottawa, `CA-ON-CO` Cochrane, `CA-ON-TB` Thunder Bay, etc.) into the 9 `ONTARIO_REGIONS`.
   - Fallback classifier by `(lat, lng)` bounding boxes when `subnational2Code`/`subnational2Name` is missing or unrecognized (e.g., `lng <= -85.5` -> `"Northwestern Ontario"`, `lat >= 46.35` -> `"Northeastern Ontario"`, Algonquin/Muskoka corridor `44.45 <= lat < 46.35 and -80.55 <= lng <= -77.55` -> `"Algonquin / Muskoka"`, etc.).
   - Also provide `REGION_BOUNDS` (`min_lat, min_lng, max_lat, max_lng`) for map zooming in Story 08.
3. **`migrations/0002_enrich_alerts_telemetry.sql`:**
   - Alter `sightings_alerts` to add:
     - `county_name TEXT NOT NULL DEFAULT ''`
     - `first_seen_at TEXT NOT NULL DEFAULT ''`
     - `observer_count INTEGER NOT NULL DEFAULT 1`
     - `is_private_location INTEGER NOT NULL DEFAULT 0`
     - `rarity_tier TEXT NOT NULL DEFAULT 'notable'`
     - `scoring_factors_json TEXT NOT NULL DEFAULT '[]'`
     - `weather_json TEXT`
     - `is_active INTEGER NOT NULL DEFAULT 1`
   - Alter `ai_briefings` to add:
     - `is_fallback INTEGER NOT NULL DEFAULT 0`
   - Add index `idx_sightings_alerts_active_prob ON sightings_alerts (is_active, refind_probability DESC)`.
4. **`tests/fixtures/ebird_ca_on_sample.json`:**
   - At least 6 realistic eBird `detail=full` records covering all 9 Ontario regions, including: multi-checklist same-species/same-hotspot sightings, 1 `locationPrivate: true` record, and 1 unreviewed/unconfirmed record.

#### Acceptance Criteria
- [ ] `BoardSnapshot.to_dict()` matches the Section 4 JSON schema (`schema_version == 1`).
- [ ] Every Ontario sub-region in `ONTARIO_REGIONS` is reachable via both county-code mapping and `(lat, lng)` fallback.
- [ ] `npx wrangler d1 migrations apply DB --local` applies `0001_initial.sql` and `0002_enrich_alerts_telemetry.sql` cleanly without SQL errors.
- [ ] All pure-Python tests pass with zero `workers`/`js` imports.

#### Verification
```bash
npx wrangler d1 migrations apply DB --local
uv run pytest && uv run ruff check . && uv run pyright
```

---

### Story 02: eBird `CA-ON` Notable Sightings Client, Normalization, & Privacy-Safe Grouping

- **ID:** `STORY-02`
- **Branch:** `feat/story-02-ebird-ingest`
- **Depends On:** `STORY-01`
- **PRD Alignment:** Section 5 Step 1 (Ingest & Normalize), Section 6 (Data quality & responsible viewing)
- **Applicable Skills:** `cloudflare-worker-dev`

#### Objective & Context
Fetch recent notable bird observations for `CA-ON` from eBird API 2.0 in a single subrequest, normalize timestamps and fields, redact private-property locations, and aggregate duplicate/repeat checklists into clean species-location alerts.

#### Files to Create / Modify
- Create `src/twitch_desk/ebird.py`
- Create `tests/test_ebird.py`
- Update `src/twitch_desk/config.py` (add `EBIRD_NOTABLE_URL`, `EBIRD_BACK_DAYS = 3`)

#### Technical Specification
1. **Injectable Fetch Interface:**
   - Define `FetchJsonCallable = Callable[[str, dict[str, str]], Awaitable[Any]]` so `src/twitch_desk/ebird.py` stays 100% pure-Python and testable without `js.fetch`.
   - Request URL: `https://api.ebird.org/v2/data/obs/CA-ON/recent/notable?detail=full&back=3` with header `X-eBirdApiToken: <api_key>`.
2. **Timestamp Parsing:**
   - eBird `obsDt` arrives as `"YYYY-MM-DD HH:MM"` (local Ontario time) or `"YYYY-MM-DD"` (date-only). Convert using `zoneinfo.ZoneInfo("America/Toronto")` to UTC ISO-8601 (`+00:00`). For date-only strings, default to `12:00` local time.
3. **Privacy-Safe Grouping & Redaction:**
   - If `locationPrivate` is `True`:
     - Round `lat` and `lng` to `2` decimal places (`~1.1 km` grid).
     - Replace `locName` with `f"Private Location ({county_name or ontario_region})"` so homeowner addresses or observer names are never leaked.
     - Group key (`alert_id`): `f"{species_code}:priv:{lat_r:.2f}:{lng_r:.2f}"`.
   - If `locationPrivate` is `False`:
     - Group key (`alert_id`): `f"{species_code}:{loc_id}"`.
4. **Checklist Aggregation:**
   - Group multiple observations sharing `alert_id`:
     - `confirmation_count` = count of distinct `subId` values (fallback to observation count if `subId` missing).
     - `observer_count` = count of distinct non-empty `userDisplayName` values (minimum `1`).
     - `first_seen_at` = min `obs_dt`, `last_seen_at` = max `obs_dt`.
     - `is_reviewed_valid` = `True` if any observation in the group has `obsValid=True` and `obsReviewed=True`.
   - Skip malformed rows missing `speciesCode`, `comName`, `lat`, or `lng` without crashing the batch.

#### Acceptance Criteria
- [ ] `fetch_ontario_notable_observations` issues exactly 1 HTTP request with `X-eBirdApiToken`.
- [ ] `locationPrivate=True` records never expose raw street/property `locName` or unrounded coordinates.
- [ ] Multiple checklists for the same species + hotspot aggregate into 1 alert with accurate `confirmation_count`, `observer_count`, `first_seen_at`, and `last_seen_at`.
- [ ] Malformed rows are safely skipped and logged/counted.

#### Verification
```bash
uv run pytest tests/test_ebird.py && uv run ruff check . && uv run pyright
```

---

### Story 03: Batched Weather & Wind Telemetry Client (Open-Meteo)

- **ID:** `STORY-03`
- **Branch:** `feat/story-03-weather-telemetry`
- **Depends On:** `STORY-01`, `STORY-02`
- **PRD Alignment:** Section 4 (Scheduled ingest + CPU/subrequest discipline), Section 5 (Weather context)
- **Applicable Skills:** `cloudflare-worker-dev`

#### Objective & Context
Fetch current temperature, wind speed/direction/gusts, and precipitation for all active Ontario sighting hotspots in **1 batched Open-Meteo API call** (zero API key required), with graceful degradation if Open-Meteo is slow or unavailable.

#### Files to Create / Modify
- Create `src/twitch_desk/weather.py`
- Create `tests/test_weather.py`

#### Technical Specification
1. **Grid Deduplication:**
   - Quantize each alert's `(lat, lng)` to `0.1°` (`round(val, 1)`) to deduplicate nearby hotspots (e.g., multiple Toronto waterfront spots share one grid point).
   - Cap unique coordinates per request (e.g., `<= 80`) to keep URL length and response parsing well within `10 ms` CPU.
2. **Batched Open-Meteo Request:**
   - `GET https://api.open-meteo.com/v1/forecast?latitude=<csv>&longitude=<csv>&current=temperature_2m,precipitation,wind_speed_10m,wind_direction_10m,wind_gusts_10m,weather_code&wind_speed_unit=kmh`
   - **Critical Edge Case:** Open-Meteo returns a single JSON **object (`dict`)** when 1 coordinate pair is requested, and a JSON **array (`list[dict]`)** when `>= 2` coordinate pairs are requested. Normalize both into `list[dict]`.
3. **Formatting & Non-Fatal Fallback:**
   - Convert `wind_direction_10m` degrees (`0–360`) into 8-point cardinal compass (`N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, `NW`).
   - Map `WeatherContext.summary` concisely (e.g., `"Windy, -1.5°C, NW 22 km/h (gusts 38)"`).
   - On HTTP error, timeout, or malformed JSON, return `{}` (all alerts get `weather=None`) rather than failing the cron run.

#### Acceptance Criteria
- [ ] N hotspots collapse to `<= N` unique `0.1°` grid cells fetched in **1 HTTP call** (or `0` calls when alert list is empty).
- [ ] Both 1-location (`dict`) and multi-location (`list`) Open-Meteo responses parse cleanly.
- [ ] Upstream timeout/5xx returns empty weather mapping without raising an unhandled exception.

#### Verification
```bash
uv run pytest tests/test_weather.py && uv run ruff check . && uv run pyright
```

---

### Story 04: Deterministic Refind Probability ("Odds") Engine, Rarity Tiers, & State-Change Detection

- **ID:** `STORY-04`
- **Branch:** `feat/story-04-scoring-engine`
- **Depends On:** `STORY-01`, `STORY-02`, `STORY-03`
- **PRD Alignment:** Section 5 Steps 2–3 (Deterministic scoring, line movement, event-gating threshold), Section 6 (Transparent scoring factors)
- **Applicable Skills:** `cloudflare-worker-dev`

#### Objective & Context
Implement the deterministic, transparent `refind_probability` (`0.05–0.95`) scoring model, implied American odds conversion, rarity tier classification, trend calculation, and OpenAI briefing gate predicate.

#### Files to Create / Modify
- Create `src/twitch_desk/scoring.py`
- Create `tests/test_scoring.py`
- Reuse `probability_to_american_odds` from `src/twitch_desk/board.py`

#### Technical Specification
1. **Deterministic Scoring Factors (`score_alert(...)`):**
   - Start from a `0.35` base prior, add transparent `ScoringFactor` contributions, and clamp to `[0.05, 0.95]`:
     - **Recency (`hours_since_last_seen`):** `<= 2h`: `+0.30`; `<= 6h`: `+0.22`; `<= 18h`: `+0.12`; `<= 36h`: `+0.02`; `<= 72h`: `-0.12`. Alerts older than `72h` are marked inactive (`is_active = False`).
     - **Confirmation Bonus (`confirmation_count`, `observer_count`):** `min(0.22, (confirmation_count - 1) * 0.06 + max(0, observer_count - 1) * 0.03)`.
     - **Persistence Bonus (`last_seen_at - first_seen_at`):** `>= 24h`: `+0.10` ("Multi-day stayer"); `>= 4h`: `+0.05` ("Sticking today").
     - **Location & Access:** Public hotspot: `+0.06`; Private location: `-0.08` ("Private property / restricted access").
     - **Weather Modifier (when `WeatherContext` present):**
       - Heavy precipitation (`>= 2.0 mm`): `-0.08`; light rain (`>= 0.3 mm`): `-0.03`.
       - High gusts (`>= 45 km/h`): `-0.08`; moderate gusts (`>= 30 km/h`): `-0.04`.
       - Calm/favorable (`wind_speed_kmh <= 15` and `precipitation_mm == 0`): `+0.04`.
   - Record every non-zero factor in `scoring_factors` so the UI displays why an alert has its score.
2. **Rarity Tier (`mega` | `notable` | `irruptive`):**
   - Classify irruptive Ontario winter/boreal species (e.g., Snowy Owl, Great Gray Owl, Northern Hawk Owl, Bohemian Waxwing, Pine Grosbeak, Evening Grosbeak, Red/White-winged Crossbill, Hoary/Common Redpoll) as `"irruptive"`; high-rarity/single-observer vagrants (`obsReviewed` or low local frequency) or `confirmation_count >= 5` standout mega-rarities via a clean configurable mapping/heuristic (`"mega"` vs `"notable"`).
3. **Trend & OpenAI Event Gate (`should_generate_briefing(...)`):**
   - Compare against previous `SightingRecord` from D1:
     - `is_new`: `trend_direction = "new"`, `probability_delta = 0.0` -> **trigger briefing**.
     - `delta = new_prob - prev_prob`:
       - `delta >= 0.05` -> `"rising"`
       - `delta <= -0.05` -> `"fading"`
       - otherwise -> `"steady"`
     - Trigger OpenAI briefing if:
       1. Alert is new (`prev is None`), OR
       2. `abs(new_prob - prev.briefing_probability) >= PROBABILITY_SHIFT_THRESHOLD` (default `0.15`), OR
       3. Previous briefing was a fallback (`is_fallback == True`) and `>= 6h` have elapsed since `generated_at`.

#### Acceptance Criteria
- [ ] `refind_probability` is always clamped within `[0.05, 0.95]` and `sum(factor.impact)` + base prior reproduces the score before clamping.
- [ ] Unchanged sightings (`abs(delta) < 0.15` with existing non-fallback briefing) return `should_generate_briefing == False`.
- [ ] New alerts and `>= 0.15` probability shifts return `should_generate_briefing == True`.
- [ ] Alerts older than `72h` are excluded from active board output.

#### Verification
```bash
uv run pytest tests/test_scoring.py && uv run ruff check . && uv run pyright
```

---

### Story 05: Event-Gated OpenAI "Desk Analyst" Briefings, Strict Schema Validation, & Fallback Copy

- **ID:** `STORY-05`
- **Branch:** `feat/story-05-openai-briefings`
- **Depends On:** `STORY-01`, `STORY-04`
- **PRD Alignment:** Section 4 (LLM Enrichment), Section 5 Step 3, Section 6 (OpenAI latency/schema drift & cost safety)
- **Applicable Skills:** `cloudflare-worker-dev`

#### Objective & Context
Implement event-gated structured JSON field briefings via the OpenAI Responses API (`strict: true`), bounded by `MAX_BRIEFINGS_PER_RUN = 5`, `8s` request timeout, pure-Python schema validation, and deterministic fallback copy so an API outage or missing key never blocks ingestion or KV publishing.

#### Files to Create / Modify
- Create `src/twitch_desk/briefing.py`
- Create `tests/test_briefing.py`
- Update `src/twitch_desk/config.py` (`OPENAI_MODEL = "gpt-4.1-mini"`, `MAX_BRIEFINGS_PER_RUN = 5`, `OPENAI_TIMEOUT_SECONDS = 8.0`)

#### Technical Specification
1. **Strict JSON Schema (`POST https://api.openai.com/v1/responses`):**
   - Payload uses `text.format`:
     - `type`: `"json_schema"`, `name`: `"field_briefing"`, `strict`: `True`
     - `schema`: object with `headline`, `odds_rationale`, `weather_and_habitat_notes`, `field_considerations` (all `type: "string"`, all in `required`, `additionalProperties: false`).
   - System prompt instructs the analyst to write concise, factual Ontario birding desk notes grounded strictly in the provided alert JSON (no invented sightings, emphasize private-property respect and owl/roost ethics when relevant).
2. **Response Extraction & Pure-Python Validation:**
   - Extract JSON text from OpenAI Responses API output (`output_text` or `output[].content[].text`), parse with `json.loads`, and validate all 4 required keys are non-empty strings (`<= 280` chars for `headline`, `<= 500` chars for body fields).
3. **Budgeting & Deterministic Fallback:**
   - `select_briefing_candidates(...)` sorts eligible alerts (new high-probability alerts first, then largest `abs(probability_delta)`) and caps live OpenAI calls at `MAX_BRIEFINGS_PER_RUN = 5` per cron run to protect Cloudflare's `50` subrequest limit and OpenAI spend.
   - Any eligible alert beyond the cap—or any alert whose OpenAI call fails, times out, returns invalid JSON, or runs without `OPENAI_API_KEY`—receives `build_fallback_briefing(alert)` (`is_fallback=True`, `model_name="deterministic-fallback"`), synthesized cleanly from `scoring_factors` and `weather`.

#### Acceptance Criteria
- [ ] Valid OpenAI Responses API payloads parse into `FieldBriefing(is_fallback=False)`.
- [ ] Malformed JSON, missing keys, empty strings, HTTP 429/5xx, timeouts, and missing `OPENAI_API_KEY` all return `FieldBriefing(is_fallback=True)` without raising.
- [ ] A batch of 12 eligible alerts triggers at most `5` OpenAI HTTP calls and assigns fallback copy to the remaining 7.

#### Verification
```bash
uv run pytest tests/test_briefing.py && uv run ruff check . && uv run pyright
```

---

### Story 06: D1 Storage Adapter, Scheduled Ingestion Pipeline, KV Publisher, Observability, & Edge API

- **ID:** `STORY-06`
- **Branch:** `feat/story-06-pipeline-storage`
- **Depends On:** `STORY-02`, `STORY-03`, `STORY-04`, `STORY-05`
- **PRD Alignment:** Section 4 (Free-Tier D1/KV separation, CPU & subrequest discipline), Section 5 Step 4, Section 6 (Rate-limited/cached API)
- **Applicable Skills:** `cloudflare-worker-dev`, `workers-best-practices`

#### Objective & Context
Wire the full `scheduled` cron pipeline (eBird -> Open-Meteo -> D1 state load -> deterministic scoring -> gated OpenAI briefings -> atomic `DB.batch()` upsert -> `BOARD_KV` snapshot publish), add Workers observability, harden `/api/board` with `ETag` / `Cache-Control` / method checks, and provide a local seed script for development without live API keys.

#### Files to Create / Modify
- Create `src/twitch_desk/storage.py` (D1 SQL builders + row mappers)
- Create `src/twitch_desk/pipeline.py` (pure-Python async orchestrator `run_ingestion_pipeline(...)`)
- Update `src/entry.py` (wire `scheduled` via `self.env.DB` & `self.env.BOARD_KV`, structured JSON logging, `/api/board` `ETag` + `304` + `405` + security headers, `/api/health` metadata)
- Update `wrangler.jsonc` (`observability.enabled = true`, `logs.enabled = true`, `traces.enabled = true`, `vars.OPENAI_MODEL = "gpt-4.1-mini"`)
- Create `tests/test_storage.py`, `tests/test_pipeline.py`, and expand `tests/test_entry.py`

#### Technical Specification
1. **D1 Batching (`src/twitch_desk/storage.py`):**
   - Read active alerts + latest `ai_briefings` + recent `probability_snapshots` (last 12 points/alert) in `<= 2` queries.
   - Persist updates (`sightings_alerts` upsert, `probability_snapshots` insert, `ai_briefings` upsert, stale `> 72h` deactivation, and pruning snapshots older than `14` days) via a single `await self.env.DB.batch(statements)` call.
   - Remember `workers-runtime-sdk` wraps `self.env`: convert D1 `.results` safely whether they arrive as `JsDict`/`list` or plain dicts.
2. **Scheduled Handler (`src/entry.py`):**
   - Use `from workers import fetch` wrapped into a `FetchJsonCallable` adapter (parsing `await resp.text()` with `json.loads`).
   - Emit structured JSON logs (`print(json.dumps({"event": "cron_complete", ...}))`) with counts: `fetched`, `active_alerts`, `openai_calls`, `fallback_briefings`, `duration_ms`.
   - If `EBIRD_API_KEY` is missing, log a structured warning and avoid crashing the Worker.
3. **Edge API Hardening (`GET /api/board`):**
   - Allow `GET` and `HEAD`; return `405 Method Not Allowed` for other methods on `/api/*`.
   - Compute weak `ETag` (`W/"<sha256_prefix>"`) from the KV JSON payload; return `304 Not Modified` when `If-None-Match` matches.
   - Include `Cache-Control: public, max-age=60, stale-while-revalidate=300` and `X-Content-Type-Options: nosniff`.
   - Maintain **zero** D1 or OpenAI calls inside `fetch()`.

#### Acceptance Criteria
- [ ] `scheduled()` completes end-to-end with mocked feeds, writes D1 via `DB.batch`, and writes `board:ca-on:v1` to `BOARD_KV`.
- [ ] `GET /api/board` hits only `BOARD_KV` (0 D1 queries, 0 OpenAI calls) and supports `ETag` / `304`.
- [ ] `wrangler.jsonc` enables `observability.logs` and `observability.traces`.
- [ ] `uv run pywrangler dev` + `curl "http://localhost:8787/cdn-cgi/local/scheduled"` executes cleanly locally.

#### Verification
```bash
uv run pytest && uv run ruff check . && uv run pyright && uv run vulture && uv run deptry .
```

---

### Story 07: Single-Page Telemetry Frontend — Live Odds Board, Regional Filters, & Briefing Drawer

- **ID:** `STORY-07`
- **Branch:** `feat/story-07-odds-board-ui`
- **Depends On:** `STORY-06`
- **PRD Alignment:** Section 2 (Jobs-to-Be-Done 1–3), Section 3 (Live Odds Board, Dark Telemetry UI, Briefing Drawer), Section 6 (Quiet-state UX, mobile & desktop)
- **Applicable Skills:** **`modern-web-guidance` (MANDATORY FIRST)**, `cloudflare-worker-dev`

#### Objective & Context
Build the responsive, high-contrast dark-mode telemetry Odds Board and accessible Desk Analyst Briefing Drawer in `public/`, consuming `/api/board` with zero build tooling required.

#### Files to Create / Modify
- Update `public/index.html`
- Create `public/styles.css`
- Create `public/app.js`
- Create `tests/test_frontend_assets.py` (lightweight structural/HTML/JS contract check)

#### Technical Specification
> **Prerequisite:** Run `npx -y modern-web-guidance@latest search ...` for dark mode, dialogs/drawers, responsive controls, and accessibility before writing HTML/CSS/JS.

1. **Header & Telemetry Controls:**
   - App title, live freshness timestamp formatted in `America/Toronto` (`Intl.DateTimeFormat`) + relative age (`"12m ago"`), active alert count, and a `%` vs `American Odds` (`-355` / `+220`) display toggle.
   - Regional filter pills (`All Ontario` + the 9 `ONTARIO_REGIONS` with live counts), species/hotspot search input, and sort selector (`Highest Odds`, `Biggest Risers`, `Most Recent`, `Most Confirmed`).
2. **Ranked Odds Cards:**
   - Display common name, scientific name, rarity tier badge (`MEGA`, `NOTABLE`, `IRRUPTIVE`), hotspot name, county + Ontario region, `last_seen_at` (relative + local), `confirmation_count` / `observer_count`, `refind_probability` progress bar + implied odds (`font-variant-numeric: tabular-nums`), trend pill (`NEW`, `RISING +12%`, `FADING -8%`, `STEADY`), inline SVG probability sparkline from `probability_history`, and transparent `scoring_factors` chips.
   - Clearly badge `is_private_location` cards (`"Approximate Location · Private Property"`).
   - Provide a clear quiet/empty-state panel when `status === "quiet"` or filters match 0 alerts.
3. **Accessible Desk Analyst Briefing Drawer:**
   - Native `<dialog>` element opened when clicking any card's **"Desk Briefing"** button (or selecting a card), supporting `Esc` and backdrop light-dismiss.
   - Renders `headline`, `odds_rationale`, `weather_and_habitat_notes`, `field_considerations`, weather telemetry strip, and fallback indicator (`is_fallback`) if applicable.

#### Acceptance Criteria
- [ ] `modern-web-guidance` skill was executed and its guidance applied.
- [ ] All 9 Ontario regions, search, sort, and `%` / American Odds toggle filter/update the rendered board without page reload.
- [ ] Briefing `<dialog>` opens/closes cleanly via click, `Esc`, and backdrop click, with full keyboard focus management.
- [ ] Responsive layout works cleanly at desktop (`1280px`) and mobile (`375px`) viewports with zero horizontal overflow.

#### Verification
```bash
uv run pytest && uv run ruff check . && uv run pyright
```
*(Plus visual/browser verification against `uv run pywrangler dev` at desktop and mobile viewports.)*

---

### Story 08: Interactive Ontario Map, Bidirectional Sync, & End-to-End Free-Tier Readiness

- **ID:** `STORY-08`
- **Branch:** `feat/story-08-ontario-map-e2e`
- **Depends On:** `STORY-07`
- **PRD Alignment:** Section 3 (Interactive Ontario Map), Section 6 (End-to-End Live Pipeline, Polished Frontend UX, \$0 Hosting)
- **Applicable Skills:** **`modern-web-guidance` (MANDATORY FIRST)**, `cloudflare-worker-dev`, `workers-best-practices`

#### Objective & Context
Add the interactive Ontario map synchronized bidirectionally with the Odds Board and regional filters, and verify the entire end-to-end pipeline locally (`workerd` + D1 + KV + Cron + Static Assets) against all PRD Success Criteria.

#### Files to Create / Modify
- Create `public/map.js`
- Update `public/index.html`, `public/styles.css`, `public/app.js`
- Create `tests/test_e2e_pipeline.py` (verifying full `pipeline.py` -> D1 mock -> `BOARD_KV` -> `/api/board` -> `BoardSnapshot` contract & subrequest/query budgets)

#### Technical Specification
1. **Interactive Map (`public/map.js`):**
   - Load MapLibre GL JS (pinned version via CDN with SRI or vendored static asset) using a free keyless dark basemap style (e.g., OpenFreeMap dark/positron or CARTO Dark Matter with OpenStreetMap attribution), centered on Ontario (`CA-ON`).
   - Plot active alerts as a GeoJSON source with clustering enabled and unclustered markers color-coded by `rarity_tier` (`mega`, `notable`, `irruptive`).
   - Selecting a region pill smoothly `fitBounds` to that Ontario sub-region's bounding box; filtering/searching updates map features in lockstep.
   - Clicking a map pin highlights and scrolls to the corresponding Odds Card and opens its Briefing Drawer; clicking a card's **"Locate"** / card header flies the map to that pin.
   - Mobile (`< 900px`): provide a clean `Board | Map` view toggle so neither panel is cramped.
   - Graceful fallback message if WebGL is unavailable in the browser.
2. **End-to-End Free-Tier Audit:**
   - Assert in `tests/test_e2e_pipeline.py` that a full simulated cron run over 25 alerts executes:
     - `1` eBird subrequest
     - `1` Open-Meteo subrequest
     - `<= 5` OpenAI subrequests
     - `<= 4` D1 round-trips (using `DB.batch`)
     - `1` KV `put`
   - Run full local integration smoke test via `npx wrangler d1 migrations apply DB --local`, `uv run pywrangler dev`, `curl "http://localhost:8787/cdn-cgi/local/scheduled"`, and browser inspection of `http://localhost:8787/`.

#### Acceptance Criteria
- [ ] Map renders Ontario (`CA-ON`) with clustered, tier-colored pins synced bidirectionally with board filters and card selection.
- [ ] Mobile `Board | Map` toggle works cleanly without layout shift or overflow.
- [ ] `tests/test_e2e_pipeline.py` enforces subrequest (`<= 7`), D1 round-trip, and KV write (`1`) budgets.
- [ ] All repository quality gates (`pytest`, `ruff`, `pyright`, `vulture`, `deptry`) pass on the final commit.

#### Verification
```bash
npx wrangler d1 migrations apply DB --local
uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run pyright && uv run vulture && uv run deptry .
```
