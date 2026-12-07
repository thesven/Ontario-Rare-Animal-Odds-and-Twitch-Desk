export const ONTARIO_BOUNDS = [41.67, -95.16, 56.86, -74.32];

export const REGION_BOUNDS = {
  "Greater Toronto Area / York Region": [43.3, -80.16, 44.52, -78.39],
  "Hamilton & Niagara": [42.78, -80.62, 43.48, -78.88],
  "Southwestern Ontario": [41.67, -83.15, 43.4, -80.0],
  "Bruce-Grey & Huron-Waterloo": [43.25, -81.85, 45.35, -79.9],
  "Algonquin / Muskoka": [44.1, -80.6, 46.45, -77.5],
  "Kingston & Lake Ontario East": [43.75, -78.65, 45.3, -76.2],
  "Ottawa Valley & Eastern Ontario": [44.35, -77.9, 46.3, -74.32],
  "Northeastern Ontario": [45.5, -85.6, 56.86, -79.45],
  "Northwestern Ontario": [48.0, -95.16, 56.86, -85.2],
};

const OPENFREEMAP_DARK_STYLE = "https://tiles.openfreemap.org/styles/dark";

const FALLBACK_DARK_STYLE = {
  version: 8,
  sources: {},
  layers: [
    {
      id: "background",
      type: "background",
      paint: { "background-color": "#0d0c11" },
    },
  ],
};

const SOURCE_ID = "ontario-alerts";

const TIER_LABELS = {
  mega: "Mega",
  irruptive: "Irruptive",
  notable: "Notable",
};

const TAXON_LABELS = {
  birds: "Birds",
  mammals: "Mammals",
  amphibians: "Amphibians",
  insects: "Insects",
};

function toLngLatBounds(bounds) {
  const [minLat, minLng, maxLat, maxLng] = bounds;
  return [
    [minLng, minLat],
    [maxLng, maxLat],
  ];
}

function prefersReducedMotion() {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

function alertsToFeatureCollection(alerts) {
  return {
    type: "FeatureCollection",
    features: (alerts ?? [])
      .filter((alert) => Number.isFinite(alert.lat) && Number.isFinite(alert.lng))
      .map((alert) => ({
        type: "Feature",
        geometry: {
          type: "Point",
          coordinates: [alert.lng, alert.lat],
        },
        properties: {
          alert_id: alert.alert_id,
          common_name: alert.common_name,
          hotspot_name: alert.hotspot_name,
          rarity_tier: alert.rarity_tier,
          taxon_group: alert.taxon_group ?? "birds",
          data_source: alert.data_source ?? "ebird",
          refind_probability: alert.refind_probability,
          implied_odds: alert.implied_odds,
        },
      })),
  };
}

function buildPopupContent(alert, onSelectAlert) {
  const root = document.createElement("div");
  root.className = "map-popup-card";

  const title = document.createElement("strong");
  title.className = "map-popup-title";
  title.textContent = alert.common_name;

  const tier = document.createElement("div");
  tier.className = "map-popup-tier";
  const tierText = TIER_LABELS[alert.rarity_tier] ?? "Notable";
  const taxonText = TAXON_LABELS[alert.taxon_group ?? "birds"] ?? "Birds";
  const sourceText =
    alert.data_source === "ebird+inat"
      ? "eBird + iNat"
      : alert.data_source === "inaturalist"
        ? "iNaturalist"
        : "eBird";
  tier.textContent = `${tierText} · ${taxonText} · ${sourceText}`;

  const meta = document.createElement("div");
  meta.className = "map-popup-meta tabular";
  meta.textContent = `${Math.round(alert.refind_probability * 100)}% (${alert.implied_odds}) · ${alert.hotspot_name}`;

  root.append(title, tier, meta);

  if (alert.weather?.summary) {
    const wx = document.createElement("div");
    wx.className = "map-popup-meta";
    wx.textContent = alert.weather.summary;
    root.appendChild(wx);
  }

  if (onSelectAlert) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "map-popup-btn";
    btn.textContent = "Open briefing";
    btn.addEventListener("click", () => onSelectAlert(alert.alert_id));
    root.appendChild(btn);
  }

  return root;
}

