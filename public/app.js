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
import { lightOutlook, loadForecast } from "/forecast.js";
import { compassName, describeWindow, goodLightLine, goodLightWindows } from "/light.js";
import { HARD_TO_FIND_LABELS, sortHardToFind } from "/rarity.js";
import { createOntarioMapController } from "/map.js";
import { createDebouncedTracker, initAnalytics, trackEvent } from "/analytics.js";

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
  mega: "Mega rarity",
  irruptive: "Irruptive",
  notable: "Notable",
};

const TREND_LABELS = {
  new: "New line",
  rising: "Rising",
  fading: "Fading",
  steady: "Steady",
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

const state = {
  snapshot: null,
  selectedTaxon: "ALL",
  selectedRegion: "ALL",
  selectedTier: "ALL",
  selectedBand: "ALL",
  hardToFindOnly: false,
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
  hardStrip: document.getElementById("hard-to-find"),
  hardList: document.getElementById("hard-to-find-list"),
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
  briefingLightList: document.getElementById("briefing-light-list"),
  briefingLight: document.getElementById("briefing-light"),
  briefingLightStatus: document.getElementById("briefing-light-status"),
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
  if (!isoString) return "Unavailable";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return "Unavailable";
  return `${torontoTimeFmt.format(parsed)} ET`;
}

function formatProbabilityPct(probability) {
  return `${Math.round(probability * 100)}%`;
}

function formatTrendLabel(alert) {
  const base = TREND_LABELS[alert.trend_direction] ?? "Steady";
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
    state.hardToFindOnly ||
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
    if (state.hardToFindOnly && !alert.hard_to_find) return false;
    if (!query) return true;
    const haystack = [
      alert.common_name,
      alert.scientific_name,
      alert.taxon_group,
      alert.data_source,
      alert.hotspot_name,
      alert.county_name,
      alert.ontario_region,
      alert.hard_to_find ? `hard to find ${HARD_TO_FIND_LABELS[alert.hard_to_find]}` : null,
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

function selectAndOpenAlert(alert, { scrollIntoView = false, triggerSource = "board" } = {}) {
  if (!alert) return;
  state.selectedAlertId = alert.alert_id;
  renderAll();
  mapController.setSelectedAlert(alert.alert_id);
  if (scrollIntoView) {
    const card = els.oddsList.querySelector(`[data-alert-id="${CSS.escape(alert.alert_id)}"]`);
    card?.scrollIntoView({ block: "nearest" });
  }
  trackEvent("open_briefing", {
    alert_id: alert.alert_id,
    species_name: alert.common_name,
    taxon_group: alert.taxon_group ?? "birds",
    data_source: alert.data_source ?? "ebird",
    ontario_region: alert.ontario_region,
    rarity_tier: alert.rarity_tier,
    hard_to_find: alert.hard_to_find ?? "no",
    refind_probability_pct: Math.round((alert.refind_probability ?? 0) * 100),
    has_photo: Boolean(alert.photo_url),
    trigger_source: triggerSource,
  });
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
        trackEvent("select_taxon", {
          taxon_group: opt.key,
          result_count: getFilteredAlerts().length,
        });
      });
      return btn;
    });
    const hardBtn = document.createElement("button");
    hardBtn.type = "button";
    hardBtn.className = "taxon-pill hard-pill";
    hardBtn.setAttribute("aria-pressed", String(state.hardToFindOnly));
    const hardCount = document.createElement("span");
    hardCount.className = "pill-count tabular";
    hardCount.textContent = String(alerts.filter((alert) => alert.hard_to_find).length);
    hardBtn.append("Hard to find", hardCount);
    hardBtn.addEventListener("click", () => {
      state.hardToFindOnly = !state.hardToFindOnly;
      renderAll();
      trackEvent("filter_hard_to_find", {
        enabled: state.hardToFindOnly,
        result_count: getFilteredAlerts().length,
      });
    });
    els.taxonPills.replaceChildren(...taxonNodes, hardBtn);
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
      trackEvent("filter_region", {
        ontario_region: regionKey,
        result_count: getFilteredAlerts().length,
      });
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

