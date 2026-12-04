const SVG_NS = "http://www.w3.org/2000/svg";
const BASE_PRIOR_PROB = 0.45;

const TIER_META = {
  mega: { label: "Mega", icon: "★", color: "#e06377" },
  irruptive: { label: "Irruptive", icon: "◆", color: "#d9ae5f" },
  notable: { label: "Notable", icon: "●", color: "#a996d4" },
};

const TREND_COLORS = {
  rising: "#4ec994",
  fading: "#de736b",
  new: "#d4af64",
  steady: "#a996d4",
};

export const ODDS_BANDS = [
  { id: "underdog", label: "<35%", oddsLabel: "+186+", min: 0, max: 0.35 },
  { id: "lean", label: "35–49%", oddsLabel: "+104–185", min: 0.35, max: 0.5 },
  { id: "coinflip", label: "50–64%", oddsLabel: "-100–185", min: 0.5, max: 0.65 },
  { id: "favorite", label: "65–79%", oddsLabel: "-186–380", min: 0.65, max: 0.8 },
  { id: "lock", label: "80%+", oddsLabel: "-400+", min: 0.8, max: 1.01 },
];

export function matchesOddsBand(probability, bandId) {
  if (!bandId || bandId === "ALL") return true;
  const band = ODDS_BANDS.find((item) => item.id === bandId);
  if (!band) return true;
  return probability >= band.min && probability < band.max;
}

const COMPASS_ANGLES = {
  N: 0,
  NE: 45,
  E: 90,
  SE: 135,
  S: 180,
  SW: 225,
  W: 270,
  NW: 315,
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [key, value] of Object.entries(attrs)) {
    node.setAttribute(key, String(value));
  }
  return node;
}

function formatPct(prob) {
  return `${Math.round(Number(prob ?? 0) * 100)}%`;
}

function formatSignedPct(delta) {
  const pct = Math.round(Number(delta ?? 0) * 100);
  if (pct > 0) return `+${pct}%`;
  return `${pct}%`;
}

function parseMs(iso) {
  if (!iso) return NaN;
  return Date.parse(iso);
}

const shortTimeFmt = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/Toronto",
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

function formatShortEt(iso) {
  const ms = parseMs(iso);
  if (Number.isNaN(ms)) return "—";
  return shortTimeFmt.format(new Date(ms));
}

function createPanelHeader(titleText, subtitleText) {
  const header = el("div", "viz-panel-head");
  const title = el("h3", "viz-panel-title", titleText);
  header.appendChild(title);
  if (subtitleText) {
    header.appendChild(el("span", "viz-panel-meta tabular", subtitleText));
  }
  return header;
}

/**
 * Render up to 4 featured marquee lines across active Ontario alerts.
 */
export function renderFeaturedMoversStrip(
  container,
  alerts,
  { oddsFormat = "pct", selectedAlertId = null, onSelectAlert } = {},
) {
  if (!container) return;
  const list = Array.isArray(alerts) ? alerts : [];
  if (list.length === 0) {
    container.replaceChildren();
    container.hidden = true;
    return;
  }

  container.hidden = false;
  const picked = [];
  const usedIds = new Set();

  const tryPick = (tag, candidates, comparator) => {
    const sorted = [...candidates]
      .filter((a) => !usedIds.has(a.alert_id))
      .sort(comparator);
    if (sorted.length > 0) {
      usedIds.add(sorted[0].alert_id);
      picked.push({ tag, alert: sorted[0] });
    }
  };

  tryPick(
    "TOP LOCK",
    list,
    (a, b) => b.refind_probability - a.refind_probability || b.confirmation_count - a.confirmation_count,
  );
  tryPick(
    "BIGGEST MOVER",
    list.filter((a) => a.probability_delta > 0 || a.trend_direction === "new"),
    (a, b) =>
      b.probability_delta - a.probability_delta ||
      (b.trend_direction === "new" ? 1 : 0) - (a.trend_direction === "new" ? 1 : 0) ||
      b.refind_probability - a.refind_probability,
  );
  tryPick(
    "FEATURED RARITY",
    list.filter((a) => a.rarity_tier === "mega" || a.rarity_tier === "irruptive"),
    (a, b) =>
      (b.rarity_tier === "mega" ? 2 : 1) - (a.rarity_tier === "mega" ? 2 : 1) ||
      b.refind_probability - a.refind_probability,
  );
  tryPick(
    "MOST CONFIRMED",
    list,
    (a, b) => b.confirmation_count - a.confirmation_count || b.observer_count - a.observer_count,
  );

  // Fill remaining slots up to 4 if some categories overlapped or were empty
  if (picked.length < Math.min(4, list.length)) {
    for (const alert of list) {
      if (picked.length >= 4) break;
      if (!usedIds.has(alert.alert_id)) {
        usedIds.add(alert.alert_id);
        picked.push({ tag: "ACTIVE LINE", alert });
      }
    }
  }

  const cards = picked.map(({ tag, alert }) => {
    const btn = el("button", "mover-chip");
    btn.type = "button";
    btn.dataset.tier = alert.rarity_tier;
    btn.dataset.selected = String(selectedAlertId === alert.alert_id);
    btn.setAttribute(
      "aria-label",
      `${tag}: ${alert.common_name} at ${alert.hotspot_name}, ${formatPct(alert.refind_probability)} (${alert.implied_odds})`,
    );

    const topRow = el("div", "mover-chip-top");
    topRow.appendChild(el("span", "mover-tag", tag));

    const tierInfo = TIER_META[alert.rarity_tier] ?? TIER_META.notable;
    const tierBadge = el("span", "mover-tier", `${tierInfo.icon} ${tierInfo.label}`);
    tierBadge.dataset.tier = alert.rarity_tier;
    topRow.appendChild(tierBadge);

    const body = el("div", "mover-chip-body");
    const info = el("div", "mover-info");
    info.appendChild(el("div", "mover-species", alert.common_name));
    info.appendChild(el("div", "mover-hotspot", alert.hotspot_name));

    const oddsPill = el("div", "mover-odds-pill tabular");
    const mainVal = oddsFormat === "american" ? alert.implied_odds : formatPct(alert.refind_probability);
    oddsPill.appendChild(el("span", "mover-odds-main", mainVal));
    const subText =
      alert.trend_direction === "rising" || alert.trend_direction === "fading"
        ? formatSignedPct(alert.probability_delta)
        : alert.trend_direction === "new"
          ? "NEW"
          : oddsFormat === "american"
            ? formatPct(alert.refind_probability)
            : alert.implied_odds;
    oddsPill.appendChild(el("span", "mover-odds-sub", subText));

    body.append(info, oddsPill);
    btn.append(topRow, body);
    btn.addEventListener("click", () => {
      if (onSelectAlert) onSelectAlert(alert);
    });
    return btn;
  });

  container.replaceChildren(...cards);
}

