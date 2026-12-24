"""Structural contract tests for static frontend assets in public/."""

import json
import re
from pathlib import Path
from typing import get_args

from twitch_desk.config import BASE_REFIND_PRIOR, ONTARIO_REGIONS
from twitch_desk.models import HardToFindReason
from twitch_desk.regions import ONTARIO_BOUNDS, REGION_BOUNDS

PUBLIC_DIR = Path(__file__).resolve().parent.parent / "public"


def test_index_html_semantic_structure_and_native_dialog() -> None:
    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")

    assert '<meta name="color-scheme" content="dark"' in html
    assert '<search class="controls-search">' in html
    assert '<label for="alert-search"' in html
    assert '<label for="alert-sort"' in html
    assert 'closedby="any"' in html
    assert "<dialog" in html
    assert 'role="dialog"' not in html
    assert "aria-modal" not in html
    assert "onclick=" not in html
    assert 'src="/app.js"' in html
    assert "maplibre-gl@5.2.0/dist/maplibre-gl.css" in html
    assert "maplibre-gl@5.2.0/dist/maplibre-gl.js" in html
    assert "integrity=" in html
    assert 'id="view-btn-board"' in html
    assert 'id="view-btn-map"' in html
    assert 'id="featured-movers-strip"' in html
    assert 'id="taxon-pills"' in html
    assert 'id="analytics-body"' in html
    assert 'id="briefing-media"' in html
    assert 'id="briefing-source-link"' in html
    assert '<meta name="referrer"' in html
    assert 'fetchpriority="low"' in html
    assert 'id="briefing-history-chart"' in html
    assert 'id="briefing-waterfall"' in html
    assert 'id="briefing-weather-viz"' in html


def test_styles_css_modern_dialog_scroll_containment_and_tokens() -> None:
    css = (PUBLIC_DIR / "styles.css").read_text(encoding="utf-8")

    assert "color-scheme: dark;" in css
    assert "--accent-gold:" in css
    assert "--brand-plum:" in css
    assert "--in-oklab:" in css
    assert "@media (forced-colors: active)" in css
    assert "transition-behavior: allow-discrete;" in css
    assert ".odds-list > li:nth-child(n + 7)" in css
    assert "content-visibility: auto;" in css
    assert "contain-intrinsic-size:" in css
    assert "dialog.briefing-drawer:modal" in css
    assert "overscroll-behavior: contain;" in css
    assert "dialog.briefing-drawer::backdrop" in css
    assert "overflow: hidden;" in css
    assert "tabular-nums" in css
    assert "100dvh" in css
    assert "@font-face" in css
    assert "font-size-adjust: from-font;" in css

    for font_name in (
        "space-grotesk-latin-wght-normal.woff2",
        "instrument-sans-latin-wght-normal.woff2",
        "instrument-sans-latin-wght-italic.woff2",
    ):
        assert (PUBLIC_DIR / "fonts" / font_name).is_file()
        assert font_name in css

    for match in re.finditer(r"font-size:\s*([0-9.]+)rem", css):
        assert float(match.group(1)) >= 0.8125