function createHardToFindBadge(alert) {
  const badge = document.createElement("span");
  badge.className = "hard-badge";
  badge.textContent = HARD_TO_FIND_LABELS[alert.hard_to_find] ?? "Hard to find";
  badge.title = "Hard to find";
  return badge;
}

/** One line with the sighting's next good light. `refreshGoodLight` keeps its text current. */
function createLightLine(alert, className) {
  const line = document.createElement("span");
  line.className = `light-line tabular ${className}`;
  line.dataset.lightFor = alert.alert_id;
  line.textContent = goodLightLine(alert, Date.now());
  line.hidden = line.textContent === "";
  return line;
}

const FORECAST_STATUS_TEXT = {
  loading: "Checking the cloud forecast...",
  failed: "The cloud forecast didn't load, so these are sun times only.",
  ready: "",
};

/** The open briefing's forecast: `status` is a key above, `hours` is set once it is ready. */
let briefingForecast = { status: "loading", hours: null };

/** Ask for the forecast, and show it if the same briefing is still open when it arrives. */
async function requestBriefingForecast(alert) {
  if (!Number.isFinite(alert.lat) || !Number.isFinite(alert.lng)) return;
  const request = { status: "loading", hours: null };
  briefingForecast = request;
  try {
    request.hours = await loadForecast(alert.lat, alert.lng);
    request.status = "ready";
  } catch {
    request.status = "failed";
  }
  if (briefingForecast === request && els.dialog.open) renderBriefingLight(alert);
}

/** List the next four windows, with where to stand and, once it has loaded, the forecast. */
function renderBriefingLight(alert) {
  const { status, hours } = briefingForecast;
  const nowMs = Date.now();
  const windows = goodLightWindows(alert.lat, alert.lng, nowMs);
  els.briefingLight.hidden = windows.length === 0;
  els.briefingLightList.replaceChildren(
    ...windows.map((light) => {
      const { isNow, day, times } = describeWindow(light, alert.lng, nowMs);
      const side = compassName(light.bearing);
      const item = document.createElement("li");
      const when = document.createElement("strong");
      when.className = "light-window-when tabular";
      when.textContent = `${isNow ? "Now" : day.charAt(0).toUpperCase() + day.slice(1)}, ${times}`;
      const where = document.createElement("span");
      where.className = "light-window-where";
      where.textContent = `Sun in the ${side}. It's behind you if you stand ${side} of the animal.`;
      item.append(when);
      const outlook = hours ? lightOutlook(hours, light) : null;
      if (outlook) {
        const forecast = document.createElement("span");
        forecast.className = "light-forecast tabular";
        const label = document.createElement("strong");
        label.dataset.light = outlook.rating;
        label.textContent = outlook.label;
        forecast.append(label, `. ${outlook.detail}.`);
        item.append(forecast);
      }
      item.append(where);
      return item;
    }),
  );
  const statusText = FORECAST_STATUS_TEXT[status];
  if (els.briefingLightStatus.textContent !== statusText) {
    els.briefingLightStatus.textContent = statusText;
  }
}

/** Bring every light line up to date without redrawing the board. */
function refreshGoodLight() {
  if (!state.snapshot || document.visibilityState === "hidden") return;
  const nowMs = Date.now();
  const alerts = new Map((state.snapshot.alerts ?? []).map((alert) => [alert.alert_id, alert]));
  for (const line of document.querySelectorAll("[data-light-for]")) {
    const alert = alerts.get(line.dataset.lightFor);
    const text = alert ? goodLightLine(alert, nowMs) : "";
    if (text !== line.textContent) line.textContent = text;
  }
  if (els.dialog.open && lastOpenedAlert) renderBriefingLight(lastOpenedAlert);
  mapController.setSelectedAlert(state.selectedAlertId);
}

