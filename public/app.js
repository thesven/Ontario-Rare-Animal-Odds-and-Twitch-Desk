import {
  buildCardSparklineSvg,
  matchesOddsBand,
  renderBriefingHistoryChart,
  renderCorridorMatrix,
  renderDecayScatterPlot,
  renderFeaturedMoversStrip,
  renderOddsHistogram,
  renderProbabilityWaterfall,
  renderTierBreakdownCard,
  renderWeatherTelemetryViz,
} from "/charts.js";
import { createOntarioMapController } from "/map.js";

const ONTARIO_TIMEZONE = "America/Toronto";

const FALLBACK_REGIONS = [
  "Greater Toronto Area / York Region",
  "Hamilton & Niagara",
  "Southwestern Ontario",
  "Bruce-Grey & Huron-Waterloo",
  "Algonquin / Muskoka",
  "Kingston & Lake Ontario East",
  "Ottawa Valley & Eastern Ontario",
  "Northeastern Ontario",
  "Northwestern Ontario",
];

const TIER_LABELS = {
  mega: "★ MEGA",
  irruptive: "◆ IRRUPTIVE",
  notable: "● NOTABLE",
};

const TREND_LABELS = {
  new: "NEW",
  rising: "RISING",
  fading: "FADING",
  steady: "STEADY",
};

const TAXON_OPTIONS = [
  { key: "ALL", label: "All Wildlife" },
  { key: "birds", label: "Birds" },
  { key: "mammals", label: "Mammals" },
  { key: "amphibians", label: "Amphibians" },
  { key: "insects", label: "Insects" },
];

const TAXON_LABELS = {
  birds: "Birds",
  mammals: "Mammals",
  amphibians: "Amphibians",
  insects: "Insects",
};

const SOURCE_LABELS = {
  ebird: "eBird",
  inaturalist: "iNat · RG",
  "ebird+inat": "✦ eBird + iNat",
};

const state = {
  snapshot: null,
  selectedTaxon: "ALL",
  selectedRegion: "ALL",
  selectedTier: "ALL",
  selectedBand: "ALL",
  searchQuery: "",
  sortBy: "odds",
  oddsFormat: "pct",
  selectedAlertId: null,
  analyticsExpanded: true,
};

