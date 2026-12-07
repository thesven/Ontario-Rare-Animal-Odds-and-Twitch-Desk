const SVG_NS = "http://www.w3.org/2000/svg";
const BASE_PRIOR_PROB = 0.35;

const TIER_META = {
  mega: { label: "Mega", color: "#e06377" },
  irruptive: { label: "Irruptive", color: "#d9ae5f" },
  notable: { label: "Notable", color: "#a996d4" },
};

const TIER_ORDER = ["mega", "irruptive", "notable"];

const TAXON_COLUMNS = [
  { key: "birds", label: "Birds", short: "Birds" },
  { key: "mammals", label: "Mammals", short: "Mammals" },
  { key: "amphibians", label: "Amphibians", short: "Amphib." },
  { key: "insects", label: "Insects", short: "Insects" },
];

const TREND_COLORS = {
  rising: "#4ec994",
  fading: "#de736b",
  new: "#d4af64",
  steady: "#a996d4",
};

const INK = {
  canvas: "#0d0c11",
  surface: "#15141c",
  grid: "#24212f",
  gridStrong: "#3a3448",
  muted: "#9b94a8",
  secondary: "#c7c1d1",
  primary: "#f4f1ea",
  gold: "#d4af64",
  goldBright: "#e6c98a",
};

export const ODDS_BANDS = [
  { id: "underdog", name: "Long shot", label: "<35%", min: 0, max: 0.35 },
  { id: "lean", name: "Lean", label: "35-49%", min: 0.35, max: 0.5 },
  { id: "coinflip", name: "Coin flip", label: "50-64%", min: 0.5, max: 0.65 },
  { id: "favorite", name: "Favourite", label: "65-79%", min: 0.65, max: 0.8 },
  { id: "lock", name: "Lock", label: "80%+", min: 0.8, max: 1.01 },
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

const numberFmt = new Intl.NumberFormat("en-CA");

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

function svgText(x, y, text, attrs = {}) {
  const node = svgEl("text", { x, y, "font-size": 13, fill: INK.muted, ...attrs });
  node.textContent = text;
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

function median(values) {
  if (values.length === 0) return 0;
  const sorted = values.toSorted((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** Content-box width of a container so SVG user units map 1:1 to CSS pixels. */
function innerWidth(node, fallback) {
  if (!node) return fallback;
  const styles = getComputedStyle(node);
  const width =
    node.clientWidth - parseFloat(styles.paddingLeft || "0") - parseFloat(styles.paddingRight || "0");
  return width > 120 ? Math.floor(width) : fallback;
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
  if (Number.isNaN(ms)) return "n/a";
  return shortTimeFmt.format(new Date(ms));
}

function createPanelHeader(titleText, subtitleText) {
  const header = el("div", "viz-panel-head");
  header.appendChild(el("h3", "viz-panel-title", titleText));
  if (subtitleText) {
    header.appendChild(el("span", "viz-panel-meta tabular", subtitleText));
  }
  return header;
}

function trendDeltaLabel(alert) {
  if (alert.trend_direction === "rising" || alert.trend_direction === "fading") {
    return formatSignedPct(alert.probability_delta);
  }
  return alert.trend_direction === "new" ? "New" : "Steady";
}

/**
 * Render the "Lines to watch" leaderboard: top lock, biggest mover, featured rarity, most confirmed.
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
    const sorted = candidates.filter((a) => !usedIds.has(a.alert_id)).toSorted(comparator);
    if (sorted.length > 0) {
      usedIds.add(sorted[0].alert_id);
      picked.push({ tag, alert: sorted[0] });
    }
  };

  tryPick(
    "Top lock",
    list,
    (a, b) => b.refind_probability - a.refind_probability || b.confirmation_count - a.confirmation_count,
  );
  tryPick(
    "Biggest mover",
    list.filter((a) => a.probability_delta > 0 || a.trend_direction === "new"),
    (a, b) =>
      b.probability_delta - a.probability_delta ||
      (b.trend_direction === "new" ? 1 : 0) - (a.trend_direction === "new" ? 1 : 0) ||
      b.refind_probability - a.refind_probability,
  );
  tryPick(
    "Featured rarity",
    list.filter((a) => a.rarity_tier === "mega" || a.rarity_tier === "irruptive"),
    (a, b) =>
      (b.rarity_tier === "mega" ? 2 : 1) - (a.rarity_tier === "mega" ? 2 : 1) ||
      b.refind_probability - a.refind_probability,
  );
  tryPick(
    "Most confirmed",
    list,
    (a, b) => b.confirmation_count - a.confirmation_count || b.observer_count - a.observer_count,
  );
  tryPick(
    "Longest shot",
    list.filter((a) => a.rarity_tier !== "notable"),
    (a, b) => a.refind_probability - b.refind_probability,
  );

  const head = createPanelHeader("Lines to watch", `${picked.length} picks`);
  const ol = el("ol", "leader-list");

  for (const { tag, alert } of picked) {
    const li = el("li");
    const btn = el("button", "leader-row");
    btn.type = "button";
    btn.dataset.tier = alert.rarity_tier;
    btn.dataset.selected = String(selectedAlertId === alert.alert_id);
    btn.setAttribute(
      "aria-label",
      `${tag}: ${alert.common_name} at ${alert.hotspot_name}, ${formatPct(alert.refind_probability)} (${alert.implied_odds})`,
    );

    const info = el("span", "leader-info");
    info.append(
      el("span", "leader-tag", tag),
      el("span", "leader-species", alert.common_name),
      el("span", "leader-place", alert.hotspot_name),
    );

    const odds = el("span", "leader-odds tabular");
    odds.append(
      el(
        "span",
        "leader-main",
        oddsFormat === "american" ? alert.implied_odds : formatPct(alert.refind_probability),
      ),
    );
    const delta = el("span", "leader-delta", trendDeltaLabel(alert));
    delta.dataset.trend = alert.trend_direction;
    odds.append(delta);

    const bar = el("span", "leader-bar");
    bar.setAttribute("aria-hidden", "true");
    const fill = el("span", "leader-bar-fill");
    fill.style.inlineSize = `${Math.round(alert.refind_probability * 100)}%`;
    bar.appendChild(fill);

    btn.append(info, odds, bar);
    btn.addEventListener("click", () => onSelectAlert?.(alert));
    li.appendChild(btn);
    ol.appendChild(li);
  }

  container.replaceChildren(head, ol);
}

/**
 * Render the key market figures with an interactive rarity-tier composition bar.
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
  let rising = 0;
  let fading = 0;
  let dual = 0;
  const probs = [];

  for (const a of list) {
    if (counts[a.rarity_tier] !== undefined) counts[a.rarity_tier] += 1;
    else counts.notable += 1;
    totalChecklists += Number(a.confirmation_count ?? 0);
    totalObservers += Number(a.observer_count ?? 0);
    probs.push(Number(a.refind_probability ?? 0));
    if (a.trend_direction === "rising" || a.trend_direction === "new") rising += 1;
    if (a.trend_direction === "fading") fading += 1;
    if (a.data_source === "ebird+inat") dual += 1;
  }

  const meanProb = total > 0 ? probs.reduce((s, p) => s + p, 0) / total : 0;

  const heading = el("h3", "visually-hidden", "Key market figures");
  const strip = el("div", "kpi-strip");

  const makeKpi = (label, value, context, { accent = null, gauge = null } = {}) => {
    const cell = el("div", "kpi-cell");
    const valueNode = el("strong", "kpi-value tabular", value);
    if (accent) valueNode.dataset.accent = accent;
    cell.append(el("span", "kpi-label", label), valueNode);
    if (gauge !== null) {
      const track = el("span", "kpi-gauge");
      track.setAttribute("aria-hidden", "true");
      const fill = el("span", "kpi-gauge-fill");
      fill.style.inlineSize = `${Math.round(gauge * 100)}%`;
      const prior = el("span", "kpi-gauge-prior");
      prior.style.insetInlineStart = `${BASE_PRIOR_PROB * 100}%`;
      track.append(fill, prior);
      cell.appendChild(track);
    }
    cell.appendChild(el("span", "kpi-context tabular", context));
    return cell;
  };

  strip.append(
    makeKpi("Active lines", numberFmt.format(total), `${counts.mega} mega · ${counts.irruptive} irruptive`),
    makeKpi("Average refind", formatPct(meanProb), `Median ${formatPct(median(probs))} · prior 35%`, {
      accent: "gold",
      gauge: meanProb,
    }),
    makeKpi("Rising lines", numberFmt.format(rising), `${numberFmt.format(fading)} fading`, {
      accent: "up",
    }),
    makeKpi("Checklists", numberFmt.format(totalChecklists), `${numberFmt.format(totalObservers)} observers`),
    makeKpi(
      "Dual-verified",
      numberFmt.format(dual),
      `${total > 0 ? Math.round((dual / total) * 100) : 0}% seen on eBird and iNat`,
    ),
  );

  const composition = el("div", "tier-composition");
  const barTrack = el("div", "tier-stack-bar");
  barTrack.setAttribute("aria-hidden", "true");
  for (const key of TIER_ORDER) {
    const pct = total > 0 ? (counts[key] / total) * 100 : 0;
    if (pct > 0) {
      const seg = el("span", "tier-segment");
      seg.dataset.tier = key;
      seg.dataset.dimmed = String(selectedTier !== "ALL" && selectedTier !== key);
      seg.style.inlineSize = `${pct.toFixed(2)}%`;
      barTrack.appendChild(seg);
    }
  }

  const chipRow = el("div", "tier-filter-row");
  chipRow.setAttribute("role", "group");
  chipRow.setAttribute("aria-label", "Filter by rarity tier");
  const options = [
    { key: "ALL", label: "All tiers", count: total },
    ...TIER_ORDER.map((key) => ({ key, label: TIER_META[key].label, count: counts[key] })),
  ];
  for (const opt of options) {
    const btn = el("button", "viz-filter-chip");
    btn.type = "button";
    btn.dataset.tier = opt.key;
    btn.setAttribute("aria-pressed", String(selectedTier === opt.key));
    if (opt.key !== "ALL") {
      const dot = el("span", "legend-dot");
      dot.dataset.tier = opt.key;
      dot.setAttribute("aria-hidden", "true");
      btn.appendChild(dot);
    }
    btn.append(el("span", "", opt.label), el("span", "chip-count tabular", numberFmt.format(opt.count)));
    btn.addEventListener("click", () => {
      onSelectTier?.(selectedTier === opt.key && opt.key !== "ALL" ? "ALL" : opt.key);
    });
    chipRow.appendChild(btn);
  }
  composition.append(barTrack, chipRow);

  container.replaceChildren(heading, strip, composition);
}

/**
 * Render every active line as a dot plot along the refind probability axis,
 * shaded by odds band, with hover inspection and click-through to the briefing.
 */
export function renderOddsHistogram(
  container,
  alerts,
  {
    selectedBand = "ALL",
    onSelectBand,
    selectedTier = "ALL",
    selectedAlertId = null,
    onSelectAlert,
    oddsFormat = "pct",
  } = {},
) {
  if (!container) return;
  const list = Array.isArray(alerts) ? alerts : [];
  const byId = new Map(list.map((a) => [a.alert_id, a]));
  const probs = list.map((a) => Number(a.refind_probability ?? 0));
  const med = median(probs);

  const head = createPanelHeader(
    "Where every line sits",
    `${numberFmt.format(list.length)} lines · median ${formatPct(med)}`,
  );

  const bandRow = el("div", "band-filter-row");
  bandRow.setAttribute("role", "group");
  bandRow.setAttribute("aria-label", "Filter by refind odds band");
  const allBtn = el("button", "band-chip");
  allBtn.type = "button";
  allBtn.setAttribute("aria-pressed", String(selectedBand === "ALL"));
  allBtn.append(el("span", "", "All bands"), el("span", "chip-count tabular", numberFmt.format(list.length)));
  allBtn.addEventListener("click", () => onSelectBand?.("ALL"));
  bandRow.appendChild(allBtn);
  for (const band of ODDS_BANDS) {
    const count = list.filter((a) => matchesOddsBand(a.refind_probability, band.id)).length;
    const btn = el("button", "band-chip");
    btn.type = "button";
    btn.title = band.label;
    const pressed = selectedBand === band.id;
    btn.setAttribute("aria-pressed", String(pressed));
    btn.append(el("span", "", band.name), el("span", "chip-count tabular", numberFmt.format(count)));
    btn.addEventListener("click", () => onSelectBand?.(pressed ? "ALL" : band.id));
    bandRow.appendChild(btn);
  }

  const readout = el("p", "swarm-readout");
  const resetReadout = () => {
    readout.replaceChildren(
      el("span", "muted", "Hover a point to inspect a line. Click it to open the briefing."),
    );
  };
  resetReadout();

  const width = innerWidth(container, 960);
  const height = width < 640 ? 200 : 236;
  const padL = 14;
  const padR = 14;
  const padT = 26;
  const padB = 32;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const xFor = (p) => padL + Math.min(1, Math.max(0, p)) * plotW;
  const centerY = padT + plotH / 2;

  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "viz-svg swarm-svg",
    role: "img",
  });
  const summary = ODDS_BANDS.map(
    (band) =>
      `${band.name} ${list.filter((a) => matchesOddsBand(a.refind_probability, band.id)).length}`,
  ).join(", ");
  svg.appendChild(svgEl("title", {})).textContent =
    `Dot plot of ${list.length} active lines by refind probability. Median ${formatPct(med)}. ${summary}.`;

  // Odds band shading doubles as a click target for band filtering.
  ODDS_BANDS.forEach((band, idx) => {
    const x0 = xFor(band.min);
    const x1 = xFor(Math.min(1, band.max));
    const isActive = selectedBand === band.id;
    const rect = svgEl("rect", {
      x: x0.toFixed(1),
      y: padT,
      width: Math.max(0, x1 - x0).toFixed(1),
      height: plotH,
      fill: isActive ? "rgba(212, 175, 100, 0.09)" : idx % 2 ? "rgba(255, 255, 255, 0.022)" : "transparent",
      class: "swarm-band",
    });
    rect.addEventListener("click", () => onSelectBand?.(isActive ? "ALL" : band.id));
    svg.appendChild(rect);
    if (isActive) {
      svg.appendChild(
        svgEl("line", {
          x1: x0.toFixed(1),
          x2: x1.toFixed(1),
          y1: padT,
          y2: padT,
          stroke: INK.gold,
          "stroke-width": 2,
        }),
      );
    }
  });

  // Axis ticks at band edges.
  const axisY = height - padB;
  svg.appendChild(
    svgEl("line", { x1: padL, x2: width - padR, y1: axisY, y2: axisY, stroke: INK.gridStrong }),
  );
  for (const tick of [0, 0.35, 0.5, 0.65, 0.8, 1]) {
    const x = xFor(tick);
    svg.appendChild(svgEl("line", { x1: x, x2: x, y1: axisY, y2: axisY + 5, stroke: INK.gridStrong }));
    svg.appendChild(
      svgText(x, axisY + 20, `${Math.round(tick * 100)}%`, {
        "text-anchor": tick === 0 ? "start" : tick === 1 ? "end" : "middle",
      }),
    );
  }

  // Prior and median reference lines.
  const priorX = xFor(BASE_PRIOR_PROB);
  svg.appendChild(
    svgEl("line", {
      x1: priorX,
      x2: priorX,
      y1: padT,
      y2: axisY,
      stroke: INK.gridStrong,
      "stroke-dasharray": "4 4",
    }),
  );
  svg.appendChild(
    svgText(priorX - 6, axisY - 8, "Prior 35%", {
      "text-anchor": "end",
      "paint-order": "stroke",
      stroke: INK.surface,
      "stroke-width": 4,
    }),
  );
  const medX = xFor(med);
  svg.appendChild(
    svgEl("line", { x1: medX, x2: medX, y1: padT - 6, y2: axisY, stroke: INK.gold, "stroke-width": 1.25 }),
  );
  svg.appendChild(
    svgText(medX + (medX > width - 140 ? -6 : 6), padT - 9, `Median ${formatPct(med)}`, {
      "text-anchor": medX > width - 140 ? "end" : "start",
      fill: INK.goldBright,
      "font-weight": 600,
    }),
  );

  // Binned dot plot: each column stacks symmetrically and compresses when crowded.
  const radius = list.length > 600 ? 2.6 : list.length > 250 ? 3.2 : 4.2;
  const diameter = radius * 2 + 1;
  const columns = Math.max(10, Math.floor(plotW / diameter));
  const bins = new Map();
  for (const alert of list) {
    const col = Math.round(Math.min(1, Math.max(0, alert.refind_probability)) * (columns - 1));
    if (!bins.has(col)) bins.set(col, []);
    bins.get(col).push(alert);
  }
  const tierRank = { mega: 0, irruptive: 1, notable: 2 };
  const halfSpan = (plotH - diameter) / 2;
  const placed = [];
  for (const [col, members] of bins) {
    members.sort((a, b) => (tierRank[a.rarity_tier] ?? 2) - (tierRank[b.rarity_tier] ?? 2));
    const levels = Math.ceil((members.length - 1) / 2);
    const step = levels > 0 ? Math.min(diameter, halfSpan / levels) : diameter;
    const cx = padL + (col / (columns - 1)) * plotW;
    members.forEach((alert, k) => {
      const level = Math.ceil(k / 2);
      const direction = k % 2 === 1 ? -1 : 1;
      placed.push({ alert, cx, cy: centerY + direction * level * step });
    });
  }

  const dots = svgEl("g", { class: "swarm-dots" });
  const drawOrder = placed.toSorted(
    (a, b) => (tierRank[b.alert.rarity_tier] ?? 2) - (tierRank[a.alert.rarity_tier] ?? 2),
  );
  let selectedPoint = null;
  for (const point of drawOrder) {
    const { alert, cx, cy } = point;
    const tierInfo = TIER_META[alert.rarity_tier] ?? TIER_META.notable;
    const isDimmed =
      !matchesOddsBand(alert.refind_probability, selectedBand) ||
      (selectedTier !== "ALL" && alert.rarity_tier !== selectedTier);
    if (alert.alert_id === selectedAlertId) selectedPoint = point;
    dots.appendChild(
      svgEl("circle", {
        cx: cx.toFixed(1),
        cy: cy.toFixed(1),
        r: alert.rarity_tier === "notable" ? radius : radius + 0.8,
        fill: tierInfo.color,
        opacity: isDimmed ? 0.16 : alert.rarity_tier === "notable" ? 0.78 : 1,
        "data-id": alert.alert_id,
        class: "swarm-dot",
      }),
    );
  }
  svg.appendChild(dots);

  if (selectedPoint) {
    const { alert, cx, cy } = selectedPoint;
    svg.appendChild(
      svgEl("circle", {
        cx: cx.toFixed(1),
        cy: cy.toFixed(1),
        r: radius + 5,
        fill: "none",
        stroke: INK.goldBright,
        "stroke-width": 1.75,
        "pointer-events": "none",
      }),
    );
    const leftSide = cx > width * 0.68;
    svg.appendChild(
      svgText(leftSide ? cx - radius - 10 : cx + radius + 10, Math.max(padT + 12, cy - 10), alert.common_name, {
        "text-anchor": leftSide ? "end" : "start",
        fill: INK.primary,
        "font-weight": 600,
        "paint-order": "stroke",
        stroke: INK.surface,
        "stroke-width": 5,
        "pointer-events": "none",
      }),
    );
  }

  const hoverRing = svgEl("circle", {
    r: radius + 4,
    fill: "none",
    stroke: INK.primary,
    "stroke-width": 1.5,
    "pointer-events": "none",
    visibility: "hidden",
  });
  svg.appendChild(hoverRing);

  dots.addEventListener("pointerover", (event) => {
    const target = event.target;
    if (!(target instanceof SVGCircleElement)) return;
    const alert = byId.get(target.dataset.id);
    if (!alert) return;
    hoverRing.setAttribute("cx", target.getAttribute("cx"));
    hoverRing.setAttribute("cy", target.getAttribute("cy"));
    hoverRing.setAttribute("visibility", "visible");
    const tierInfo = TIER_META[alert.rarity_tier] ?? TIER_META.notable;
    const tierSpan = el("span", "tier-text", tierInfo.label);
    tierSpan.dataset.tier = alert.rarity_tier;
    const oddsText =
      oddsFormat === "american"
        ? `${alert.implied_odds} (${formatPct(alert.refind_probability)})`
        : `${formatPct(alert.refind_probability)} (${alert.implied_odds})`;
    readout.replaceChildren(
      el("strong", "swarm-readout-name", alert.common_name),
      tierSpan,
      el("span", "swarm-readout-odds tabular", oddsText),
      el("span", "muted", `${alert.hotspot_name} · ${alert.ontario_region}`),
    );
  });
  svg.addEventListener("pointerleave", () => {
    hoverRing.setAttribute("visibility", "hidden");
    resetReadout();
  });
  dots.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof SVGCircleElement)) return;
    const alert = byId.get(target.dataset.id);
    if (alert) onSelectAlert?.(alert);
  });

  container.replaceChildren(head, bandRow, svg, readout);
}