/** Pin every hard-to-find sighting above the board. Only the taxon and region filters narrow it. */
function renderHardToFindStrip() {
  if (!els.hardStrip || !els.hardList) return;
  const sightings = sortHardToFind(
    (state.snapshot?.alerts ?? []).filter(
      (alert) =>
        alert.hard_to_find &&
        (state.selectedTaxon === "ALL" || (alert.taxon_group ?? "birds") === state.selectedTaxon) &&
        (state.selectedRegion === "ALL" || alert.ontario_region === state.selectedRegion),
    ),
  );
  els.hardStrip.hidden = sightings.length === 0;
  els.hardList.replaceChildren(
    ...sightings.map((alert) => {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "hard-card";
      btn.dataset.selected = String(state.selectedAlertId === alert.alert_id);

      const name = document.createElement("strong");
      name.className = "hard-card-name";
      name.textContent = alert.common_name;
      const place = document.createElement("span");
      place.className = "hard-card-place";
      place.textContent = alert.hotspot_name;
      const odds = document.createElement("span");
      odds.className = "hard-card-odds tabular";
      const line =
        state.oddsFormat === "american"
          ? alert.implied_odds
          : formatProbabilityPct(alert.refind_probability);
      odds.textContent = `${line} · Seen ${formatRelativeAge(alert.last_seen_at)}`;

      btn.append(
        createHardToFindBadge(alert),
        name,
        place,
        odds,
        createLightLine(alert, "hard-card-light"),
      );
      btn.addEventListener("click", () =>
        selectAndOpenAlert(alert, { triggerSource: "hard_to_find_strip" }),
      );
      li.appendChild(btn);
      return li;
    }),
  );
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
  const openFromChart = (alert) => selectAndOpenAlert(alert, { scrollIntoView: true });

  renderTierBreakdownCard(els.vizTierBreakdown, regionScopedAlerts, {
    selectedTier: state.selectedTier,
    onSelectTier: (tier) => {
      state.selectedTier = tier;
      renderAll();
    },
  });

  renderOddsHistogram(els.vizOddsHistogram, regionScopedAlerts, {
    selectedBand: state.selectedBand,
    selectedTier: state.selectedTier,
    selectedAlertId: state.selectedAlertId,
    oddsFormat: state.oddsFormat,
    onSelectAlert: openFromChart,
    onSelectBand: (band) => {
      state.selectedBand = band;
      renderAll();
    },
  });

  renderCorridorMatrix(els.vizCorridorMatrix, allAlerts, regions, {
    selectedRegion: state.selectedRegion,
    selectedTaxon: state.selectedTaxon,
    onSelectRegion: (region) => {
      state.selectedRegion = region;
      renderAll();
      mapController.focusRegion(region);
    },
    onSelectCell: (region, taxon, isPressed) => {
      state.selectedRegion = isPressed ? "ALL" : region;
      state.selectedTaxon = isPressed ? "ALL" : taxon;
      renderAll();
      mapController.focusRegion(state.selectedRegion);
    },
  });

  renderDecayScatterPlot(els.vizDecayScatter, filteredAlerts, {
    generatedAt: state.snapshot?.generated_at ?? null,
    selectedAlertId: state.selectedAlertId,
    onSelectAlert: openFromChart,
  });

  renderFeaturedMoversStrip(els.featuredMoversStrip, filteredAlerts.length ? filteredAlerts : taxonAlerts, {
    oddsFormat: state.oddsFormat,
    selectedAlertId: state.selectedAlertId,
    onSelectAlert: openFromChart,
  });
}

function formatSourceLabel(alert) {
  const dataSource = alert.data_source ?? "ebird";
  if (dataSource === "ebird+inat") return "Dual-verified (eBird + iNat)";
  if (dataSource === "inaturalist") {
    const isResearchGrade = (alert.scoring_factors ?? []).some(
      (f) => f.label === "Research-grade ID",
    );
    return isResearchGrade ? "iNaturalist · Research grade" : "iNaturalist · Photo";
  }
  return "eBird";
}