/**
 * Render Ontario market KPIs, stacked rarity bar, and interactive tier chips.
 */
export function renderTierBreakdownCard(
  container,
  alerts,
  { selectedTier = "ALL", onSelectTier } = {},
) {
  if (!container) return;
  const list = Array.isArray(alerts) ? alerts : [];
  const total = list.length;
  const counts = { mega: 0, irruptive: 0, notable: 0 };
  let totalChecklists = 0;
  let totalObservers = 0;
  let probSum = 0;

  for (const a of list) {
    if (counts[a.rarity_tier] !== undefined) counts[a.rarity_tier] += 1;
    else counts.notable += 1;
    totalChecklists += Number(a.confirmation_count ?? 0);
    totalObservers += Number(a.observer_count ?? 0);
    probSum += Number(a.refind_probability ?? 0);
  }

  const meanProb = total > 0 ? probSum / total : 0;

  const head = createPanelHeader("Market Pulse & Tiers", `${total} active`);

  const kpiGrid = el("div", "kpi-strip");
  const makeKpi = (label, value) => {
    const box = el("div", "kpi-cell");
    box.append(el("span", "kpi-label", label), el("strong", "kpi-value tabular", value));
    return box;
  };
  kpiGrid.append(
    makeKpi("Active Lines", String(total)),
    makeKpi("Checklists", String(totalChecklists)),
    makeKpi("Observers", String(totalObservers)),
    makeKpi("Avg Refind", formatPct(meanProb)),
  );

  // Proportional stacked bar
  const barTrack = el("div", "tier-stack-bar");
  barTrack.setAttribute("aria-hidden", "true");
  for (const key of ["mega", "irruptive", "notable"]) {
    const pct = total > 0 ? (counts[key] / total) * 100 : 0;
    if (pct > 0) {
      const seg = el("span", "tier-segment");
      seg.dataset.tier = key;
      seg.style.inlineSize = `${pct.toFixed(2)}%`;
      barTrack.appendChild(seg);
    }
  }

  // Semantic <dl> breakdown paired with the stacked bar for AT accessibility
  const dl = el("dl", "tier-summary-dl visually-hidden");
  for (const key of ["mega", "irruptive", "notable"]) {
    const pct = total > 0 ? Math.round((counts[key] / total) * 100) : 0;
    dl.append(
      el("dt", "", TIER_META[key].label),
      el("dd", "", `${counts[key]} alerts (${pct}%)`),
    );
  }

  // Interactive tier filter buttons
  const chipRow = el("div", "tier-filter-row");
  chipRow.setAttribute("role", "group");
  chipRow.setAttribute("aria-label", "Filter by rarity tier");

  const options = [
    { key: "ALL", label: "All Tiers", count: total },
    { key: "mega", label: "★ Mega", count: counts.mega },
    { key: "irruptive", label: "◆ Irruptive", count: counts.irruptive },
    { key: "notable", label: "● Notable", count: counts.notable },
  ];

  for (const opt of options) {
    const btn = el("button", "viz-filter-chip");
    btn.type = "button";
    btn.dataset.tier = opt.key;
    btn.setAttribute("aria-pressed", String(selectedTier === opt.key));
    btn.append(el("span", "", opt.label), el("span", "chip-count tabular", String(opt.count)));
    btn.addEventListener("click", () => {
      if (onSelectTier) onSelectTier(selectedTier === opt.key && opt.key !== "ALL" ? "ALL" : opt.key);
    });
    chipRow.appendChild(btn);
  }

  container.replaceChildren(head, kpiGrid, barTrack, dl, chipRow);
}