/**
 * Render a corridor by taxon heatmap of active lines with mean refind per corridor.
 */
export function renderCorridorMatrix(
  container,
  allAlerts,
  regions,
  { selectedRegion = "ALL", selectedTaxon = "ALL", onSelectRegion, onSelectCell } = {},
) {
  if (!container) return;
  const list = Array.isArray(allAlerts) ? allAlerts : [];
  const regionList = Array.isArray(regions) ? regions : [];

  const stats = regionList.map((region) => {
    const matching = list.filter((a) => a.ontario_region === region);
    const byTaxon = Object.fromEntries(TAXON_COLUMNS.map((t) => [t.key, 0]));
    let probSum = 0;
    for (const a of matching) {
      const key = a.taxon_group ?? "birds";
      if (byTaxon[key] !== undefined) byTaxon[key] += 1;
      probSum += Number(a.refind_probability ?? 0);
    }
    return {
      region,
      byTaxon,
      total: matching.length,
      meanProb: matching.length > 0 ? probSum / matching.length : 0,
    };
  });
  stats.sort((a, b) => b.total - a.total || b.meanProb - a.meanProb);
  const maxCell = Math.max(1, ...stats.flatMap((s) => Object.values(s.byTaxon)));

  const head = createPanelHeader("Corridor activity by taxon", `${regionList.length} corridors`);

  const table = el("table", "heatmap-table");
  table.appendChild(el("caption", "visually-hidden", "Active lines per Ontario corridor and taxon"));
  const thead = el("thead");
  const headRow = el("tr");
  const corner = el("th", "heatmap-corner", "Corridor");
  corner.scope = "col";
  headRow.appendChild(corner);
  for (const taxon of TAXON_COLUMNS) {
    const th = el("th", "heatmap-col");
    th.scope = "col";
    th.dataset.active = String(selectedTaxon === taxon.key);
    const abbr = el("abbr", "", taxon.short);
    abbr.title = taxon.label;
    th.appendChild(abbr);
    headRow.appendChild(th);
  }
  const avgHead = el("th", "heatmap-col heatmap-avg-col", "Avg refind");
  avgHead.scope = "col";
  headRow.appendChild(avgHead);
  thead.appendChild(headRow);

  const tbody = el("tbody");
  for (const row of stats) {
    const tr = el("tr");
    const rowActive = selectedRegion === row.region;
    tr.dataset.active = String(rowActive);

    const th = el("th", "heatmap-row-head");
    th.scope = "row";
    const rowBtn = el("button", "heatmap-row-btn");
    rowBtn.type = "button";
    rowBtn.title = row.region;
    rowBtn.setAttribute("aria-pressed", String(rowActive && selectedTaxon === "ALL"));
    rowBtn.append(el("span", "heatmap-row-name", row.region), el("span", "heatmap-row-total tabular", row.total));
    rowBtn.addEventListener("click", () => onSelectRegion?.(rowActive ? "ALL" : row.region));
    th.appendChild(rowBtn);
    tr.appendChild(th);

    for (const taxon of TAXON_COLUMNS) {
      const count = row.byTaxon[taxon.key];
      const td = el("td");
      const cell = el("button", "heat-cell tabular", count > 0 ? numberFmt.format(count) : "0");
      cell.type = "button";
      const intensity = count === 0 ? 0 : 0.14 + 0.86 * Math.sqrt(count / maxCell);
      cell.style.setProperty("--heat", intensity.toFixed(3));
      cell.dataset.strong = String(intensity > 0.58);
      cell.dataset.empty = String(count === 0);
      const pressed = rowActive && selectedTaxon === taxon.key;
      cell.setAttribute("aria-pressed", String(pressed));
      cell.setAttribute("aria-label", `${count} ${taxon.label.toLowerCase()} lines in ${row.region}`);
      cell.addEventListener("click", () => onSelectCell?.(row.region, taxon.key, pressed));
      td.appendChild(cell);
      tr.appendChild(td);
    }

    const avgTd = el("td", "heat-avg");
    const avgWrap = el("span", "heat-avg-wrap");
    const track = el("span", "heat-avg-track");
    track.setAttribute("aria-hidden", "true");
    const fill = el("span", "heat-avg-fill");
    fill.style.inlineSize = `${Math.round(row.meanProb * 100)}%`;
    track.appendChild(fill);
    avgWrap.append(track, el("span", "heat-avg-value tabular", row.total > 0 ? formatPct(row.meanProb) : "n/a"));
    avgTd.appendChild(avgWrap);
    tr.appendChild(avgTd);
    tbody.appendChild(tr);
  }
  table.append(thead, tbody);

  const scroller = el("div", "heatmap-scroll");
  scroller.appendChild(table);
  container.replaceChildren(head, scroller);
}

