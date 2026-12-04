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

const state = {
  snapshot: null,
  selectedRegion: "ALL",
  searchQuery: "",
  sortBy: "odds",
  oddsFormat: "pct",
  selectedAlertId: null,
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
  searchInput: document.getElementById("alert-search"),
  sortSelect: document.getElementById("alert-sort"),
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
  briefingKicker: document.getElementById("briefing-kicker"),
  briefingTitle: document.getElementById("briefing-title"),
  briefingSubtitle: document.getElementById("briefing-subtitle"),
  briefingMetrics: document.getElementById("briefing-metrics"),
  briefingHeadline: document.getElementById("briefing-headline"),
  briefingRationale: document.getElementById("briefing-rationale"),
  briefingWeatherSummary: document.getElementById("briefing-weather-summary"),
  briefingWeatherNotes: document.getElementById("briefing-weather-notes"),
  briefingConsiderations: document.getElementById("briefing-considerations"),
  briefingMeta: document.getElementById("briefing-meta"),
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

function buildSparklineSvg(history) {
  const svgNs = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNs, "svg");
  svg.setAttribute("viewBox", "0 0 88 24");
  svg.setAttribute("class", "sparkline-svg");
  svg.setAttribute("aria-hidden", "true");

  const points =
    Array.isArray(history) && history.length > 0
      ? history
      : [{ refind_probability: 0.5 }];

  const coords = points.map((pt, index) => {
    const x =
      points.length === 1 ? 44 : Math.round((index / (points.length - 1)) * 82) + 3;
    const clamped = Math.min(1, Math.max(0, Number(pt.refind_probability ?? 0.5)));
    const y = Math.round((1 - clamped) * 18) + 3;
    return `${x},${y}`;
  });

  const polyline = document.createElementNS(svgNs, "polyline");
  polyline.setAttribute("fill", "none");
  polyline.setAttribute("stroke", "#38bdf8");
  polyline.setAttribute("stroke-width", "2");
  polyline.setAttribute("stroke-linecap", "round");
  polyline.setAttribute("stroke-linejoin", "round");
  polyline.setAttribute("points", coords.length === 1 ? `4,${coords[0].split(",")[1]} 84,${coords[0].split(",")[1]}` : coords.join(" "));
  svg.appendChild(polyline);

  const lastPair = coords[coords.length - 1].split(",");
  const dot = document.createElementNS(svgNs, "circle");
  dot.setAttribute("cx", lastPair[0]);
  dot.setAttribute("cy", lastPair[1]);
  dot.setAttribute("r", "2.6");
  dot.setAttribute("fill", "#34d399");
  svg.appendChild(dot);

  return svg;
}

