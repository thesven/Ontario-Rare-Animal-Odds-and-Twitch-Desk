# Google Analytics 4 (GA4) Plan

This document describes the telemetry and product-analytics architecture for **Ontario Wildlife & Rare Bird Odds Desk**.

## Goals

1. Measure real visitor reach, traffic sources (LinkedIn, direct, search), and device split without adding latency or backend cost.
2. Understand which **taxa** (`birds`, `mammals`, `amphibians`, `insects`), **Ontario corridors**, and **species** visitors care about most.
3. Measure **conversion** from browsing the board/map to inspecting a species briefing drawer (`open_briefing`) and clicking through to the underlying observation (`outbound_observation_click`).
4. Respect visitor privacy (`Do Not Track`, `Global Privacy Control`, IP anonymization, no Google Signals/ad personalization, and no PII or coordinates).

## Architecture

* **Edge Config (`/api/config`):** `src/entry.py` serves `{"ga_measurement_id": "<G-...>"}` from `env.GA_MEASUREMENT_ID` with `Cache-Control: public, max-age=300`. Zero D1, KV, or upstream API calls.
* **Dynamic Loader (`public/analytics.js`):**
  * Checks `navigator.doNotTrack === "1"` and `navigator.globalPrivacyControl === true`; if set, GA4 is never loaded.
  * Skips `localhost` / `127.0.0.1` unless `?ga_debug=1` is present in the URL.
  * Validates `ga_measurement_id` against `^G-[A-Z0-9]{4,20}$` before injecting `https://www.googletagmanager.com/gtag/js`. If unset/empty, analytics runs as a safe no-op.
  * Configures `anonymize_ip: true`, `allow_google_signals: false`, `allow_ad_personalization_signals: false`, and `transport_type: "beacon"`.

## Event Taxonomy

| Event Name | Trigger | Parameters |
|---|---|---|
| `page_view` | Initial page load | Built-in GA4 `page_location`, `page_referrer` |
| `board_loaded` | First `/api/board` load succeeds | `active_alerts`, `ebird_count`, `inat_count`, `snapshot_age_minutes`, `view_mode` |
| `select_taxon` | Taxon pill clicked | `taxon_group`, `result_count` |
| `filter_hard_to_find` | "Hard to find" pill switched on or off | `enabled`, `result_count` |
| `filter_region` | Ontario corridor pill clicked | `ontario_region`, `result_count` |
| `search_alerts` | Search input debounced (600ms, ≥ 2 chars) | `search_term`, `result_count` |
| `sort_alerts` | Sort dropdown changed | `sort_by` |
| `reset_filters` | Reset All Filters clicked | `previous_taxon`, `previous_region`, `had_search` |
| `open_briefing` | Briefing drawer opened | `alert_id`, `species_name`, `taxon_group`, `data_source`, `ontario_region`, `rarity_tier`, `hard_to_find`, `refind_probability_pct`, `has_photo`, `trigger_source` |
| `locate_on_map` | Map pin button clicked on card | `species_name`, `taxon_group`, `ontario_region` |
| `outbound_observation_click` | "View eBird hotspot" / "View on iNaturalist" clicked | `data_source`, `species_name`, `taxon_group`, `ontario_region`, `link_domain` |
| `toggle_odds_format` | Probability (%) vs American odds | `odds_format` |
| `toggle_analytics_deck` | Show/Hide telemetry charts | `expanded` |
| `switch_mobile_view` | Mobile Board vs Map switch | `mobile_view` |

## Setup (2 Minutes)

1. In [Google Analytics](https://analytics.google.com/), create a **GA4 Property** and a **Web Data Stream** for `https://wildlife-twitch.mikesvendsen.net`.
2. Copy the Measurement ID (`G-XXXXXXXXXX`).
3. Set `GA_MEASUREMENT_ID` in `wrangler.jsonc` under `"vars"` (or in the Cloudflare Dashboard under **Workers & Pages → `ontario-rare-birds-twitch-desk` → Settings → Variables and Secrets**) and deploy.
4. *(Recommended in GA4 Admin)*:
   * Mark `outbound_observation_click` and `open_briefing` as **Key events** (conversions).
   * Register **Custom dimensions** (Event scope) for `taxon_group`, `ontario_region`, `species_name`, `data_source`, `rarity_tier`, and `trigger_source` so they appear directly in Explorations and standard reports.