/**
 * Render 5-band Refind Odds Histogram with interactive probability-band filtering.
 */
export function renderOddsHistogram(
  container,
  alerts,
  { selectedBand = "ALL", onSelectBand } = {},
) {
  if (!container) return;
  const list = Array.isArray(alerts) ? alerts : [];
  const counts = ODDS_BANDS.map((band) => ({
    band,
    count: list.filter((a) => a.refind_probability >= band.min && a.refind_probability < band.max)
      .length,
  }));
  const maxCount = Math.max(1, ...counts.map((c) => c.count));

  const head = createPanelHeader(
    "Odds Distribution",
    selectedBand === "ALL" ? "Click band to filter" : "Filtered",
  );

  const svgWidth = 340;
  const svgHeight = 114;
  const padLeft = 8;
  const padRight = 8;
  const padTop = 20;
  const padBottom = 22;
  const plotHeight = svgHeight - padTop - padBottom;
  const slotWidth = (svgWidth - padLeft - padRight) / counts.length;
  const barWidth = Math.min(38, slotWidth * 0.62);

  const svg = svgEl("svg", {
    viewBox: `0 0 ${svgWidth} ${svgHeight}`,
    class: "viz-svg histogram-svg",
    role: "img",
  });
  const summaryParts = counts.map((c) => `${c.band.label}: ${c.count}`).join(", ");
  svg.appendChild(svgEl("title", {})).textContent = `Refind odds distribution: ${summaryParts}`;

  const defs = svgEl("defs");
  const grad = svgEl("linearGradient", { id: "hrb-bar-grad", x1: "0", y1: "0", x2: "0", y2: "1" });
  grad.append(
    svgEl("stop", { offset: "0%", "stop-color": "#d4af64" }),
    svgEl("stop", { offset: "100%", "stop-color": "#5c2854" }),
  );
  const activeGrad = svgEl("linearGradient", {
    id: "hrb-bar-active",
    x1: "0",
    y1: "0",
    x2: "0",
    y2: "1",
  });
  activeGrad.append(
    svgEl("stop", { offset: "0%", "stop-color": "#e6c98a" }),
    svgEl("stop", { offset: "100%", "stop-color": "#b89146" }),
  );
  defs.append(grad, activeGrad);
  svg.appendChild(defs);

  // Baseline
  svg.appendChild(
    svgEl("line", {
      x1: padLeft,
      y1: svgHeight - padBottom,
      x2: svgWidth - padRight,
      y2: svgHeight - padBottom,
      stroke: "#282434",
      "stroke-width": 1,
    }),
  );

  counts.forEach(({ band, count }, idx) => {
    const centerX = padLeft + slotWidth * (idx + 0.5);
    const barX = centerX - barWidth / 2;
    const rawHeight = count > 0 ? Math.max(6, (count / maxCount) * plotHeight) : 2;
    const barY = svgHeight - padBottom - rawHeight;
    const isActive = selectedBand === band.id;
    const isDimmed = selectedBand !== "ALL" && !isActive;

    const rect = svgEl("rect", {
      x: barX.toFixed(1),
      y: barY.toFixed(1),
      width: barWidth.toFixed(1),
      height: rawHeight.toFixed(1),
      rx: 4,
      fill: count === 0 ? "#1e1c28" : isActive ? "url(#hrb-bar-active)" : "url(#hrb-bar-grad)",
      opacity: isDimmed ? "0.42" : "1",
      stroke: isActive ? "#e6c98a" : "none",
      "stroke-width": isActive ? "1.5" : "0",
    });
    svg.appendChild(rect);

    const countLabel = svgEl("text", {
      x: centerX.toFixed(1),
      y: Math.max(12, barY - 5).toFixed(1),
      "text-anchor": "middle",
      fill: isActive ? "#e6c98a" : "#c7c1d1",
      "font-size": "10.5",
      "font-weight": "700",
    });
    countLabel.textContent = String(count);
    svg.appendChild(countLabel);

    const axisLabel = svgEl("text", {
      x: centerX.toFixed(1),
      y: svgHeight - 6,
      "text-anchor": "middle",
      fill: isActive ? "#e6c98a" : "#968fa3",
      "font-size": "10",
      "font-weight": isActive ? "700" : "500",
    });
    axisLabel.textContent = band.label;
    svg.appendChild(axisLabel);
  });

  const bandBtns = el("div", "band-filter-row");
  bandBtns.setAttribute("role", "group");
  bandBtns.setAttribute("aria-label", "Filter by probability band");

  for (const { band, count } of counts) {
    const btn = el("button", "band-chip tabular");
    btn.type = "button";
    const pressed = selectedBand === band.id;
    btn.setAttribute("aria-pressed", String(pressed));
    btn.textContent = `${band.label} (${count})`;
    btn.addEventListener("click", () => {
      if (onSelectBand) onSelectBand(pressed ? "ALL" : band.id);
    });
    bandBtns.appendChild(btn);
  }

  container.replaceChildren(head, svg, bandBtns);
}