const torontoTimeFmt = new Intl.DateTimeFormat("en-CA", {
  timeZone: ONTARIO_TIMEZONE,
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

const els = {
  freshnessPill: document.getElementById("freshness-pill"),
  freshnessText: document.getElementById("freshness-text"),
  activeCountText: document.getElementById("active-count-text"),
  pctBtn: document.getElementById("odds-format-pct"),
  americanBtn: document.getElementById("odds-format-american"),
  taxonPills: document.getElementById("taxon-pills"),
  toggleAnalyticsBtn: document.getElementById("toggle-analytics-btn"),
  analyticsBody: document.getElementById("analytics-body"),
  featuredMoversStrip: document.getElementById("featured-movers-strip"),
  vizTierBreakdown: document.getElementById("viz-tier-breakdown"),
  vizOddsHistogram: document.getElementById("viz-odds-histogram"),
  vizCorridorMatrix: document.getElementById("viz-corridor-matrix"),
  vizDecayScatter: document.getElementById("viz-decay-scatter"),
  searchInput: document.getElementById("alert-search"),
  sortSelect: document.getElementById("alert-sort"),
  resetFiltersWrap: document.getElementById("reset-filters-wrap"),
  resetFiltersBtn: document.getElementById("reset-filters-btn"),
  regionPills: document.getElementById("region-pills"),
  boardSummary: document.getElementById("board-summary"),
  emptyState: document.getElementById("empty-state"),
  emptyStateTitle: document.getElementById("empty-state-title"),
  emptyStateMessage: document.getElementById("empty-state-message"),
  oddsList: document.getElementById("odds-list"),
  workspaceGrid: document.getElementById("workspace-grid"),
  viewBtnBoard: document.getElementById("view-btn-board"),
  viewBtnMap: document.getElementById("view-btn-map"),
  mapCanvas: document.getElementById("map-canvas"),
  mapMeta: document.getElementById("map-meta"),
  dialog: document.getElementById("briefing-dialog"),
  briefingCloseForm: document.getElementById("briefing-close-form"),
  briefingKicker: document.getElementById("briefing-kicker"),
  briefingTitle: document.getElementById("briefing-title"),
  briefingSubtitle: document.getElementById("briefing-subtitle"),
  briefingMedia: document.getElementById("briefing-media"),
  briefingPhoto: document.getElementById("briefing-photo"),
  briefingPhotoCaption: document.getElementById("briefing-photo-caption"),
  briefingMetrics: document.getElementById("briefing-metrics"),
  briefingHistoryChart: document.getElementById("briefing-history-chart"),
  briefingWaterfall: document.getElementById("briefing-waterfall"),
  briefingHeadline: document.getElementById("briefing-headline"),
  briefingRationale: document.getElementById("briefing-rationale"),
  briefingWeatherViz: document.getElementById("briefing-weather-viz"),
  briefingWeatherSummary: document.getElementById("briefing-weather-summary"),
  briefingWeatherNotes: document.getElementById("briefing-weather-notes"),
  briefingConsiderations: document.getElementById("briefing-considerations"),
  briefingMeta: document.getElementById("briefing-meta"),
  briefingSourceLink: document.getElementById("briefing-source-link"),
};

function formatRelativeAge(isoString) {
  if (!isoString) return "unknown";
  const parsedMs = Date.parse(isoString);
  if (Number.isNaN(parsedMs)) return "unknown";
  const diffMin = Math.max(0, Math.round((Date.now() - parsedMs) / 60_000));
  if (diffMin < 1) return "just now";
  if (diffMin < 60) return `${diffMin}m ago`;
  const hours = Math.floor(diffMin / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  return `${days}d ago`;
}

function formatTorontoTimestamp(isoString) {
  if (!isoString) return "—";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return "—";
  return `${torontoTimeFmt.format(parsed)} ET`;
}

function formatProbabilityPct(probability) {
  return `${Math.round(probability * 100)}%`;
}

function formatTrendLabel(alert) {
  const base = TREND_LABELS[alert.trend_direction] ?? "STEADY";
  if (alert.trend_direction === "rising" || alert.trend_direction === "fading") {
    const pctDelta = Math.round(alert.probability_delta * 100);
    const sign = pctDelta > 0 ? "+" : "";
    return `${base} ${sign}${pctDelta}%`;
  }
  return base;
}

function hasActiveFilters() {
  return (
    state.selectedTaxon !== "ALL" ||
    state.selectedRegion !== "ALL" ||
    state.selectedTier !== "ALL" ||
    state.selectedBand !== "ALL" ||
    state.searchQuery.trim() !== ""
  );
}

function getFilteredAlerts() {
  const alerts = state.snapshot?.alerts ?? [];
  const query = state.searchQuery.trim().toLowerCase();

  const filtered = alerts.filter((alert) => {
    if (state.selectedTaxon !== "ALL" && (alert.taxon_group ?? "birds") !== state.selectedTaxon) {
      return false;
    }
    if (state.selectedRegion !== "ALL" && alert.ontario_region !== state.selectedRegion) {
      return false;
    }
    if (state.selectedTier !== "ALL" && alert.rarity_tier !== state.selectedTier) {
      return false;
    }
    if (!matchesOddsBand(alert.refind_probability, state.selectedBand)) {
      return false;
    }
    if (!query) return true;
    const haystack = [
      alert.common_name,
      alert.scientific_name,
      alert.taxon_group,
      alert.data_source,
      alert.hotspot_name,
      alert.county_name,
      alert.ontario_region,
    ]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    return haystack.includes(query);
  });

  return filtered.toSorted((a, b) => {
    if (state.sortBy === "risers") {
      return b.probability_delta - a.probability_delta || b.refind_probability - a.refind_probability;
    }
    if (state.sortBy === "recent") {
      return Date.parse(b.last_seen_at) - Date.parse(a.last_seen_at);
    }
    if (state.sortBy === "confirmed") {
      return b.confirmation_count - a.confirmation_count || b.refind_probability - a.refind_probability;
    }
    return b.refind_probability - a.refind_probability || b.confirmation_count - a.confirmation_count;
  });
}

function selectAndOpenAlert(alert, { scrollIntoView = false } = {}) {
  if (!alert) return;
  state.selectedAlertId = alert.alert_id;
  renderAll();
  mapController.setSelectedAlert(alert.alert_id);
  if (scrollIntoView) {
    const card = els.oddsList.querySelector(`[data-alert-id="${CSS.escape(alert.alert_id)}"]`);
    card?.scrollIntoView({ block: "nearest" });
  }
  openBriefingDialog(alert);
}

function renderHeaderAndPills() {
  const snapshot = state.snapshot;
  const alerts = snapshot?.alerts ?? [];
  const regions = snapshot?.regions?.length ? snapshot.regions : FALLBACK_REGIONS;

  if (snapshot) {
    els.freshnessPill.dataset.status = snapshot.status;
    els.freshnessText.textContent = `Updated ${formatTorontoTimestamp(snapshot.generated_at)} (${formatRelativeAge(snapshot.generated_at)})`;
    const noun = alerts.length === 1 ? "alert" : "alerts";
    els.activeCountText.textContent = `${alerts.length} active ${noun}`;
  }

  if (els.resetFiltersWrap) {
    els.resetFiltersWrap.hidden = !hasActiveFilters();
  }

  if (els.taxonPills) {
    const taxonCounts = new Map();
    for (const opt of TAXON_OPTIONS) taxonCounts.set(opt.key, 0);
    for (const alert of alerts) {
      const grp = alert.taxon_group ?? "birds";
      taxonCounts.set(grp, (taxonCounts.get(grp) ?? 0) + 1);
    }

    const taxonNodes = TAXON_OPTIONS.map((opt) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "taxon-pill";
      btn.dataset.taxon = opt.key;
      btn.setAttribute("aria-pressed", String(state.selectedTaxon === opt.key));

      const lbl = document.createElement("span");
      lbl.textContent = opt.label;
      const cnt = document.createElement("span");
      cnt.className = "pill-count tabular";
      cnt.textContent = String(opt.key === "ALL" ? alerts.length : taxonCounts.get(opt.key) ?? 0);

      btn.append(lbl, cnt);
      btn.addEventListener("click", () => {
        state.selectedTaxon = opt.key;
        renderAll();
      });
      return btn;
    });
    els.taxonPills.replaceChildren(...taxonNodes);
  }

  const counts = new Map();
  for (const region of regions) counts.set(region, 0);
  for (const alert of alerts) {
    if (state.selectedTaxon !== "ALL" && (alert.taxon_group ?? "birds") !== state.selectedTaxon) {
      continue;
    }
    counts.set(alert.ontario_region, (counts.get(alert.ontario_region) ?? 0) + 1);
  }

  const pillNodes = [];
  const makePill = (regionKey, label, count) => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "region-pill";
    btn.dataset.region = regionKey;
    btn.setAttribute("aria-pressed", String(state.selectedRegion === regionKey));

    const labelSpan = document.createElement("span");
    labelSpan.textContent = label;
    const countSpan = document.createElement("span");
    countSpan.className = "pill-count tabular";
    countSpan.textContent = String(count);

    btn.append(labelSpan, countSpan);
    btn.addEventListener("click", () => {
      state.selectedRegion = regionKey;
      renderAll();
      mapController.focusRegion(regionKey);
    });
    return btn;
  };

  const totalRegionCount =
    state.selectedTaxon === "ALL"
      ? alerts.length
      : alerts.filter((a) => (a.taxon_group ?? "birds") === state.selectedTaxon).length;
  pillNodes.push(makePill("ALL", "All Ontario", totalRegionCount));
  for (const region of regions) {
    pillNodes.push(makePill(region, region, counts.get(region) ?? 0));
  }
  els.regionPills.replaceChildren(...pillNodes);
}

function renderAnalyticsDeck(filteredAlerts) {
  const allAlerts = state.snapshot?.alerts ?? [];
  const taxonAlerts =
    state.selectedTaxon === "ALL"
      ? allAlerts
      : allAlerts.filter((a) => (a.taxon_group ?? "birds") === state.selectedTaxon);
  const regions = state.snapshot?.regions?.length ? state.snapshot.regions : FALLBACK_REGIONS;
  const regionScopedAlerts =
    state.selectedRegion === "ALL"
      ? taxonAlerts
      : taxonAlerts.filter((a) => a.ontario_region === state.selectedRegion);

  renderFeaturedMoversStrip(els.featuredMoversStrip, filteredAlerts.length ? filteredAlerts : taxonAlerts, {
    oddsFormat: state.oddsFormat,
    selectedAlertId: state.selectedAlertId,
    onSelectAlert: (alert) => selectAndOpenAlert(alert, { scrollIntoView: true }),
  });

  renderTierBreakdownCard(els.vizTierBreakdown, regionScopedAlerts, {
    selectedTier: state.selectedTier,
    onSelectTier: (tier) => {
      state.selectedTier = tier;
      renderAll();
    },
  });

  renderOddsHistogram(els.vizOddsHistogram, regionScopedAlerts, {
    selectedBand: state.selectedBand,
    onSelectBand: (band) => {
      state.selectedBand = band;
      renderAll();
    },
  });

  renderCorridorMatrix(els.vizCorridorMatrix, taxonAlerts, regions, {
    selectedRegion: state.selectedRegion,
    onSelectRegion: (region) => {
      state.selectedRegion = region;
      renderAll();
      mapController.focusRegion(region);
    },
  });

  renderDecayScatterPlot(els.vizDecayScatter, filteredAlerts, {
    generatedAt: state.snapshot?.generated_at ?? null,
    selectedAlertId: state.selectedAlertId,
    onSelectAlert: (alert) => selectAndOpenAlert(alert, { scrollIntoView: true }),
  });
}

function createFactorChip(factor) {
  const chip = document.createElement("span");
  chip.className = "factor-chip";

  const label = document.createElement("span");
  label.textContent = factor.label;

  const impact = document.createElement("span");
  impact.className =
    factor.impact >= 0 ? "factor-impact-pos tabular" : "factor-impact-neg tabular";
  const pct = Math.round(factor.impact * 100);
  impact.textContent = `${pct >= 0 ? "+" : ""}${pct}%`;

  chip.append(label, impact);
  return chip;
}

function formatSourceLabel(alert) {
  const dataSource = alert.data_source ?? "ebird";
  if (dataSource === "ebird+inat") return "✦ eBird + iNat";
  if (dataSource === "inaturalist") {
    const isResearchGrade = (alert.scoring_factors ?? []).some(
      (f) => f.label === "Research-grade ID",
    );
    return isResearchGrade ? "iNat · RG" : "iNat · Photo";
  }
  return "eBird";
}

function createAlertCard(alert, index = 0) {
  const li = document.createElement("li");
  li.className = "odds-list-item";

  const article = document.createElement("article");
  article.className = "odds-card";
  article.dataset.alertId = alert.alert_id;
  article.dataset.tier = alert.rarity_tier;
  article.dataset.selected = String(state.selectedAlertId === alert.alert_id);

  const top = document.createElement("div");
  top.className = "card-top";

  const speciesBlock = document.createElement("div");
  speciesBlock.className = "species-block";

  const badgeRow = document.createElement("div");
  badgeRow.className = "badge-row";

  const taxonGroup = alert.taxon_group ?? "birds";
  const taxonBadge = document.createElement("span");
  taxonBadge.className = "taxon-badge";
  taxonBadge.dataset.taxon = taxonGroup;
  taxonBadge.textContent = TAXON_LABELS[taxonGroup] ?? "Birds";
  badgeRow.appendChild(taxonBadge);

  const tierBadge = document.createElement("span");
  tierBadge.className = "tier-badge";
  tierBadge.dataset.tier = alert.rarity_tier;
  tierBadge.textContent = TIER_LABELS[alert.rarity_tier] ?? "● NOTABLE";
  badgeRow.appendChild(tierBadge);

  const dataSource = alert.data_source ?? "ebird";
  const sourceBadge = document.createElement("span");
  sourceBadge.className = "source-badge";
  sourceBadge.dataset.source = dataSource;
  sourceBadge.textContent = formatSourceLabel(alert);
  badgeRow.appendChild(sourceBadge);

  if (alert.is_threatened) {
    const threatenedBadge = document.createElement("span");
    threatenedBadge.className = "threatened-badge";
    threatenedBadge.textContent = "🛡 Threatened";
    badgeRow.appendChild(threatenedBadge);
  }

  const trendBadge = document.createElement("span");
  trendBadge.className = "trend-badge tabular";
  trendBadge.dataset.trend = alert.trend_direction;
  trendBadge.textContent = formatTrendLabel(alert);
  badgeRow.appendChild(trendBadge);

  if (alert.is_private_location) {
    const privBadge = document.createElement("span");
    privBadge.className = "privacy-badge";
    privBadge.textContent =
      dataSource === "inaturalist"
        ? "Obscured · Sensitive / Private"
        : "Approximate Location · Private Property";
    badgeRow.appendChild(privBadge);
  }

  const titleRow = document.createElement("div");
  titleRow.className = "species-title-row";

  if (typeof alert.photo_url === "string" && alert.photo_url.startsWith("https://")) {
    const thumb = document.createElement("img");
    thumb.className = "card-thumb";
    thumb.src = alert.photo_url;
    thumb.alt = "";
    thumb.width = 48;
    thumb.height = 48;
    thumb.decoding = "async";
    thumb.referrerPolicy = "no-referrer";
    if (index >= 4) {
      thumb.loading = "lazy";
    }
    thumb.addEventListener("error", () => {
      thumb.hidden = true;
    });
    titleRow.appendChild(thumb);
  }

  const titleText = document.createElement("div");
  titleText.className = "species-title-text";

  const title = document.createElement("h3");
  title.className = "species-name";
  title.textContent = alert.common_name;

  const sci = document.createElement("p");
  sci.className = "scientific-name";
  sci.textContent = alert.scientific_name || "Ontario wildlife sighting";

  titleText.append(title, sci);
  titleRow.appendChild(titleText);
  speciesBlock.append(badgeRow, titleRow);

  const oddsTile = document.createElement("button");
  oddsTile.type = "button";
  oddsTile.className = "odds-tile";
  oddsTile.setAttribute(
    "aria-label",
    `Open Desk Briefing for ${alert.common_name}, ${formatProbabilityPct(alert.refind_probability)} (${alert.implied_odds})`,
  );

  const primaryOdds = document.createElement("span");
  primaryOdds.className = "odds-primary tabular";
  const secondaryOdds = document.createElement("span");
  secondaryOdds.className = "odds-secondary tabular";

  if (state.oddsFormat === "american") {
    primaryOdds.textContent = alert.implied_odds;
    secondaryOdds.textContent = `${formatProbabilityPct(alert.refind_probability)} refind`;
  } else {
    primaryOdds.textContent = formatProbabilityPct(alert.refind_probability);
    secondaryOdds.textContent = `Line ${alert.implied_odds}`;
  }
  oddsTile.append(primaryOdds, secondaryOdds);
  oddsTile.addEventListener("click", () => selectAndOpenAlert(alert));
  top.append(speciesBlock, oddsTile);

  const meter = document.createElement("div");
  meter.className = "prob-meter";

  const track = document.createElement("div");
  track.className = "prob-track";
  const fill = document.createElement("div");
  fill.className = "prob-fill";
  fill.style.setProperty("--prob-pct", `${Math.round(alert.refind_probability * 100)}%`);
  track.appendChild(fill);
  meter.append(track, buildCardSparklineSvg(alert.probability_history, alert.trend_direction));

  const loc = document.createElement("p");
  loc.className = "card-location";
  const countyPart = alert.county_name ? `${alert.county_name} · ` : "";
  loc.textContent = `${alert.hotspot_name} — ${countyPart}${alert.ontario_region}`;

  const meta = document.createElement("div");
  meta.className = "card-meta-row tabular";
  const seenSpan = document.createElement("span");
  seenSpan.textContent = `Last seen ${formatRelativeAge(alert.last_seen_at)} (${formatTorontoTimestamp(alert.last_seen_at)})`;
  const confSpan = document.createElement("span");
  confSpan.textContent = `${alert.confirmation_count} checklist(s) · ${alert.observer_count} observer(s)`;
  meta.append(seenSpan, confSpan);
  if (alert.weather?.summary) {
    const wxSpan = document.createElement("span");
    wxSpan.textContent = alert.weather.summary;
    meta.appendChild(wxSpan);
  }

  const factorsRow = document.createElement("div");
  factorsRow.className = "factors-row";
  for (const factor of alert.scoring_factors ?? []) {
    factorsRow.appendChild(createFactorChip(factor));
  }

  const actions = document.createElement("div");
  actions.className = "card-actions";

  const locateBtn = document.createElement("button");
  locateBtn.type = "button";
  locateBtn.className = "action-btn";
  locateBtn.textContent = "Locate";
  locateBtn.setAttribute("aria-label", `Locate ${alert.common_name} on map`);
  locateBtn.addEventListener("click", () => {
    state.selectedAlertId = alert.alert_id;
    renderAll();
    setMobileView("map");
    mapController.focusAlert(alert);
  });

  const briefingBtn = document.createElement("button");
  briefingBtn.type = "button";
  briefingBtn.className = "action-btn action-btn-primary";
  briefingBtn.textContent = "Desk Briefing";
  briefingBtn.setAttribute("aria-label", `Desk Briefing for ${alert.common_name}`);
  briefingBtn.addEventListener("click", () => selectAndOpenAlert(alert));

  actions.append(locateBtn, briefingBtn);

  article.append(top, meter, loc, meta, factorsRow, actions);
  li.appendChild(article);
  return li;
}

function renderBoard(preFiltered = null) {
  const filtered = preFiltered ?? getFilteredAlerts();
  const total = state.snapshot?.alerts?.length ?? 0;
  mapController.setAlerts(filtered);
  mapController.setSelectedAlert(state.selectedAlertId);

  if (total === 0) {
    els.boardSummary.textContent = state.snapshot?.message ?? "No active alerts cached.";
  } else {
    els.boardSummary.textContent = `Showing ${filtered.length} of ${total} active alerts`;
  }

  if (filtered.length === 0) {
    els.emptyState.hidden = false;
    els.emptyStateTitle.textContent =
      total === 0 ? "Quiet Ontario Board" : "No Matching Sightings";
    els.emptyStateMessage.textContent =
      total === 0
        ? state.snapshot?.message ?? "Next scheduled CA-ON check runs every 30 minutes."
        : "Try clearing your search query or clicking Reset All Filters.";
    els.oddsList.replaceChildren();
    return;
  }

  els.emptyState.hidden = true;
  els.oddsList.replaceChildren(...filtered.map((alert, idx) => createAlertCard(alert, idx)));
}

let lastOpenedAlertId = null;

function openBriefingDialog(alert) {
  lastOpenedAlertId = alert.alert_id;
  const briefing = alert.briefing ?? {
    headline: `${alert.common_name} at ${alert.hotspot_name}.`,
    odds_rationale: "Deterministic refind probability computed from recent checklists.",
    weather_and_habitat_notes: alert.weather?.summary ?? "No local weather telemetry attached.",
    field_considerations: alert.is_private_location
      ? "View strictly from public roadsides and respect private property."
      : "Stay on designated trails and follow Ontario birding ethics.",
    is_fallback: true,
    generated_at: state.snapshot?.generated_at ?? "",
  };

  els.briefingKicker.textContent = briefing.is_fallback
    ? "DESK ANALYST BRIEFING · DETERMINISTIC FALLBACK"
    : "DESK ANALYST BRIEFING · STRUCTURED AI ANALYSIS";
  els.briefingTitle.textContent = alert.common_name;
  const taxonLabel = TAXON_LABELS[alert.taxon_group ?? "birds"] ?? "Wildlife";
  const sourceLabel = formatSourceLabel(alert);
  els.briefingSubtitle.textContent = `${taxonLabel} · ${sourceLabel} · ${alert.hotspot_name} · ${alert.ontario_region}`;

  if (els.briefingMedia && els.briefingPhoto && els.briefingPhotoCaption) {
    if (typeof alert.photo_url === "string" && alert.photo_url.startsWith("https://")) {
      els.briefingPhoto.src = alert.photo_url;
      els.briefingPhoto.alt = `Field observation photo of ${alert.common_name}`;
      els.briefingPhotoCaption.textContent =
        alert.photo_attribution || "Community observation photo · iNaturalist";
      els.briefingMedia.hidden = false;
    } else {
      els.briefingMedia.hidden = true;
      els.briefingPhoto.removeAttribute("src");
      els.briefingPhoto.alt = "";
      els.briefingPhotoCaption.textContent = "";
    }
  }

  if (els.briefingSourceLink) {
    if (typeof alert.external_url === "string" && alert.external_url.startsWith("https://")) {
      els.briefingSourceLink.href = alert.external_url;
      els.briefingSourceLink.textContent =
        alert.data_source === "ebird" ? "View eBird Hotspot ↗" : "View on iNaturalist ↗";
      els.briefingSourceLink.hidden = false;
    } else {
      els.briefingSourceLink.hidden = true;
      els.briefingSourceLink.href = "#";
    }
  }

  const createMetric = (label, value) => {
    const box = document.createElement("div");
    box.className = "metric-box";
    const lbl = document.createElement("div");
    lbl.className = "metric-label";
    lbl.textContent = label;
    const val = document.createElement("div");
    val.className = "metric-val tabular";
    val.textContent = value;
    box.append(lbl, val);
    return box;
  };

  els.briefingMetrics.replaceChildren(
    createMetric("Refind Odds", `${formatProbabilityPct(alert.refind_probability)} (${alert.implied_odds})`),
    createMetric("Confirmations", `${alert.confirmation_count} / ${alert.observer_count} obs`),
    createMetric("Momentum", formatTrendLabel(alert)),
  );

  renderBriefingHistoryChart(els.briefingHistoryChart, alert);
  renderProbabilityWaterfall(els.briefingWaterfall, alert);
  renderWeatherTelemetryViz(els.briefingWeatherViz, alert.weather ?? null);

  els.briefingHeadline.textContent = briefing.headline;
  els.briefingRationale.textContent = briefing.odds_rationale;
  els.briefingWeatherSummary.textContent =
    alert.weather?.summary ?? "Local weather telemetry unavailable";
  els.briefingWeatherNotes.textContent = briefing.weather_and_habitat_notes;
  els.briefingConsiderations.textContent = briefing.field_considerations;
  els.briefingMeta.textContent = `Generated ${formatTorontoTimestamp(briefing.generated_at)}`;

  els.dialog.removeAttribute("data-closing");
  if (!els.dialog.open) {
    els.dialog.showModal();
  }
}

let supportsDisplayTransition;
function canTransitionDisplay() {
  if (supportsDisplayTransition !== undefined) return supportsDisplayTransition;
  if (!window.CSS?.supports?.("transition-behavior", "allow-discrete") || !document.body) {
    return false;
  }
  const probe = document.createElement("div");
  probe.style.cssText = "transition: display 1s allow-discrete !important; display: block;";
  document.body.appendChild(probe);
  getComputedStyle(probe).display;
  probe.style.display = "none";
  supportsDisplayTransition = getComputedStyle(probe).display === "block";
  probe.remove();
  return supportsDisplayTransition;
}

function supportsTopLayerExit() {
  return window.CSS?.supports?.("overlay", "auto") && canTransitionDisplay();
}

async function closeTopLayer(dialog) {
  if (!dialog?.open) return;
  if (!supportsTopLayerExit()) {
    dialog.setAttribute("data-closing", "");
    const animations = dialog.getAnimations({ subtree: true });
    if (animations.length > 0) {
      await Promise.race([
        Promise.allSettled(animations.map((a) => a.finished)),
        new Promise((resolve) => setTimeout(resolve, 600)),
      ]);
    }
    if (!dialog.hasAttribute("data-closing")) return;
    dialog.removeAttribute("data-closing");
  }
  dialog.close();
}

function installDialogHandlers() {
  els.dialog.addEventListener("cancel", (event) => {
    event.preventDefault();
    closeTopLayer(els.dialog);
  });

  els.briefingCloseForm?.addEventListener("submit", (event) => {
    event.preventDefault();
    closeTopLayer(els.dialog);
  });

  if ("closedBy" in HTMLDialogElement.prototype) {
    return;
  }
  const isOutsideDialog = (event, dialog) => {
    const rect = dialog.getBoundingClientRect();
    return (
      event.clientX < rect.left ||
      event.clientX > rect.right ||
      event.clientY < rect.top ||
      event.clientY > rect.bottom
    );
  };
  let pressedOutside = false;
  els.dialog.addEventListener("pointerdown", (event) => {
    pressedOutside = isOutsideDialog(event, els.dialog);
  });
  els.dialog.addEventListener("pointerup", (event) => {
    if (pressedOutside && isOutsideDialog(event, els.dialog)) {
      closeTopLayer(els.dialog);
    }
    pressedOutside = false;
  });
}

function setMobileView(view) {
  if (!els.workspaceGrid) return;
  els.workspaceGrid.dataset.view = view;
  const isMap = view === "map";
  els.viewBtnBoard?.setAttribute("aria-pressed", String(!isMap));
  els.viewBtnMap?.setAttribute("aria-pressed", String(isMap));
  if (isMap) {
    requestAnimationFrame(() => mapController.resize());
  }
}

const mapController = createOntarioMapController({
  container: els.mapCanvas,
  statusEl: els.mapMeta,
  onSelectAlert: (alertId) => {
    const match = (state.snapshot?.alerts ?? []).find((item) => item.alert_id === alertId);
    if (!match) return;
    selectAndOpenAlert(match, { scrollIntoView: true });
  },
});

els.viewBtnBoard?.addEventListener("click", () => setMobileView("board"));
els.viewBtnMap?.addEventListener("click", () => setMobileView("map"));

function renderAll() {
  const filtered = getFilteredAlerts();
  renderHeaderAndPills();
  renderAnalyticsDeck(filtered);
  renderBoard(filtered);
}

async function loadBoard() {
  try {
    const response = await fetch("/api/board", {
      signal: AbortSignal.timeout(10_000),
    });
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    state.snapshot = await response.json();
    renderAll();
  } catch (err) {
    els.freshnessPill.dataset.status = "quiet";
    els.freshnessText.textContent = "Snapshot unavailable";
    els.boardSummary.textContent = `Unable to load /api/board (${err.message}).`;
    els.emptyState.hidden = false;
  }
}

els.pctBtn.addEventListener("click", () => {
  state.oddsFormat = "pct";
  els.pctBtn.setAttribute("aria-pressed", "true");
  els.americanBtn.setAttribute("aria-pressed", "false");
  renderAll();
});

els.americanBtn.addEventListener("click", () => {
  state.oddsFormat = "american";
  els.pctBtn.setAttribute("aria-pressed", "false");
  els.americanBtn.setAttribute("aria-pressed", "true");
  renderAll();
});

els.toggleAnalyticsBtn?.addEventListener("click", () => {
  state.analyticsExpanded = !state.analyticsExpanded;
  els.toggleAnalyticsBtn.setAttribute("aria-expanded", String(state.analyticsExpanded));
  els.toggleAnalyticsBtn.textContent = state.analyticsExpanded
    ? "Hide Analytics"
    : "Show Analytics";
  if (els.analyticsBody) {
    els.analyticsBody.hidden = !state.analyticsExpanded;
  }
});

els.resetFiltersBtn?.addEventListener("click", () => {
  state.selectedTaxon = "ALL";
  state.selectedRegion = "ALL";
  state.selectedTier = "ALL";
  state.selectedBand = "ALL";
  state.searchQuery = "";
  if (els.searchInput) els.searchInput.value = "";
  renderAll();
  mapController.focusRegion("ALL");
});

els.searchInput.addEventListener("input", (event) => {
  state.searchQuery = event.target.value;
  renderAll();
});

els.sortSelect.addEventListener("change", (event) => {
  state.sortBy = event.target.value;
  renderBoard();
});

els.dialog.addEventListener("close", () => {
  els.dialog.removeAttribute("data-closing");
  els.dialog.returnValue = "";
  if (lastOpenedAlertId) {
    const targetBtn = els.oddsList.querySelector(
      `[data-alert-id="${CSS.escape(lastOpenedAlertId)}"] .action-btn-primary`,
    );
    if (targetBtn instanceof HTMLElement) {
      targetBtn.focus({ preventScroll: true });
    }
  }
  lastOpenedAlertId = null;
});

installDialogHandlers();
loadBoard();
