/**
 * Good light for photos: the sun is up but less than 6 degrees above the horizon.
 * Everything is worked out in the browser from a sighting's position, so it needs no request.
 */

const RAD = Math.PI / 180;
const DAY_MS = 86_400_000;
const J2000_MS = Date.UTC(2000, 0, 1, 12);
/** Degrees the sun's hour angle moves per millisecond. */
const HOUR_ANGLE_RATE = 360 / DAY_MS;

/** Altitude of the sun's centre at sunrise and sunset, with refraction and the sun's radius. */
const HORIZON_ALTITUDE = -0.833;
const GOOD_LIGHT_MAX_ALTITUDE = 6;

const COMPASS = [
  "north",
  "northeast",
  "east",
  "southeast",
  "south",
  "southwest",
  "west",
  "northwest",
];

const EASTERN_TIME = "America/Toronto";
/**
 * Ontario west of 90 degrees W keeps UTC-5 all year since November 1, 2026 (O. Reg. 333/26).
 * A fixed offset is used because a visitor's browser may not know the new rule yet.
 */
const WESTERN_ONTARIO_TIME = "Etc/GMT+5";
const WESTERN_ONTARIO_MAX_LNG = -90;

function wrapDegrees(degrees) {
  return ((((degrees + 180) % 360) + 360) % 360) - 180;
}

/** Declination and local hour angle in degrees (Astronomical Almanac low-precision formula). */
function sunCoordinates(timeMs, lng) {
  const days = (timeMs - J2000_MS) / DAY_MS;
  const anomaly = (357.528 + 0.9856003 * days) * RAD;
  const longitude =
    (280.46 + 0.9856474 * days + 1.915 * Math.sin(anomaly) + 0.02 * Math.sin(2 * anomaly)) * RAD;
  const tilt = (23.439 - 0.0000004 * days) * RAD;
  const rightAscension =
    Math.atan2(Math.cos(tilt) * Math.sin(longitude), Math.cos(longitude)) / RAD;
  const siderealTime = 280.46061837 + 360.98564736629 * days;
  return {
    declination: Math.asin(Math.sin(tilt) * Math.sin(longitude)) / RAD,
    hourAngle: wrapDegrees(siderealTime + lng - rightAscension),
  };
}

/** Compass bearing of the sun in degrees clockwise from north. */
export function sunBearing(timeMs, lat, lng) {
  const { declination, hourAngle } = sunCoordinates(timeMs, lng);
  const fromSouth = Math.atan2(
    Math.sin(hourAngle * RAD),
    Math.cos(hourAngle * RAD) * Math.sin(lat * RAD) -
      Math.tan(declination * RAD) * Math.cos(lat * RAD),
  );
  return (fromSouth / RAD + 180) % 360;
}

/** When the sun crosses an altitude: side -1 is before solar noon, 1 is after. Null if never. */
function altitudeCrossing(noonMs, lat, lng, altitude, side) {
  let timeMs = noonMs;
  for (let step = 0; step < 5; step += 1) {
    const { declination, hourAngle } = sunCoordinates(timeMs, lng);
    const cosine =
      (Math.sin(altitude * RAD) - Math.sin(lat * RAD) * Math.sin(declination * RAD)) /
      (Math.cos(lat * RAD) * Math.cos(declination * RAD));
    if (Math.abs(cosine) > 1) return null;
    const target = (side * Math.acos(cosine)) / RAD;
    timeMs += wrapDegrees(target - hourAngle) / HOUR_ANGLE_RATE;
  }
  return timeMs;
}