/**
 * Render Ontario Corridor Density & Mean Refind Matrix.
 */
export function renderCorridorMatrix(
  container,
  allAlerts,
  regions,
  { selectedRegion = "ALL", onSelectRegion } = {},
) {
  if (!container) return;
  const list = Array.isArray(allAlerts) ? allAlerts : [];
  const regionList = Array.isArray(regions) ? regions : [];

  const stats = regionList.map((region) => {
    const matching = list.filter((a) => a.ontario_region === region);
    const meanProb =
      matching.length > 0
        ? matching.reduce((acc, item) => acc + Number(item.refind_probability ?? 0), 0) /
          matching.length
        : 0;
    return {
      region,
      count: matching.length,
      meanProb,
    };
  });

  stats.sort((a, b) => b.count - a.count || b.meanProb - a.meanProb);
  const maxCount = Math.max(1, ...stats.map((s) => s.count));

  const head = createPanelHeader("Corridor Activity", `${regionList.length} corridors`);
  const matrixList = el("div", "corridor-matrix-list");
  matrixList.setAttribute("role", "group");
  matrixList.setAttribute("aria-label", "Filter by Ontario corridor density");

  for (const row of stats) {
    const btn = el("button", "corridor-row");
    btn.type = "button";
    const isActive = selectedRegion === row.region;
    btn.setAttribute("aria-pressed", String(isActive));

    const labelRow = el("div", "corridor-row-top");
    labelRow.append(
      el("span", "corridor-name", row.region),
      el(
        "span",
        "corridor-stat tabular",
        row.count > 0 ? `${row.count} · ${formatPct(row.meanProb)} avg` : "0",
      ),
    );

    const track = el("div", "corridor-bar-track");
    track.setAttribute("aria-hidden", "true");
    const fill = el("div", "corridor-bar-fill");
    fill.style.inlineSize = `${row.count > 0 ? Math.max(5, (row.count / maxCount) * 100) : 0}%`;
    track.appendChild(fill);

    btn.append(labelRow, track);
    btn.addEventListener("click", () => {
      if (onSelectRegion) onSelectRegion(isActive ? "ALL" : row.region);
    });
    matrixList.appendChild(btn);
  }

  container.replaceChildren(head, matrixList);
}

/**
 * Render Recency vs. Refind Probability Scatter Plot with deterministic decay baseline.
 */