/**
 * Render recency vs refind probability against the deterministic decay baseline.
 */
export function renderDecayScatterPlot(
  container,
  alerts,
  { generatedAt = null, selectedAlertId = null, onSelectAlert } = {},
) {
  if (!container) return;
  const list = Array.isArray(alerts) ? alerts : [];
  const refMs = !Number.isNaN(parseMs(generatedAt)) ? parseMs(generatedAt) : Date.now();
  const byId = new Map(list.map((a) => [a.alert_id, a]));

  const head = createPanelHeader("Recency decay", "Last 72 hours");

  const width = innerWidth(container, 420);
  const height = 236;
  const padL = 40;
  const padR = 12;
  const padT = 12;
  const padB = 46;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const xForHours = (hours) => padL + (Math.min(72, Math.max(0, hours)) / 72) * plotW;
  const yForProb = (prob) => padT + (1 - Math.min(1, Math.max(0, prob))) * plotH;

  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "viz-svg scatter-svg",
    role: "img",
  });
  svg.appendChild(svgEl("title", {})).textContent =
    `Scatter plot of ${list.length} active lines comparing hours since last seen with refind probability`;

  for (const pct of [0.25, 0.5, 0.75, 1]) {
    const y = yForProb(pct);
    svg.appendChild(
      svgEl("line", { x1: padL, y1: y.toFixed(1), x2: width - padR, y2: y.toFixed(1), stroke: INK.grid }),
    );
    svg.appendChild(svgText(padL - 6, (y + 4).toFixed(1), `${Math.round(pct * 100)}%`, { "text-anchor": "end" }));
  }

  const axisY = height - padB;
  svg.appendChild(svgEl("line", { x1: padL, x2: width - padR, y1: axisY, y2: axisY, stroke: INK.gridStrong }));
  for (const hr of [0, 6, 18, 36, 72]) {
    const x = xForHours(hr);
    svg.appendChild(svgEl("line", { x1: x, x2: x, y1: axisY, y2: axisY + 5, stroke: INK.gridStrong }));
    svg.appendChild(
      svgText(x, axisY + 19, `${hr}h`, { "text-anchor": hr === 72 ? "end" : hr === 0 ? "start" : "middle" }),
    );
  }
  svg.appendChild(
    svgText(padL + plotW / 2, height - 4, "Hours since last seen", { "text-anchor": "middle" }),
  );

  // Deterministic recency baseline (35% prior plus recency step) with a soft area underneath.
  const decaySteps = [
    [0, 0.65],
    [2, 0.65],
    [2, 0.57],
    [6, 0.57],
    [6, 0.47],
    [18, 0.47],
    [18, 0.37],
    [36, 0.37],
    [36, 0.23],
    [72, 0.23],
  ];
  const stepPoints = decaySteps.map(([h, p]) => `${xForHours(h).toFixed(1)},${yForProb(p).toFixed(1)}`);
  svg.appendChild(
    svgEl("polygon", {
      points: [`${xForHours(0)},${axisY}`, ...stepPoints, `${xForHours(72)},${axisY}`].join(" "),
      fill: "rgba(212, 175, 100, 0.06)",
    }),
  );
  svg.appendChild(
    svgEl("polyline", {
      fill: "none",
      stroke: INK.gold,
      "stroke-opacity": 0.7,
      "stroke-width": 1.5,
      "stroke-dasharray": "5 4",
      points: stepPoints.join(" "),
    }),
  );

  const tierRank = { mega: 3, irruptive: 2, notable: 0 };
  const prioritized = list
    .toSorted((a, b) => {
      const aSel = a.alert_id === selectedAlertId ? 10 : 0;
      const bSel = b.alert_id === selectedAlertId ? 10 : 0;
      return (
        bSel + (tierRank[b.rarity_tier] ?? 0) - (aSel + (tierRank[a.rarity_tier] ?? 0)) ||
        b.confirmation_count - a.confirmation_count
      );
    })
    .slice(0, 180)
    .reverse();

  const dots = svgEl("g", { class: "scatter-dots" });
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
          r: 9,
          fill: "rgba(212, 175, 100, 0.18)",
          stroke: INK.goldBright,
          "stroke-width": 1.5,
        }),
      );
    }

    const dot = svgEl("circle", {
      cx: cx.toFixed(1),
      cy: cy.toFixed(1),
      r: isSelected ? 5 : alert.rarity_tier === "notable" ? 3.2 : 4.4,
      fill: tierInfo.color,
      stroke: INK.surface,
      "stroke-width": 1,
      opacity: isSelected ? 1 : 0.85,
      class: "scatter-point",
      "data-id": alert.alert_id,
    });
    dot.appendChild(svgEl("title", {})).textContent =
      `${alert.common_name} · ${formatPct(alert.refind_probability)} (${alert.implied_odds}) · ${hoursAgo.toFixed(1)}h ago`;
    dots.appendChild(dot);
  }
  dots.addEventListener("click", (event) => {
    const target = event.target;
    if (!(target instanceof SVGCircleElement)) return;
    const alert = byId.get(target.dataset.id);
    if (alert) onSelectAlert?.(alert);
  });
  svg.appendChild(dots);

  const caption = el(
    "p",
    "viz-caption",
    "Dashed curve is the 35% prior with recency decay. Points above it carry confirmation or weather boosts.",
  );

  container.replaceChildren(head, svg, caption);
}

