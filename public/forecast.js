/**
 * Cloud, rain and wind for a sighting's good-light windows, from Open-Meteo.
 * The visitor's browser asks only when a briefing opens, and sends the position to 0.1 degrees.
 */

const FORECAST_URL = "https://api.open-meteo.com/v1/forecast";
const HOURLY_FIELDS = [
  "cloud_cover_low",
  "cloud_cover_mid",
  "cloud_cover_high",
  "precipitation",
  "snowfall",
  "wind_speed_10m",
  "wind_gusts_10m",
];
/** Four windows never reach further ahead than this. */
const FORECAST_HOURS = 72;
const HOUR_MS = 3_600_000;
const KEEP_MS = HOUR_MS / 2;
const TIMEOUT_MS = 8_000;

/** Millimetres in an hour from which rain or snow makes the light poor. */
const WET_MM = 0.1;
/** Percent of sky under low or middle cloud. High cloud is thin, so it only softens the light. */
const THICK_CLOUD = 85;
const SOME_CLOUD = 40;
const FEW_CLOUDS = 20;
const HAZY_HIGH_CLOUD = 80;

const RATING_LABELS = {
  warm: "Warm light likely",
  soft: "Soft light likely",
  poor: "Poor light likely",
};

function cellOf(lat, lng) {
  return `latitude=${lat.toFixed(1)}&longitude=${lng.toFixed(1)}`;
}

export function forecastUrl(lat, lng) {
  return (
    `${FORECAST_URL}?${cellOf(lat, lng)}&hourly=${HOURLY_FIELDS.join(",")}` +
    `&wind_speed_unit=kmh&timeformat=unixtime&forecast_hours=${FORECAST_HOURS}`
  );
}

/** Turn a response into rows of numbers. Throws when a series is missing or of another length. */
function parseForecast(payload) {
  const hourly = payload?.hourly;
  const times = hourly?.time;
  if (!Array.isArray(times) || times.length === 0) throw new Error("forecast has no hours");
  for (const field of HOURLY_FIELDS) {
    if (hourly[field]?.length !== times.length) throw new Error(`forecast has no ${field}`);
  }
  return times.map((seconds, index) => ({
    timeMs: seconds * 1000,
    ...Object.fromEntries(HOURLY_FIELDS.map((field) => [field, hourly[field][index]])),
  }));
}

const loads = new Map();

/** Load a sighting's forecast. Nearby sightings share one for half an hour; a failure isn't kept. */
export function loadForecast(lat, lng, { fetchImpl = fetch, nowMs = Date.now() } = {}) {
  const cell = cellOf(lat, lng);
  const known = loads.get(cell);
  if (known && nowMs - known.startedMs < KEEP_MS) return known.hours;
  const hours = (async () => {
    const response = await fetchImpl(forecastUrl(lat, lng), {
      signal: AbortSignal.timeout(TIMEOUT_MS),
      credentials: "omit",
      referrerPolicy: "no-referrer",
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return parseForecast(await response.json());
  })();
  const load = { startedMs: nowMs, hours };
  loads.set(cell, load);
  hours.catch(() => {
    if (loads.get(cell) === load) loads.delete(cell);
  });
  return hours;
}

/** Value at one moment, read between the two hours around it. */
function valueAt(hours, field, timeMs) {
  const after = hours.findIndex((hour) => hour.timeMs >= timeMs);
  if (after === -1) return Number.NaN;
  const next = hours[after];
  const previous = hours[after - 1] ?? next;
  if (!Number.isFinite(previous[field]) || !Number.isFinite(next[field])) return Number.NaN;
  const span = next.timeMs - previous.timeMs;
  const share = span > 0 ? (timeMs - previous.timeMs) / span : 0;
  return previous[field] + (next[field] - previous[field]) * share;
}

/** Highest value over the hours that touch the window. Each covers the hour before its time. */
function highestDuring(hours, field, light) {
  const values = hours
    .filter((hour) => hour.timeMs > light.startMs && hour.timeMs - HOUR_MS < light.endMs)
    .map((hour) => hour[field]);
  return values.length > 0 && values.every(Number.isFinite) ? Math.max(...values) : Number.NaN;
}

function skyWords(thick, high) {
  if (thick >= THICK_CLOUD) return "Thick cloud";
  if (thick >= SOME_CLOUD) return "Partly cloudy";
  if (high >= SOME_CLOUD) return "Thin high cloud";
  return thick >= FEW_CLOUDS ? "A few clouds" : "Clear sky";
}

/** Rate one window as warm, soft or poor, with the reason and the wind. Null without data. */
export function lightOutlook(hours, light) {
  const middleMs = (light.startMs + light.endMs) / 2;
  const thick = Math.max(
    valueAt(hours, "cloud_cover_low", middleMs),
    valueAt(hours, "cloud_cover_mid", middleMs),
  );
  const high = valueAt(hours, "cloud_cover_high", middleMs);
  const wind = valueAt(hours, "wind_speed_10m", middleMs);
  const wet = highestDuring(hours, "precipitation", light);
  const snow = highestDuring(hours, "snowfall", light);
  const gusts = highestDuring(hours, "wind_gusts_10m", light);
  if (![thick, high, wind, wet, snow, gusts].every(Number.isFinite)) return null;

  const isWet = wet >= WET_MM;
  let rating = "warm";
  if (isWet || thick >= THICK_CLOUD) rating = "poor";
  else if (thick >= SOME_CLOUD || high >= HAZY_HIGH_CLOUD) rating = "soft";
  const wetWord = snow > 0 ? "Snow" : "Rain";
  const sky = isWet ? wetWord : skyWords(thick, high);
  return {
    rating,
    label: RATING_LABELS[rating],
    detail: `${sky}, wind ${Math.round(wind)} km/h, gusts ${Math.round(gusts)}`,
  };
}