export function renderDecayScatterPlot(
  container,
  alerts,
  { generatedAt = null, selectedAlertId = null, onSelectAlert } = {},
) {
  if (!container) return;
  const list = Array.isArray(alerts) ? alerts : [];
  const refMs = !Number.isNaN(parseMs(generatedAt)) ? parseMs(generatedAt) : Date.now();

  const head = createPanelHeader("Recency vs. Refind Model", "0–72h window");

  const svgWidth = 360;
  const svgHeight = 160;
  const padLeft = 32;
  const padRight = 12;
  const padTop = 12;
  const padBottom = 24;
  const plotW = svgWidth - padLeft - padRight;
  const plotH = svgHeight - padTop - padBottom;

  const xForHours = (hours) => padLeft + (Math.min(72, Math.max(0, hours)) / 72) * plotW;
  const yForProb = (prob) => padTop + (1 - Math.min(1, Math.max(0, prob))) * plotH;

  const svg = svgEl("svg", {
    viewBox: `0 0 ${svgWidth} ${svgHeight}`,
    class: "viz-svg scatter-svg",
    role: "img",
  });
  svg.appendChild(svgEl("title", {})).textContent =
    `Scatter plot of ${list.length} active Ontario alerts comparing hours since last seen against refind probability`;

  // Horizontal probability gridlines
  for (const pct of [0.25, 0.5, 0.75]) {
    const y = yForProb(pct);
    svg.appendChild(
      svgEl("line", {
        x1: padLeft,
        y1: y.toFixed(1),
        x2: svgWidth - padRight,
        y2: y.toFixed(1),
        stroke: "#221f2d",
        "stroke-width": 1,
      }),
    );
    const lbl = svgEl("text", {
      x: padLeft - 5,
      y: (y + 3).toFixed(1),
      "text-anchor": "end",
      fill: "#968fa3",
      "font-size": "9.5",
    });
    lbl.textContent = `${Math.round(pct * 100)}%`;
    svg.appendChild(lbl);
  }

  // Vertical hour axis ticks (0h, 2h, 6h, 18h, 36h, 72h)
  for (const hr of [0, 6, 18, 36, 72]) {
    const x = xForHours(hr);
    svg.appendChild(
      svgEl("line", {
        x1: x.toFixed(1),
        y1: padTop,
        x2: x.toFixed(1),
        y2: svgHeight - padBottom,
        stroke: "#1c1a25",
        "stroke-width": 1,
      }),
    );
    const lbl = svgEl("text", {
      x: x.toFixed(1),
      y: svgHeight - 7,
      "text-anchor": hr === 72 ? "end" : hr === 0 ? "start" : "middle",
      fill: "#968fa3",
      "font-size": "9.5",
    });
    lbl.textContent = `${hr}h`;
    svg.appendChild(lbl);
  }

  // Deterministic recency baseline curve (0.45 prior + recency step)
  const decaySteps = [
    [0, 0.75],
    [2, 0.75],
    [2, 0.67],
    [6, 0.67],
    [6, 0.57],
    [18, 0.57],
    [18, 0.47],
    [36, 0.47],
    [36, 0.33],
    [72, 0.33],
  ];
  svg.appendChild(
    svgEl("polyline", {
      fill: "none",
      stroke: "#5a526c",
      "stroke-width": "1.5",
      "stroke-dasharray": "4 3",
      points: decaySteps
        .map(([h, p]) => `${xForHours(h).toFixed(1)},${yForProb(p).toFixed(1)}`)
        .join(" "),
    }),
  );

  // Prioritize mega, irruptive, selected, and top confirmations up to 120 points
  const prioritized = [...list]
    .sort((a, b) => {
      const aSel = a.alert_id === selectedAlertId ? 10 : 0;
      const bSel = b.alert_id === selectedAlertId ? 10 : 0;
      const aTier = a.rarity_tier === "mega" ? 3 : a.rarity_tier === "irruptive" ? 2 : 0;
      const bTier = b.rarity_tier === "mega" ? 3 : b.rarity_tier === "irruptive" ? 2 : 0;
      return bSel + bTier - (aSel + aTier) || b.confirmation_count - a.confirmation_count;
    })
    .slice(0, 120)
    .reverse();

  for (const alert of prioritized) {
    const seenMs = parseMs(alert.last_seen_at);
    const hoursAgo = Number.isNaN(seenMs) ? 12 : Math.max(0, (refMs - seenMs) / 3_600_000);
    const cx = xForHours(hoursAgo);
    const cy = yForProb(alert.refind_probability);
    const tierInfo = TIER_META[alert.rarity_tier] ?? TIER_META.notable;
    const isSelected = alert.alert_id === selectedAlertId;

    if (isSelected) {
      svg.appendChild(
        svgEl("circle", {
          cx: cx.toFixed(1),
          cy: cy.toFixed(1),
          r: "8",
          fill: "rgba(212, 175, 100, 0.22)",
          stroke: "#d4af64",
          "stroke-width": "1.5",
        }),
      );
    }

    const dot = svgEl("circle", {
      cx: cx.toFixed(1),
      cy: cy.toFixed(1),
      r: isSelected ? "4.8" : alert.rarity_tier === "notable" ? "3.2" : "4.2",
      fill: tierInfo.color,
      stroke: "#0d0c11",
      "stroke-width": "1",
      opacity: isSelected ? "1" : "0.88",
      class: "scatter-point",
    });
    dot.setAttribute("tabindex", "0");
    dot.setAttribute("role", "button");
    dot.setAttribute(
      "aria-label",
      `${alert.common_name}, ${formatPct(alert.refind_probability)}, ${hoursAgo.toFixed(1)}h ago`,
    );
    dot.appendChild(svgEl("title", {})).textContent =
      `${alert.common_name} · ${formatPct(alert.refind_probability)} (${alert.implied_odds}) · ${hoursAgo.toFixed(1)}h ago`;

    dot.addEventListener("click", () => {
      if (onSelectAlert) onSelectAlert(alert);
    });
    dot.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        if (onSelectAlert) onSelectAlert(alert);
      }
    });

    svg.appendChild(dot);
  }

  const caption = el(
    "p",
    "viz-caption",
    "Dashed line: 45% prior + recency decay. Points above curve have positive confirmations/weather.",
  );

  container.replaceChildren(head, svg, caption);
}