/**
 * Build an area + line sparkline for ledger rows.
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
  const yFor = (prob) => Math.round((1 - Math.min(1, Math.max(0, Number(prob ?? 0.5)))) * 22) + 4;

  const priorY = yFor(BASE_PRIOR_PROB);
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
          { x: 5, y: yFor(points[0].refind_probability) },
          { x: width - 5, y: yFor(points[0].refind_probability) },
        ]
      : points.map((pt, index) => ({
          x: Math.round((index / (points.length - 1)) * (width - 10)) + 5,
          y: yFor(pt.refind_probability),
        }));

  const areaPoints = [
    `${coords[0].x},${height - 2}`,
    ...coords.map((pt) => `${pt.x},${pt.y}`),
    `${coords[coords.length - 1].x},${height - 2}`,
  ].join(" ");

  svg.appendChild(svgEl("polygon", { points: areaPoints, fill: strokeColor, "fill-opacity": "0.12" }));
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
    svgEl("circle", { cx: last.x, cy: last.y, r: "3", fill: strokeColor, stroke: INK.canvas, "stroke-width": "1" }),
  );

  return svg;
}

/**
 * Render the refind factor waterfall inside the briefing drawer.
 */
export function renderProbabilityWaterfall(container, alert) {
  if (!container || !alert) return;
  const factors = Array.isArray(alert.scoring_factors) ? alert.scoring_factors : [];

  const rows = [];
  let running = BASE_PRIOR_PROB;

  rows.push({ label: "Base prior", deltaLabel: "35%", start: 0, end: BASE_PRIOR_PROB, kind: "base" });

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
    label: `Clamped line (${alert.implied_odds})`,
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
    top.append(el("span", "waterfall-label", row.label), el("span", "waterfall-delta tabular", row.deltaLabel));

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
 * Render the line movement history chart inside the briefing drawer.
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

  const width = innerWidth(container, 480);
  const height = 156;
  const padL = 40;
  const padR = 12;
  const padT = 12;
  const padB = 28;
  const plotW = width - padL - padR;
  const plotH = height - padT - padB;
  const yForProb = (p) => padT + (1 - Math.min(1, Math.max(0, p))) * plotH;

  const svg = svgEl("svg", {
    viewBox: `0 0 ${width} ${height}`,
    class: "viz-svg history-svg",
    role: "img",
  });
  svg.appendChild(svgEl("title", {})).textContent =
    `Line movement history for ${alert.common_name}: opening ${formatPct(opening)}, peak ${formatPct(peak)}, current ${formatPct(current)}`;

  for (const refProb of [0.25, 0.5, 0.75, 1]) {
    const y = yForProb(refProb);
    svg.appendChild(svgEl("line", { x1: padL, y1: y.toFixed(1), x2: width - padR, y2: y.toFixed(1), stroke: INK.grid }));
    svg.appendChild(svgText(padL - 6, (y + 4).toFixed(1), `${Math.round(refProb * 100)}%`, { "text-anchor": "end" }));
  }

  const priorY = yForProb(BASE_PRIOR_PROB);
  svg.appendChild(
    svgEl("line", {
      x1: padL,
      y1: priorY.toFixed(1),
      x2: width - padR,
      y2: priorY.toFixed(1),
      stroke: INK.gridStrong,
      "stroke-dasharray": "4 3",
    }),
  );

  const coords =
    rawHistory.length === 1
      ? [
          { x: padL + 8, y: yForProb(probs[0]) },
          { x: width - padR - 8, y: yForProb(probs[0]) },
        ]
      : rawHistory.map((pt, idx) => ({
          x: padL + (idx / (rawHistory.length - 1)) * plotW,
          y: yForProb(Number(pt.refind_probability ?? current)),
        }));

  const baseY = height - padB;
  svg.appendChild(
    svgEl("polygon", {
      points: [
        `${coords[0].x.toFixed(1)},${baseY}`,
        ...coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`),
        `${coords[coords.length - 1].x.toFixed(1)},${baseY}`,
      ].join(" "),
      fill: INK.gold,
      "fill-opacity": "0.1",
    }),
  );
  svg.appendChild(
    svgEl("polyline", {
      fill: "none",
      stroke: INK.gold,
      "stroke-width": "2.2",
      "stroke-linecap": "round",
      "stroke-linejoin": "round",
      points: coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" "),
    }),
  );

  coords.forEach((c, i) => {
    const isLast = i === coords.length - 1;
    svg.appendChild(
      svgEl("circle", {
        cx: c.x.toFixed(1),
        cy: c.y.toFixed(1),
        r: isLast ? "4.2" : "2.6",
        fill: isLast ? INK.goldBright : "#a996d4",
        stroke: INK.canvas,
        "stroke-width": "1.2",
      }),
    );
  });

  svg.appendChild(svgText(padL, height - 6, formatShortEt(rawHistory[0].recorded_at), { "text-anchor": "start" }));
  svg.appendChild(
    svgText(
      width - padR,
      height - 6,
      rawHistory.length === 1 ? "Opening snapshot" : formatShortEt(rawHistory[rawHistory.length - 1].recorded_at),
      { "text-anchor": "end", fill: INK.secondary },
    ),
  );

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
    makeStat("Net move", rawHistory.length <= 1 ? "New" : formatSignedPct(netMove)),
  );

  container.replaceChildren(svg, statsStrip);
}

/**
 * Render the wind compass rose and weather gauges inside the briefing drawer.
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

  const compassSvg = svgEl("svg", { viewBox: "0 0 88 88", class: "compass-svg", role: "img" });
  compassSvg.appendChild(svgEl("title", {})).textContent =
    `Wind compass showing ${weather.wind_cardinal} wind at ${Math.round(weather.wind_speed_kmh)} km/h, gusts ${Math.round(weather.wind_gusts_kmh)} km/h`;

  compassSvg.appendChild(
    svgEl("circle", { cx: 44, cy: 44, r: 38, fill: "#100f15", stroke: "#5a526c", "stroke-width": "1.5" }),
  );

  for (const [label, x, y] of [
    ["N", 44, 18],
    ["E", 73, 48],
    ["S", 44, 79],
    ["W", 15, 48],
  ]) {
    compassSvg.appendChild(
      svgText(x, y, label, {
        "text-anchor": "middle",
        fill: label === "N" ? INK.gold : INK.muted,
        "font-size": 11,
        "font-weight": 700,
      }),
    );
  }

  const needleGroup = svgEl("g", { transform: `rotate(${angle} 44 44)` });
  needleGroup.append(
    svgEl("polygon", { points: "44,22 49,44 44,40 39,44", fill: INK.gold }),
    svgEl("polygon", { points: "44,66 48,44 44,48 40,44", fill: "#5a526c" }),
    svgEl("circle", { cx: 44, cy: 44, r: 3.5, fill: INK.primary }),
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

  // Wind and gust gauge (0-60 km/h, penalty markers at 30 and 45 km/h).
  const gaugeWrap = el("div", "wind-gauge-wrap");
  const gaugeLabel = el("div", "wind-gauge-head");
  gaugeLabel.append(
    el("span", "", "Gust severity gauge"),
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