export function createOntarioMapController({ container, statusEl, onSelectAlert }) {
  let map = null;
  let isReady = false;
  let latestAlerts = [];
  let selectedAlertId = "";
  let activePopup = null;
  let fallbackApplied = false;

  const setStatus = (msg) => {
    if (statusEl) statusEl.textContent = msg;
  };

  const renderFallback = (reason) => {
    const box = document.createElement("div");
    box.className = "map-fallback";
    const heading = document.createElement("p");
    heading.textContent = "Interactive WebGL map unavailable in this browser.";
    const detail = document.createElement("p");
    detail.className = "muted";
    detail.textContent = reason;
    box.append(heading, detail);
    container.replaceChildren(box);
  };

  const syncData = () => {
    if (!map || !isReady) return;
    const source = map.getSource(SOURCE_ID);
    if (source) {
      source.setData(alertsToFeatureCollection(latestAlerts));
    }
  };

  const syncSelectedFilter = () => {
    if (!map || !isReady || !map.getLayer("unclustered-halo")) return;
    map.setFilter("unclustered-halo", ["==", ["get", "alert_id"], selectedAlertId || ""]);
  };

  const installAlertLayers = () => {
    if (!map || map.getSource(SOURCE_ID)) {
      syncData();
      syncSelectedFilter();
      return;
    }

    map.addSource(SOURCE_ID, {
      type: "geojson",
      data: alertsToFeatureCollection(latestAlerts),
      cluster: true,
      clusterMaxZoom: 10,
      clusterRadius: 42,
    });

    map.addLayer({
      id: "clusters",
      type: "circle",
      source: SOURCE_ID,
      filter: ["has", "point_count"],
      paint: {
        "circle-color": [
          "step",
          ["get", "point_count"],
          "#2a1d33",
          5,
          "#4e1d46",
          15,
          "#75356c",
        ],
        "circle-radius": ["step", ["get", "point_count"], 16, 5, 20, 15, 25],
        "circle-stroke-width": 1.5,
        "circle-stroke-color": "#d4af64",
      },
    });

    map.addLayer({
      id: "cluster-count",
      type: "symbol",
      source: SOURCE_ID,
      filter: ["has", "point_count"],
      layout: {
        "text-field": ["get", "point_count_abbreviated"],
        // OpenFreeMap only serves Noto Sans glyphs; MapLibre's default font stack 404s
        // and a failed glyph fetch drops every layer in the GeoJSON tile.
        "text-font": ["Noto Sans Regular"],
        "text-size": 12,
      },
      paint: {
        "text-color": "#f4f1ea",
      },
    });

    map.addLayer({
      id: "unclustered-halo",
      type: "circle",
      source: SOURCE_ID,
      filter: ["==", ["get", "alert_id"], selectedAlertId || ""],
      paint: {
        "circle-color": "rgba(212, 175, 100, 0.24)",
        "circle-radius": 15,
        "circle-stroke-width": 2,
        "circle-stroke-color": "#d4af64",
      },
    });

    map.addLayer({
      id: "unclustered-point",
      type: "circle",
      source: SOURCE_ID,
      filter: ["!", ["has", "point_count"]],
      paint: {
        "circle-color": [
          "match",
          ["get", "rarity_tier"],
          "mega",
          "#e06377",
          "irruptive",
          "#d9ae5f",
          "#a996d4",
        ],
        "circle-radius": [
          "interpolate",
          ["linear"],
          ["coalesce", ["get", "refind_probability"], 0.5],
          0.1,
          6.5,
          0.95,
          10,
        ],
        "circle-stroke-width": 2,
        "circle-stroke-color": "#0d0c11",
      },
    });
  };

  if (typeof window === "undefined" || !window.maplibregl) {
    renderFallback("MapLibre GL script did not load; use the Odds Board filters and cards.");
    return {
      setAlerts(alerts) {
        latestAlerts = alerts ?? [];
      },
      focusRegion() {},
      focusAlert() {},
      setSelectedAlert(id) {
        selectedAlertId = id || "";
      },
      resize() {},
    };
  }

  try {
    container.replaceChildren();
    map = new window.maplibregl.Map({
      container,
      style: OPENFREEMAP_DARK_STYLE,
      bounds: toLngLatBounds(ONTARIO_BOUNDS),
      fitBoundsOptions: { padding: 24, duration: 0 },
      attributionControl: true,
    });
  } catch (err) {
    renderFallback(err?.message ?? "WebGL context could not be initialized.");
    return {
      setAlerts(alerts) {
        latestAlerts = alerts ?? [];
      },
      focusRegion() {},
      focusAlert() {},
      setSelectedAlert(id) {
        selectedAlertId = id || "";
      },
      resize() {},
    };
  }

  map.addControl(new window.maplibregl.NavigationControl({ showCompass: false }), "top-right");

  map.on("error", () => {
    if (!fallbackApplied && !isReady) {
      fallbackApplied = true;
      setStatus("Offline vector grid · CA-ON");
      map.setStyle(FALLBACK_DARK_STYLE);
    }
  });

  map.on("load", () => {
    isReady = true;
    installAlertLayers();
  });

  map.on("style.load", () => {
    if (isReady) {
      installAlertLayers();
    }
  });

  map.on("click", "clusters", (event) => {
    const features = map.queryRenderedFeatures(event.point, { layers: ["clusters"] });
    const cluster = features[0];
    if (!cluster) return;
    const clusterId = cluster.properties.cluster_id;
    const source = map.getSource(SOURCE_ID);
    if (!source) return;
    source.getClusterExpansionZoom(clusterId).then((zoom) => {
      map.easeTo({
        center: cluster.geometry.coordinates,
        zoom,
        duration: prefersReducedMotion() ? 0 : 450,
      });
    });
  });

  map.on("click", "unclustered-point", (event) => {
    const feature = event.features?.[0];
    const alertId = feature?.properties?.alert_id;
    if (typeof alertId === "string" && onSelectAlert) {
      onSelectAlert(alertId);
    }
  });

  for (const layer of ["clusters", "unclustered-point"]) {
    map.on("mouseenter", layer, () => {
      map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", layer, () => {
      map.getCanvas().style.cursor = "";
    });
  }

  return {
    setAlerts(alerts) {
      latestAlerts = alerts ?? [];
      syncData();
    },
    focusRegion(regionName) {
      if (!map) return;
      const bounds = REGION_BOUNDS[regionName] ?? ONTARIO_BOUNDS;
      map.fitBounds(toLngLatBounds(bounds), {
        padding: 32,
        duration: prefersReducedMotion() ? 0 : 600,
      });
    },
    focusAlert(alert) {
      if (!map || !alert) return;
      selectedAlertId = alert.alert_id;
      syncSelectedFilter();
      map.flyTo({
        center: [alert.lng, alert.lat],
        zoom: Math.max(map.getZoom(), 9.5),
        duration: prefersReducedMotion() ? 0 : 650,
      });
      if (activePopup) activePopup.remove();
      activePopup = new window.maplibregl.Popup({ closeButton: true, offset: 12 })
        .setLngLat([alert.lng, alert.lat])
        .setDOMContent(buildPopupContent(alert, onSelectAlert))
        .addTo(map);
    },
    setSelectedAlert(alertId) {
      selectedAlertId = alertId || "";
      syncSelectedFilter();
    },
    resize() {
      if (map) map.resize();
    },
  };
}