/**
 * Build upgraded SVG area + line sparkline for alert cards.
 */
export function buildCardSparklineSvg(history, trendDirection = "steady") {
  const width = 112;
  const height = 30;
  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "sparkline-svg",
    "aria-hidden": "true",
  });

  const points =
    Array.isArray(history) && history.length > 0
      ? history
      : [{ refind_probability: BASE_PRIOR_PROB }];

  const strokeColor = TREND_COLORS[trendDirection] ?? TREND_COLORS.steady;

  // 45% prior dashed guide
  const priorY = Math.round((1 - BASE_PRIOR_PROB) * 22) + 4;
  svg.appendChild(
    svgEl("line", {
      x1: 3,
      y1: priorY,
      x2: width - 3,
      y2: priorY,
      stroke: "#3c364d",
      "stroke-width": 1,
      "stroke-dasharray": "2 2",
    }),
  );

  const coords =
    points.length === 1
      ? [
          { x: 5, y: Math.round((1 - Math.min(1, Math.max(0, Number(points[0].refind_probability ?? 0.5)))) * 22) + 4 },
          { x: width - 5, y: Math.round((1 - Math.min(1, Math.max(0, Number(points[0].refind_probability ?? 0.5)))) * 22) + 4 },
        ]
      : points.map((pt, index) => {
          const x = Math.round((index / (points.length - 1)) * (width - 10)) + 5;
          const clamped = Math.min(1, Math.max(0, Number(pt.refind_probability ?? 0.5)));
          const y = Math.round((1 - clamped) * 22) + 4;
          return { x, y };
        });

  const areaPoints = [
    `${coords[0].x},${height - 2}`,
    ...coords.map((pt) => `${pt.x},${pt.y}`),
    `${coords[coords.length - 1].x},${height - 2}`,
  ].join(" ");

  svg.appendChild(
    svgEl("polygon", {
      points: areaPoints,
      fill: strokeColor,
      "fill-opacity": "0.12",
    }),
  );

  svg.appendChild(
    svgEl("polyline", {
      fill: "none",
      stroke: strokeColor,
      "stroke-width": "2",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      points: coords.map((pt) => `${pt.x},${pt.y}`).join(" "),
    }),
  );

  const last = coords[coords.length - 1];
  svg.appendChild(
    svgEl("circle", {
      cx: last.x,
      cy: last.y,
      r: "3",
      fill: strokeColor,
      stroke: "#0d0c11",
      "stroke-width": "1",
    }),
  );

  return svg;
}

/**
 * Render horizontal Probability Waterfall inside the Desk Briefing drawer.
 */
export function renderProbabilityWaterfall(container, alert) {
  if (!container || !alert) return;
  const factors = Array.isArray(alert.scoring_factors) ? alert.scoring_factors : [];

  const rows = [];
  let running = BASE_PRIOR_PROB;

  rows.push({
    label: "Base Prior",
    deltaLabel: "45%",
    start: 0,
    end: BASE_PRIOR_PROB,
    kind: "base",
  });

  for (const factor of factors) {
    const impact = Number(factor.impact ?? 0);
    const next = Math.min(1, Math.max(0, running + impact));
    rows.push({
      label: factor.label,
      deltaLabel: formatSignedPct(impact),
      start: Math.min(running, next),
      end: Math.max(running, next),
      kind: impact >= 0 ? "pos" : "neg",
    });
    running = next;
  }

  rows.push({
    label: `Clamped Line (${alert.implied_odds})`,
    deltaLabel: formatPct(alert.refind_probability),
    start: 0,
    end: Number(alert.refind_probability ?? running),
    kind: "final",
  });

  const list = el("div", "waterfall-chart");
  for (const row of rows) {
    const item = el("div", "waterfall-row");
    item.dataset.kind = row.kind;

    const top = el("div", "waterfall-row-head");
    top.append(
      el("span", "waterfall-label", row.label),
      el("span", "waterfall-delta tabular", row.deltaLabel),
    );

    const track = el("div", "waterfall-track");
    track.setAttribute("aria-hidden", "true");
    const bar = el("div", "waterfall-bar");
    const leftPct = Math.max(0, Math.min(100, row.start * 100));
    const widthPct = Math.max(2, Math.min(100 - leftPct, (row.end - row.start) * 100));
    bar.style.insetInlineStart = `${leftPct.toFixed(1)}%`;
    bar.style.inlineSize = `${widthPct.toFixed(1)}%`;
    track.appendChild(bar);

    item.append(top, track);
    list.appendChild(item);
  }

  container.replaceChildren(list);
}

/**
 * Render full-width annotated Line Movement History chart inside the drawer.
 */