function createPinIconSvg() {
  const svgNs = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNs, "svg");
  svg.setAttribute("viewBox", "0 0 16 16");
  svg.setAttribute("width", "16");
  svg.setAttribute("height", "16");
  svg.setAttribute("aria-hidden", "true");
  const path = document.createElementNS(svgNs, "path");
  path.setAttribute(
    "d",
    "M8 1.5a4.5 4.5 0 0 0-4.5 4.5c0 3.2 4.5 8.5 4.5 8.5s4.5-5.3 4.5-8.5A4.5 4.5 0 0 0 8 1.5Zm0 6a1.5 1.5 0 1 1 0-3 1.5 1.5 0 0 1 0 3Z",
  );
  path.setAttribute("fill", "currentColor");
  svg.appendChild(path);
  return svg;
}

function formatTrendDelta(alert) {
  if (alert.trend_direction === "rising" || alert.trend_direction === "fading") {
    const pct = Math.round(alert.probability_delta * 100);
    return `${pct > 0 ? "+" : ""}${pct}%`;
  }
  return TREND_LABELS[alert.trend_direction] ?? "Steady";
}

/** Build one ledger row: thumb, species, probability bar, trend sparkline, line button, map pin. */
function createAlertCard(alert, index = 0) {
  const li = document.createElement("li");
  li.className = "odds-list-item";

  const article = document.createElement("article");
  article.className = "odds-card";
  article.dataset.alertId = alert.alert_id;
  article.dataset.tier = alert.rarity_tier;
  article.dataset.hardToFind = String(Boolean(alert.hard_to_find));
  article.dataset.selected = String(state.selectedAlertId === alert.alert_id);

  const taxonGroup = alert.taxon_group ?? "birds";
  let thumb;
  if (typeof alert.photo_url === "string" && alert.photo_url.startsWith("https://")) {
    thumb = document.createElement("img");
    thumb.className = "card-thumb";
    thumb.src = alert.photo_url;
    thumb.alt = "";
    thumb.width = 44;
    thumb.height = 44;
    thumb.decoding = "async";
    thumb.referrerPolicy = "no-referrer";
    if (index >= 8) thumb.loading = "lazy";
    thumb.addEventListener("error", () => {
      thumb.replaceWith(Object.assign(document.createElement("span"), {
        className: "card-thumb card-thumb-fallback",
        textContent: (TAXON_LABELS[taxonGroup] ?? "W").charAt(0),
      }));
    });
  } else {
    thumb = document.createElement("span");
    thumb.className = "card-thumb card-thumb-fallback";
    thumb.setAttribute("aria-hidden", "true");
    thumb.textContent = (TAXON_LABELS[taxonGroup] ?? "W").charAt(0);
  }

  const speciesBlock = document.createElement("div");
  speciesBlock.className = "species-block";

  const nameRow = document.createElement("div");
  nameRow.className = "species-name-row";
  const title = document.createElement("h3");
  title.className = "species-name";
  title.textContent = alert.common_name;
  const sci = document.createElement("span");
  sci.className = "scientific-name";
  sci.textContent = alert.scientific_name || "";
  nameRow.append(title, sci);

  const metaLine = document.createElement("p");
  metaLine.className = "species-meta-line tabular";
  const dataSource = alert.data_source ?? "ebird";
  const parts = [];
  if (alert.hard_to_find) parts.push({ node: createHardToFindBadge(alert) });
  // "Notable" is the everyday tier, so it would only blur what the badge says.
  if (!alert.hard_to_find || alert.rarity_tier !== "notable") {
    parts.push({
      text: TIER_LABELS[alert.rarity_tier] ?? "Notable",
      className: "tier-text",
      tier: alert.rarity_tier,
    });
  }
  if (dataSource === "ebird+inat") parts.push({ text: "Dual-verified", className: "source-dual-text" });
  if (alert.is_threatened) parts.push({ text: "Threatened", className: "threatened-text" });
  if (alert.is_private_location) {
    parts.push({
      text: dataSource === "inaturalist" ? "Obscured" : "Private property",
      className: "privacy-text",
    });
  }
  parts.push(
    { text: TAXON_LABELS[taxonGroup] ?? "Birds" },
    { text: alert.hotspot_name },
    { text: alert.ontario_region },
    { text: `Seen ${formatRelativeAge(alert.last_seen_at)}` },
    { text: `${alert.confirmation_count} checklists` },
  );
  parts.forEach((part, idx) => {
    if (idx > 0) {
      const sep = document.createElement("span");
      sep.className = "meta-sep";
      sep.setAttribute("aria-hidden", "true");
      sep.textContent = "·";
      metaLine.appendChild(sep);
    }
    if (part.node) {
      metaLine.appendChild(part.node);
      return;
    }
    const span = document.createElement("span");
    if (part.className) span.className = part.className;
    if (part.tier) span.dataset.tier = part.tier;
    span.textContent = part.text;
    metaLine.appendChild(span);
  });
  metaLine.title = `${formatSourceLabel(alert)} · ${alert.hotspot_name} · ${alert.county_name ? `${alert.county_name} · ` : ""}${alert.ontario_region} · last seen ${formatTorontoTimestamp(alert.last_seen_at)}`;
  speciesBlock.append(nameRow, metaLine, createLightLine(alert, "species-light"));

  const probPct = Math.round(alert.refind_probability * 100);
  const probCell = document.createElement("div");
  probCell.className = "prob-cell";
  const track = document.createElement("div");
  track.className = "prob-track";
  track.setAttribute("aria-hidden", "true");
  const prior = document.createElement("span");
  prior.className = "prob-prior";
  const fill = document.createElement("div");
  fill.className = "prob-fill";
  fill.style.setProperty("--prob-pct", `${probPct}%`);
  track.append(fill, prior);
  const probValue = document.createElement("span");
  probValue.className = "prob-value tabular";
  probValue.textContent = `${probPct}%`;
  probCell.append(track, probValue);

  const trendCell = document.createElement("div");
  trendCell.className = "trend-cell";
  const trendText = document.createElement("span");
  trendText.className = "trend-text tabular";
  trendText.dataset.trend = alert.trend_direction;
  trendText.textContent = formatTrendDelta(alert);
  trendCell.append(buildCardSparklineSvg(alert.probability_history, alert.trend_direction), trendText);

  const oddsTile = document.createElement("button");
  oddsTile.type = "button";
  oddsTile.className = "odds-tile";
  oddsTile.setAttribute(
    "aria-label",
    `Open briefing for ${alert.common_name}, ${formatProbabilityPct(alert.refind_probability)} (${alert.implied_odds})`,
  );
  const primaryOdds = document.createElement("span");
  primaryOdds.className = "odds-primary tabular";
  const secondaryOdds = document.createElement("span");
  secondaryOdds.className = "odds-secondary tabular";
  if (state.oddsFormat === "american") {
    primaryOdds.textContent = alert.implied_odds;
    secondaryOdds.textContent = `${probPct}%`;
  } else {
    primaryOdds.textContent = `${probPct}%`;
    secondaryOdds.textContent = alert.implied_odds;
  }
  oddsTile.append(primaryOdds, secondaryOdds);
  oddsTile.addEventListener("click", () =>
    selectAndOpenAlert(alert, { triggerSource: "odds_tile" }),
  );

  const locateBtn = document.createElement("button");
  locateBtn.type = "button";
  locateBtn.className = "map-link-btn";
  locateBtn.appendChild(createPinIconSvg());
  locateBtn.setAttribute("aria-label", `Locate ${alert.common_name} on map`);
  locateBtn.title = "Pan to map";
  locateBtn.addEventListener("click", () => {
    state.selectedAlertId = alert.alert_id;
    renderAll();
    setMobileView("map");
    mapController.focusAlert(alert);
    trackEvent("locate_on_map", {
      species_name: alert.common_name,
      taxon_group: alert.taxon_group ?? "birds",
      ontario_region: alert.ontario_region,
    });
  });

  // Whole-row click is a pointer convenience; the line button stays the keyboard path.
  article.addEventListener("click", (event) => {
    if (event.target instanceof Element && event.target.closest("button")) return;
    selectAndOpenAlert(alert, { triggerSource: "board_row" });
  });

  article.append(thumb, speciesBlock, probCell, trendCell, oddsTile, locateBtn);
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
let lastOpenedAlert = null;

function openBriefingDialog(alert) {
  lastOpenedAlertId = alert.alert_id;
  lastOpenedAlert = alert;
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

  els.briefingTitle.textContent = alert.common_name;
  const taxonLabel = TAXON_LABELS[alert.taxon_group ?? "birds"] ?? "Wildlife";
  const sourceLabel = formatSourceLabel(alert);
  const hardLabel = alert.hard_to_find
    ? `Hard to find: ${HARD_TO_FIND_LABELS[alert.hard_to_find]} · `
    : "";
  els.briefingSubtitle.textContent = `${hardLabel}${taxonLabel} · ${sourceLabel} · ${alert.hotspot_name} · ${alert.ontario_region}`;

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
        alert.data_source === "ebird" ? "View eBird hotspot" : "View on iNaturalist";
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
    createMetric("Refind odds", `${formatProbabilityPct(alert.refind_probability)} (${alert.implied_odds})`),
    createMetric("Confirmations", `${alert.confirmation_count} / ${alert.observer_count} obs`),
    createMetric("Momentum", formatTrendLabel(alert)),
  );

  els.briefingHeadline.textContent = briefing.headline;
  els.briefingRationale.textContent = briefing.odds_rationale;
  els.briefingWeatherSummary.textContent =
    alert.weather?.summary ?? "Local weather telemetry unavailable";
  els.briefingWeatherNotes.textContent = briefing.weather_and_habitat_notes;
  els.briefingConsiderations.textContent = briefing.field_considerations;
  const provenance = briefing.is_fallback ? "Deterministic model summary" : "Structured analyst briefing";
  els.briefingMeta.textContent = `${provenance} · Generated ${formatTorontoTimestamp(briefing.generated_at)}`;

  els.dialog.removeAttribute("data-closing");
  if (!els.dialog.open) {
    els.dialog.showModal();
  }

  // Charts render after the drawer is laid out so they size to its real width.
  renderBriefingHistoryChart(els.briefingHistoryChart, alert);
  renderProbabilityWaterfall(els.briefingWaterfall, alert);
  renderWeatherTelemetryViz(els.briefingWeatherViz, alert.weather ?? null);
  requestBriefingForecast(alert);
  renderBriefingLight(alert);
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
    selectAndOpenAlert(match, { scrollIntoView: true, triggerSource: "map_pin" });
  },
});