function getFilteredAlerts() {
  const alerts = state.snapshot?.alerts ?? [];
  const query = state.searchQuery.trim().toLowerCase();

  const filtered = alerts.filter((alert) => {
    if (state.selectedRegion !== "ALL" && alert.ontario_region !== state.selectedRegion) {
      return false;
    }
    if (!query) return true;
    const haystack = [
      alert.common_name,
      alert.scientific_name,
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

  const counts = new Map();
  for (const region of regions) counts.set(region, 0);
  for (const alert of alerts) {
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

  pillNodes.push(makePill("ALL", "All Ontario", alerts.length));
  for (const region of regions) {
    pillNodes.push(makePill(region, region, counts.get(region) ?? 0));
  }
  els.regionPills.replaceChildren(...pillNodes);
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

function createAlertCard(alert) {
  const li = document.createElement("li");
  li.className = "odds-card";
  li.dataset.alertId = alert.alert_id;
  li.dataset.selected = String(state.selectedAlertId === alert.alert_id);

  const top = document.createElement("div");
  top.className = "card-top";

  const speciesBlock = document.createElement("div");
  speciesBlock.className = "species-block";

  const badgeRow = document.createElement("div");
  badgeRow.className = "badge-row";

  const tierBadge = document.createElement("span");
  tierBadge.className = "tier-badge";
  tierBadge.dataset.tier = alert.rarity_tier;
  tierBadge.textContent = TIER_LABELS[alert.rarity_tier] ?? "● NOTABLE";
  badgeRow.appendChild(tierBadge);

  const trendBadge = document.createElement("span");
  trendBadge.className = "trend-badge tabular";
  trendBadge.dataset.trend = alert.trend_direction;
  trendBadge.textContent = formatTrendLabel(alert);
  badgeRow.appendChild(trendBadge);

  if (alert.is_private_location) {
    const privBadge = document.createElement("span");
    privBadge.className = "privacy-badge";
    privBadge.textContent = "Approximate Location · Private Property";
    badgeRow.appendChild(privBadge);
  }

  const title = document.createElement("h3");
  title.className = "species-name";
  title.textContent = alert.common_name;

  const sci = document.createElement("p");
  sci.className = "scientific-name";
  sci.textContent = alert.scientific_name || "Ontario notable species";

  speciesBlock.append(badgeRow, title, sci);

  const oddsBox = document.createElement("div");
  oddsBox.className = "odds-box";

  const primaryOdds = document.createElement("div");
  primaryOdds.className = "odds-primary tabular";
  const secondaryOdds = document.createElement("div");
  secondaryOdds.className = "odds-secondary tabular";

  if (state.oddsFormat === "american") {
    primaryOdds.textContent = alert.implied_odds;
    secondaryOdds.textContent = `${formatProbabilityPct(alert.refind_probability)} refind`;
  } else {
    primaryOdds.textContent = formatProbabilityPct(alert.refind_probability);
    secondaryOdds.textContent = `Line ${alert.implied_odds}`;
  }
  oddsBox.append(primaryOdds, secondaryOdds);
  top.append(speciesBlock, oddsBox);

  const meter = document.createElement("div");
  meter.className = "prob-meter";

  const track = document.createElement("div");
  track.className = "prob-track";
  const fill = document.createElement("div");
  fill.className = "prob-fill";
  fill.style.setProperty("--prob-pct", `${Math.round(alert.refind_probability * 100)}%`);
  track.appendChild(fill);
  meter.append(track, buildSparklineSvg(alert.probability_history));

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
    renderBoard();
    setMobileView("map");
    mapController.focusAlert(alert);
  });

  const briefingBtn = document.createElement("button");
  briefingBtn.type = "button";
  briefingBtn.className = "action-btn action-btn-primary";
  briefingBtn.textContent = `Desk Briefing`;
  briefingBtn.setAttribute("aria-label", `Desk Briefing for ${alert.common_name}`);
  briefingBtn.addEventListener("click", () => {
    state.selectedAlertId = alert.alert_id;
    renderBoard();
    mapController.setSelectedAlert(alert.alert_id);
    openBriefingDialog(alert);
  });

  actions.append(locateBtn, briefingBtn);

  li.append(top, meter, loc, meta, factorsRow, actions);
  return li;
}

function renderBoard() {
  const filtered = getFilteredAlerts();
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
        : "Try clearing your search query or selecting All Ontario.";
    els.oddsList.replaceChildren();
    return;
  }

  els.emptyState.hidden = true;
  els.oddsList.replaceChildren(...filtered.map(createAlertCard));
}

function openBriefingDialog(alert) {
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
  els.briefingSubtitle.textContent = `${alert.hotspot_name} · ${alert.ontario_region}`;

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

  els.briefingHeadline.textContent = briefing.headline;
  els.briefingRationale.textContent = briefing.odds_rationale;
  els.briefingWeatherSummary.textContent =
    alert.weather?.summary ?? "Local weather telemetry unavailable";
  els.briefingWeatherNotes.textContent = briefing.weather_and_habitat_notes;
  els.briefingConsiderations.textContent = briefing.field_considerations;
  els.briefingMeta.textContent = `Generated ${formatTorontoTimestamp(briefing.generated_at)}`;

  if (!els.dialog.open) {
    els.dialog.showModal();
  }
}

function installDialogFallback() {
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
      els.dialog.close();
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
    state.selectedAlertId = alertId;
    renderBoard();
    const card = els.oddsList.querySelector(`[data-alert-id="${CSS.escape(alertId)}"]`);
    card?.scrollIntoView({ block: "nearest" });
    openBriefingDialog(match);
  },
});

els.viewBtnBoard?.addEventListener("click", () => setMobileView("board"));
els.viewBtnMap?.addEventListener("click", () => setMobileView("map"));

function renderAll() {
  renderHeaderAndPills();
  renderBoard();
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
  renderBoard();
});

els.americanBtn.addEventListener("click", () => {
  state.oddsFormat = "american";
  els.pctBtn.setAttribute("aria-pressed", "false");
  els.americanBtn.setAttribute("aria-pressed", "true");
  renderBoard();
});

els.searchInput.addEventListener("input", (event) => {
  state.searchQuery = event.target.value;
  renderBoard();
});

els.sortSelect.addEventListener("change", (event) => {
  state.sortBy = event.target.value;
  renderBoard();
});

els.dialog.addEventListener("close", () => {
  els.dialog.returnValue = "";
});

installDialogFallback();
loadBoard();