export function renderBriefingHistoryChart(container, alert) {
  if (!container || !alert) return;
  const rawHistory =
    Array.isArray(alert.probability_history) && alert.probability_history.length > 0
      ? alert.probability_history
      : [{ recorded_at: alert.last_seen_at, refind_probability: alert.refind_probability }];

  const probs = rawHistory.map((p) => Number(p.refind_probability ?? alert.refind_probability));
  const opening = probs[0];
  const current = probs[probs.length - 1];
  const peak = Math.max(...probs);
  const netMove = current - opening;

  const svgWidth = 420;
  const svgHeight = 128;
  const padLeft = 34;
  const padRight = 14;
  const padTop = 12;
  const padBottom = 22;
  const plotW = svgWidth - padLeft - padRight;
  const plotH = svgHeight - padTop - padBottom;

  const yForProb = (p) => padTop + (1 - Math.min(1, Math.max(0, p))) * plotH;

  const svg = svgEl("svg", {
    viewBox: `0 0 ${svgWidth} ${svgHeight}`,
    class: "viz-svg history-svg",
    role: "img",
  });
  svg.appendChild(svgEl("title", {})).textContent =
    `Line movement history for ${alert.common_name}: opening ${formatPct(opening)}, peak ${formatPct(peak)}, current ${formatPct(current)}`;

  for (const refProb of [0.25, 0.5, 0.75]) {
    const y = yForProb(refProb);
    svg.appendChild(
      svgEl("line", {
        x1: padLeft,
        y1: y.toFixed(1),
        x2: svgWidth - padRight,
        y2: y.toFixed(1),
        stroke: "#221f2d",
        "stroke-width": 1,
      }),
    );
    const lbl = svgEl("text", {
      x: padLeft - 5,
      y: (y + 3).toFixed(1),
      "text-anchor": "end",
      fill: "#968fa3",
      "font-size": "9.5",
    });
    lbl.textContent = `${Math.round(refProb * 100)}%`;
    svg.appendChild(lbl);
  }

  // 45% prior dashed reference
  const priorY = yForProb(BASE_PRIOR_PROB);
  svg.appendChild(
    svgEl("line", {
      x1: padLeft,
      y1: priorY.toFixed(1),
      x2: svgWidth - padRight,
      y2: priorY.toFixed(1),
      stroke: "#5a526c",
      "stroke-width": 1,
      "stroke-dasharray": "4 3",
    }),
  );

  const coords =
    rawHistory.length === 1
      ? [
          { x: padLeft + 8, y: yForProb(probs[0]) },
          { x: svgWidth - padRight - 8, y: yForProb(probs[0]) },
        ]
      : rawHistory.map((pt, idx) => ({
          x: padLeft + (idx / (rawHistory.length - 1)) * plotW,
          y: yForProb(Number(pt.refind_probability ?? current)),
        }));

  const areaPts = [
    `${coords[0].x.toFixed(1)},${(svgHeight - padBottom).toFixed(1)}`,
    ...coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`),
    `${coords[coords.length - 1].x.toFixed(1)},${(svgHeight - padBottom).toFixed(1)}`,
  ].join(" ");

  svg.appendChild(
    svgEl("polygon", {
      points: areaPts,
      fill: "#d4af64",
      "fill-opacity": "0.11",
    }),
  );

  svg.appendChild(
    svgEl("polyline", {
      fill: "none",
      stroke: "#d4af64",
      "stroke-width": "2.2",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      points: coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" "),
    }),
  );

  for (let i = 0; i < coords.length; i += 1) {
    const isLast = i === coords.length - 1;
    svg.appendChild(
      svgEl("circle", {
        cx: coords[i].x.toFixed(1),
        cy: coords[i].y.toFixed(1),
        r: isLast ? "4.2" : "2.6",
        fill: isLast ? "#e6c98a" : "#a996d4",
        stroke: "#0d0c11",
        "stroke-width": "1.2",
      }),
    );
  }

  // Start and latest ET labels
  const startTxt = svgEl("text", {
    x: padLeft,
    y: svgHeight - 5,
    "text-anchor": "start",
    fill: "#968fa3",
    "font-size": "9.5",
  });
  startTxt.textContent = formatShortEt(rawHistory[0].recorded_at);
  const endTxt = svgEl("text", {
    x: svgWidth - padRight,
    y: svgHeight - 5,
    "text-anchor": "end",
    fill: "#c7c1d1",
    "font-size": "9.5",
  });
  endTxt.textContent =
    rawHistory.length === 1
      ? "Opening snapshot"
      : formatShortEt(rawHistory[rawHistory.length - 1].recorded_at);
  svg.append(startTxt, endTxt);

  const statsStrip = el("div", "history-stats-strip");
  const makeStat = (label, value) => {
    const box = el("div", "history-stat-box");
    box.append(el("span", "history-stat-label", label), el("strong", "history-stat-val tabular", value));
    return box;
  };
  statsStrip.append(
    makeStat("Opening", formatPct(opening)),
    makeStat("Peak", formatPct(peak)),
    makeStat("Current", formatPct(current)),
    makeStat("Net Move", rawHistory.length <= 1 ? "NEW" : formatSignedPct(netMove)),
  );

  container.replaceChildren(svg, statsStrip);
}

/**
 * Render Wind Compass Rose and Weather Telemetry gauges inside the drawer.
 */
export function renderWeatherTelemetryViz(container, weather) {
  if (!container) return;
  if (!weather) {
    container.replaceChildren(
      el("p", "muted", "Local Open-Meteo wind and precipitation telemetry unavailable for this run."),
    );
    return;
  }

  const angle = COMPASS_ANGLES[String(weather.wind_cardinal ?? "N").toUpperCase()] ?? 0;

  const compassSvg = svgEl("svg", {
    viewBox: "0 0 88 88",
    class: "compass-svg",
    role: "img",
  });
  compassSvg.appendChild(svgEl("title", {})).textContent =
    `Wind compass showing ${weather.wind_cardinal} wind at ${Math.round(weather.wind_speed_kmh)} km/h, gusts ${Math.round(weather.wind_gusts_kmh)} km/h`;

  compassSvg.appendChild(
    svgEl("circle", {
      cx: 44,
      cy: 44,
      r: 36,
      fill: "#100f15",
      stroke: "#5a526c",
      "stroke-width": "1.5",
    }),
  );

  for (const [label, x, y] of [
    ["N", 44, 17],
    ["E", 72, 47],
    ["S", 44, 77],
    ["W", 16, 47],
  ]) {
    const t = svgEl("text", {
      x,
      y,
      "text-anchor": "middle",
      fill: label === "N" ? "#d4af64" : "#968fa3",
      "font-size": "9",
      "font-weight": "700",
    });
    t.textContent = label;
    compassSvg.appendChild(t);
  }

  const needleGroup = svgEl("g", {
    transform: `rotate(${angle} 44 44)`,
  });
  needleGroup.appendChild(
    svgEl("polygon", {
      points: "44,21 49,44 44,40 39,44",
      fill: "#d4af64",
    }),
  );
  needleGroup.appendChild(
    svgEl("polygon", {
      points: "44,67 48,44 44,48 40,44",
      fill: "#5a526c",
    }),
  );
  needleGroup.appendChild(
    svgEl("circle", {
      cx: 44,
      cy: 44,
      r: 3.5,
      fill: "#f4f1ea",
    }),
  );
  compassSvg.appendChild(needleGroup);

  const metricsCol = el("div", "weather-metrics-col");

  const readouts = el("div", "weather-readout-grid");
  const makeCell = (lbl, val) => {
    const c = el("div", "weather-readout-cell");
    c.append(el("span", "weather-readout-lbl", lbl), el("strong", "weather-readout-val tabular", val));
    return c;
  };
  readouts.append(
    makeCell("Temp", `${Number(weather.temperature_c).toFixed(1)}°C`),
    makeCell("Wind", `${Math.round(weather.wind_speed_kmh)} km/h ${weather.wind_cardinal}`),
    makeCell("Gusts", `${Math.round(weather.wind_gusts_kmh)} km/h`),
    makeCell("Precip", `${Number(weather.precipitation_mm).toFixed(1)} mm`),
  );

  // Wind & Gusts threshold gauge (0-60 km/h, markers at 30 & 45 km/h)
  const gaugeWrap = el("div", "wind-gauge-wrap");
  const gaugeLabel = el("div", "wind-gauge-head");
  gaugeLabel.append(
    el("span", "", "Gust Severity Gauge"),
    el("span", "tabular muted", "Penalty thresholds: 30 / 45 km/h"),
  );
  const gaugeTrack = el("div", "wind-gauge-track");
  gaugeTrack.setAttribute("aria-hidden", "true");
  const windFill = el("div", "wind-gauge-wind");
  windFill.style.inlineSize = `${Math.min(100, (weather.wind_speed_kmh / 60) * 100).toFixed(1)}%`;
  const gustFill = el("div", "wind-gauge-gust");
  gustFill.style.inlineSize = `${Math.min(100, (weather.wind_gusts_kmh / 60) * 100).toFixed(1)}%`;
  const tick30 = el("span", "wind-gauge-tick");
  tick30.style.insetInlineStart = "50%";
  const tick45 = el("span", "wind-gauge-tick");
  tick45.style.insetInlineStart = "75%";
  gaugeTrack.append(gustFill, windFill, tick30, tick45);
  gaugeWrap.append(gaugeLabel, gaugeTrack);

  metricsCol.append(readouts, gaugeWrap);

  const layout = el("div", "weather-viz-layout");
  layout.append(compassSvg, metricsCol);
  container.replaceChildren(layout);
}