els.viewBtnBoard?.addEventListener("click", () => {
  setMobileView("board");
  trackEvent("switch_mobile_view", { mobile_view: "board" });
});
els.viewBtnMap?.addEventListener("click", () => {
  setMobileView("map");
  trackEvent("switch_mobile_view", { mobile_view: "map" });
});

function renderAll() {
  const filtered = getFilteredAlerts();
  renderHeaderAndPills();
  renderHardToFindStrip();
  renderAnalyticsDeck(filtered);
  renderBoard(filtered);
}

let boardLoadedTracked = false;

function trackBoardLoaded(snapshot) {
  if (boardLoadedTracked || !snapshot) return;
  boardLoadedTracked = true;
  const alerts = snapshot.alerts ?? [];
  let ebirdCount = 0;
  let inatCount = 0;
  for (const alert of alerts) {
    if (alert.data_source === "inaturalist") inatCount += 1;
    else ebirdCount += 1;
  }
  const genMs = Date.parse(snapshot.generated_at ?? "");
  const ageMinutes = Number.isFinite(genMs)
    ? Math.max(0, Math.round((Date.now() - genMs) / 60_000))
    : undefined;
  trackEvent("board_loaded", {
    active_alerts: alerts.length,
    ebird_count: ebirdCount,
    inat_count: inatCount,
    snapshot_age_minutes: ageMinutes,
    view_mode: window.innerWidth <= 920 ? "mobile" : "desktop",
  });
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
    trackBoardLoaded(state.snapshot);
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
  trackEvent("toggle_odds_format", { odds_format: "pct" });
});