/** The next `count` good-light windows that have not ended at `fromMs`, in order. */
export function goodLightWindows(lat, lng, fromMs, count = 4) {
  if (!Number.isFinite(lat) || !Number.isFinite(lng)) return [];
  const windows = [];
  const add = (startMs, endMs) => {
    if (startMs === null || endMs === null || endMs <= fromMs || windows.length >= count) return;
    windows.push({ startMs, endMs, bearing: sunBearing((startMs + endMs) / 2, lat, lng) });
  };
  for (let day = -1; day <= count && windows.length < count; day += 1) {
    let noonMs = fromMs + day * DAY_MS;
    for (let step = 0; step < 3; step += 1) {
      noonMs -= sunCoordinates(noonMs, lng).hourAngle / HOUR_ANGLE_RATE;
    }
    const cross = (altitude, side) => altitudeCrossing(noonMs, lat, lng, altitude, side);
    add(cross(HORIZON_ALTITUDE, -1), cross(GOOD_LIGHT_MAX_ALTITUDE, -1));
    add(cross(GOOD_LIGHT_MAX_ALTITUDE, 1), cross(HORIZON_ALTITUDE, 1));
  }
  return windows;
}

export function compassName(bearing) {
  return COMPASS[Math.round(bearing / 45) % 8];
}

const clockFormats = new Map();

function localClock(timeMs, timeZone) {
  let format = clockFormats.get(timeZone);
  if (!format) {
    format = new Intl.DateTimeFormat("en-US", {
      timeZone,
      weekday: "short",
      year: "numeric",
      month: "numeric",
      day: "numeric",
      hour: "numeric",
      minute: "2-digit",
      hour12: true,
    });
    clockFormats.set(timeZone, format);
  }
  const parts = Object.fromEntries(format.formatToParts(timeMs).map((p) => [p.type, p.value]));
  return {
    time: `${parts.hour}:${parts.minute}`,
    half: parts.dayPeriod,
    weekday: parts.weekday,
    dayNumber: Date.UTC(parts.year, parts.month - 1, parts.day) / DAY_MS,
  };
}

function timeZoneAt(lng) {
  return lng < WESTERN_ONTARIO_MAX_LNG ? WESTERN_ONTARIO_TIME : EASTERN_TIME;
}

/** Marks a clock time that differs from Toronto's, which the rest of the page uses. */
function zoneSuffix(timeMs, timeZone) {
  if (timeZone === EASTERN_TIME) return "";
  const here = localClock(timeMs, timeZone);
  const toronto = localClock(timeMs, EASTERN_TIME);
  return here.time === toronto.time && here.half === toronto.half ? "" : " local time";
}

function roundToMinute(timeMs) {
  return Math.round(timeMs / 60_000) * 60_000;
}

/** Wording for one window in the sighting's own clock time: its day, its times, and if it is on. */
export function describeWindow(light, lng, nowMs) {
  const timeZone = timeZoneAt(lng);
  const start = localClock(roundToMinute(light.startMs), timeZone);
  const end = localClock(roundToMinute(light.endMs), timeZone);
  const daysAhead = start.dayNumber - localClock(nowMs, timeZone).dayNumber;
  const suffix = zoneSuffix(light.endMs, timeZone);
  const startText = start.half === end.half ? start.time : `${start.time} ${start.half}`;
  return {
    isNow: light.startMs <= nowMs && nowMs < light.endMs,
    day: daysAhead <= 0 ? "today" : daysAhead === 1 ? "tomorrow" : start.weekday,
    times: `${startText} to ${end.time} ${end.half}${suffix}`,
    until: `${end.time} ${end.half}${suffix}`,
  };
}

const nextWindows = new WeakMap();

/** The sighting's next good-light window, kept until that window ends. Null without a position. */
export function nextGoodLight(alert, nowMs) {
  const known = nextWindows.get(alert);
  if (known && nowMs < known.endMs) return known;
  const [next] = goodLightWindows(alert.lat, alert.lng, nowMs, 1);
  if (next) nextWindows.set(alert, next);
  return next ?? null;
}

/** One short line for the board, the strip and the map popup. Empty without a position. */
export function goodLightLine(alert, nowMs) {
  const light = nextGoodLight(alert, nowMs);
  if (!light) return "";
  const { isNow, day, times, until } = describeWindow(light, alert.lng, nowMs);
  if (isNow) return `Good light until ${until}`;
  return `Good light ${day === "today" ? "" : `${day} `}${times}`;
}