def test_app_js_covers_all_9_regions_and_modern_apis() -> None:
    js = (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")

    for region in ONTARIO_REGIONS:
        assert region in js
    assert 'fetch("/api/board"' in js
    assert "AbortSignal.timeout" in js
    assert ".toSorted(" in js
    assert "replaceChildren(" in js
    assert "America/Toronto" in js
    assert "showModal()" in js
    assert "closedBy" in js
    assert 'from "/charts.js"' in js
    assert 'from "/map.js"' in js


def test_charts_js_exports_data_visualizations_and_accessible_svgs() -> None:
    charts_js = (PUBLIC_DIR / "charts.js").read_text(encoding="utf-8")

    expected_exports = (
        "export function renderFeaturedMoversStrip",
        "export function renderTierBreakdownCard",
        "export function renderOddsHistogram",
        "export function renderCorridorMatrix",
        "export function renderDecayScatterPlot",
        "export function buildCardSparklineSvg",
        "export function renderProbabilityWaterfall",
        "export function renderBriefingHistoryChart",
        "export function renderWeatherTelemetryViz",
    )
    for export_sig in expected_exports:
        assert export_sig in charts_js
    assert 'role: "img"' in charts_js
    assert 'svgEl("title"' in charts_js
    assert "innerHTML" not in charts_js
    # Data-viz desk: dot plot of every line, corridor x taxon heatmap, pixel-true SVG sizing.
    assert "swarm-dot" in charts_js
    assert '"heatmap-table"' in charts_js
    assert "function innerWidth(" in charts_js

    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    assert 'class="ledger-head"' in html
    assert "viz-swarm" in html
    app_js = (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "ResizeObserver" in app_js
    assert ".odds-tile`" in app_js


def test_map_js_bounds_match_python_single_source_of_truth() -> None:
    map_js = (PUBLIC_DIR / "map.js").read_text(encoding="utf-8")

    ontario_match = re.search(r"export const ONTARIO_BOUNDS = (\[[^\]]+\]);", map_js)
    assert ontario_match is not None
    assert tuple(json.loads(ontario_match.group(1))) == ONTARIO_BOUNDS

    region_match = re.search(r"export const REGION_BOUNDS = (\{[\s\S]*?\n\});", map_js)
    assert region_match is not None
    raw_obj = re.sub(r",(\s*[}\]])", r"\1", region_match.group(1))
    parsed_regions = {k: tuple(v) for k, v in json.loads(raw_obj).items()}
    assert parsed_regions == REGION_BOUNDS
    assert '"text-font": ["Noto Sans Regular"]' in map_js


def test_frontend_copy_hygiene_and_prior_consistency() -> None:
    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    assert "desk-eyebrow" not in html
    assert "briefing-kicker" not in html

    for filename in ("index.html", "app.js", "charts.js", "map.js"):
        content = (PUBLIC_DIR / filename).read_text(encoding="utf-8")
        assert "\u2014" not in content, f"Unexpected em-dash in {filename}"
        assert "\u2013" not in content, f"Unexpected en-dash in {filename}"

    charts_js = (PUBLIC_DIR / "charts.js").read_text(encoding="utf-8")
    prior_match = re.search(r"const BASE_PRIOR_PROB = ([0-9.]+);", charts_js)
    assert prior_match is not None
    assert float(prior_match.group(1)) == BASE_REFIND_PRIOR


def test_analytics_js_privacy_guards_and_app_instrumentation() -> None:
    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    assert "GTM-WBHTPNJN" in html

    analytics_js = (PUBLIC_DIR / "analytics.js").read_text(encoding="utf-8")
    assert "/api/config" in analytics_js
    assert "doNotTrack" in analytics_js
    assert "globalPrivacyControl" in analytics_js
    assert "anonymize_ip: true" in analytics_js
    assert "allow_google_signals: false" in analytics_js
    assert "https://www.googletagmanager.com/gtag/js" in analytics_js

    app_js = (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")
    assert 'from "/analytics.js"' in app_js
    assert "initAnalytics()" in app_js
    for event_name in (
        "board_loaded",
        "select_taxon",
        "filter_region",
        "search_alerts",
        "open_briefing",
        "outbound_observation_click",
    ):
        assert event_name in app_js


def test_hard_to_find_labels_cover_every_reason_and_reach_the_page() -> None:
    rarity_js = (PUBLIC_DIR / "rarity.js").read_text(encoding="utf-8")
    labels = re.search(r"HARD_TO_FIND_LABELS = \{(.*?)\};", rarity_js, re.DOTALL)
    assert labels is not None
    keys = re.findall(r"^  (\w+): \"", labels.group(1), re.MULTILINE)
    assert set(keys) == set(get_args(HardToFindReason))
    # The order of the labels is the order of the strip, and owls lead it.
    assert keys[0] == "owl"

    html = (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")
    assert 'id="hard-to-find-list"' in html
    assert html.index('id="hard-to-find"') < html.index('id="odds-list"')
    app_js = (PUBLIC_DIR / "app.js").read_text(encoding="utf-8")
    assert "renderHardToFindStrip()" in app_js
    assert "state.hardToFindOnly" in app_js


def test_map_keeps_hard_to_find_sightings_out_of_clusters() -> None:
    map_js = (PUBLIC_DIR / "map.js").read_text(encoding="utf-8")
    source = re.search(r"addSource\(HARD_SOURCE_ID, \{(.*?)\}\);", map_js, re.DOTALL)
    assert source is not None
    assert "cluster" not in source.group(1)
    assert "hardToFindAlerts()" in source.group(1)