els.americanBtn.addEventListener("click", () => {
  state.oddsFormat = "american";
  els.pctBtn.setAttribute("aria-pressed", "false");
  els.americanBtn.setAttribute("aria-pressed", "true");
  renderAll();
  trackEvent("toggle_odds_format", { odds_format: "american" });
});

els.toggleAnalyticsBtn?.addEventListener("click", () => {
  state.analyticsExpanded = !state.analyticsExpanded;
  els.toggleAnalyticsBtn.setAttribute("aria-expanded", String(state.analyticsExpanded));
  els.toggleAnalyticsBtn.textContent = state.analyticsExpanded
    ? "Hide telemetry"
    : "Show telemetry";
  if (els.analyticsBody) {
    els.analyticsBody.hidden = !state.analyticsExpanded;
  }
  trackEvent("toggle_analytics_deck", { expanded: state.analyticsExpanded });
});

els.resetFiltersBtn?.addEventListener("click", () => {
  const previousTaxon = state.selectedTaxon;
  const previousRegion = state.selectedRegion;
  const hadSearch = Boolean(state.searchQuery.trim());
  state.selectedTaxon = "ALL";
  state.selectedRegion = "ALL";
  state.selectedTier = "ALL";
  state.selectedBand = "ALL";
  state.hardToFindOnly = false;
  state.searchQuery = "";
  if (els.searchInput) els.searchInput.value = "";
  renderAll();
  mapController.focusRegion("ALL");
  trackEvent("reset_filters", {
    previous_taxon: previousTaxon,
    previous_region: previousRegion,
    had_search: hadSearch,
  });
});

const trackSearch = createDebouncedTracker("search_alerts", 600);

els.searchInput.addEventListener("input", (event) => {
  state.searchQuery = event.target.value;
  renderAll();
  const trimmed = state.searchQuery.trim();
  if (trimmed.length >= 2) {
    trackSearch(() => ({
      search_term: trimmed.toLowerCase(),
      result_count: getFilteredAlerts().length,
    }));
  }
});

els.sortSelect.addEventListener("change", (event) => {
  state.sortBy = event.target.value;
  renderBoard();
  trackEvent("sort_alerts", { sort_by: state.sortBy });
});

els.briefingSourceLink?.addEventListener("click", () => {
  if (!lastOpenedAlert) return;
  let linkDomain = "";
  try {
    linkDomain = new URL(els.briefingSourceLink.href).hostname;
  } catch {
    linkDomain = "";
  }
  trackEvent("outbound_observation_click", {
    data_source: lastOpenedAlert.data_source ?? "ebird",
    species_name: lastOpenedAlert.common_name,
    taxon_group: lastOpenedAlert.taxon_group ?? "birds",
    ontario_region: lastOpenedAlert.ontario_region,
    link_domain: linkDomain,
  });
});

els.dialog.addEventListener("close", () => {
  els.dialog.removeAttribute("data-closing");
  els.dialog.returnValue = "";
  if (lastOpenedAlertId) {
    const targetBtn = els.oddsList.querySelector(
      `[data-alert-id="${CSS.escape(lastOpenedAlertId)}"] .odds-tile`,
    );
    if (targetBtn instanceof HTMLElement) {
      targetBtn.focus({ preventScroll: true });
    }
  }
  lastOpenedAlertId = null;
});

// Analytics SVGs are drawn at true pixel width, so redraw them when the deck resizes.
let lastAnalyticsWidth = 0;
let analyticsResizeFrame = 0;
if ("ResizeObserver" in window && els.analyticsBody) {
  new ResizeObserver((entries) => {
    const width = Math.round(entries[0]?.contentRect.width ?? 0);
    if (Math.abs(width - lastAnalyticsWidth) < 8) return;
    lastAnalyticsWidth = width;
    if (!state.snapshot || width === 0) return;
    cancelAnimationFrame(analyticsResizeFrame);
    analyticsResizeFrame = requestAnimationFrame(() => renderAnalyticsDeck(getFilteredAlerts()));
  }).observe(els.analyticsBody);
}

setInterval(refreshGoodLight, 60_000);
document.addEventListener("visibilitychange", refreshGoodLight);

initAnalytics();
installDialogHandlers();
loadBoard();
