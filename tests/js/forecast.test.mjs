/** Tests for public/forecast.js. Run by tests/test_light.py, or with `node --test tests/js/*.mjs`. */
import assert from "node:assert/strict";
import { test } from "node:test";

import { forecastUrl, lightOutlook, loadForecast } from "../../public/forecast.js";

const HOUR = 3_600_000;
const START = Date.parse("2026-12-25T15:00-05:00");
/** 3:53 to 4:41 PM, so the middle is 4:17 PM. */
const LIGHT = { startMs: START + 53 * 60_000, endMs: START + 101 * 60_000 };

const CLEAR = {
  cloud_cover_low: 0,
  cloud_cover_mid: 0,
  cloud_cover_high: 0,
  precipitation: 0,
  snowfall: 0,
  wind_speed_10m: 10,
  wind_gusts_10m: 20,
};

/** Hours from 3 PM to 6 PM. `changes` maps an hour's index to the fields that differ. */
function hoursWith(everyHour = {}, changes = {}) {
  return [0, 1, 2, 3].map((index) => ({
    timeMs: START + index * HOUR,
    ...CLEAR,
    ...everyHour,
    ...changes[index],
  }));
}

const rate = (everyHour, changes) => lightOutlook(hoursWith(everyHour, changes), LIGHT);

test("the request names the area to 0.1 degrees and nothing finer", () => {
  const url = new URL(forecastUrl(44.3512, -78.7449));
  assert.equal(url.origin, "https://api.open-meteo.com");
  assert.equal(url.searchParams.get("latitude"), "44.4");
  assert.equal(url.searchParams.get("longitude"), "-78.7");
  assert.equal(url.searchParams.get("timeformat"), "unixtime");
  assert.equal(url.searchParams.get("wind_speed_unit"), "kmh");
  assert.doesNotMatch(url.href, /44\.35|78\.74/);
});

test("a clear sky is warm light", () => {
  assert.deepEqual(rate(), {
    rating: "warm",
    label: "Warm light likely",
    detail: "Clear sky, wind 10 km/h, gusts 20",
  });
});

test("cloud limits", () => {
  assert.equal(rate({ cloud_cover_low: 20 }).detail.split(",")[0], "A few clouds");
  assert.equal(rate({ cloud_cover_low: 39 }).rating, "warm");
  assert.equal(rate({ cloud_cover_low: 40 }).rating, "soft");
  assert.equal(rate({ cloud_cover_mid: 84 }).rating, "soft");
  assert.equal(rate({ cloud_cover_mid: 85 }).rating, "poor");
  assert.equal(rate({ cloud_cover_high: 79 }).rating, "warm");
  assert.equal(rate({ cloud_cover_high: 100 }).rating, "soft");
  assert.match(rate({ cloud_cover_high: 100 }).detail, /^Thin high cloud/);
});

test("rain or snow makes any light poor, and is named", () => {
  assert.equal(rate({ precipitation: 0.09 }).rating, "warm");
  assert.match(rate({ precipitation: 0.1 }).detail, /^Rain,/);
  assert.equal(rate({ precipitation: 0.1 }).rating, "poor");
  assert.match(rate({ precipitation: 0.4, snowfall: 0.3 }).detail, /^Snow,/);
});

test("rain counts only in the hours that touch the window", () => {
  // The value at 4 PM covers 3 to 4 PM and the value at 5 PM covers 4 to 5 PM.
  assert.equal(rate({}, { 1: { precipitation: 1 } }).rating, "poor");
  assert.equal(rate({}, { 2: { precipitation: 1 } }).rating, "poor");
  assert.equal(rate({}, { 0: { precipitation: 1 } }).rating, "warm");
  assert.equal(rate({}, { 3: { precipitation: 1 } }).rating, "warm");
});

test("cloud and wind are read at the middle of the window, gusts at their highest", () => {
  const outlook = rate(
    {},
    {
      1: { cloud_cover_low: 0, wind_speed_10m: 10, wind_gusts_10m: 22 },
      2: { cloud_cover_low: 100, wind_speed_10m: 20, wind_gusts_10m: 41 },
      3: { wind_gusts_10m: 90 },
    },
  );
  // 17 of the 60 minutes from 4 PM to 5 PM have passed: 28% cloud and 12.8 km/h.
  assert.equal(outlook.detail, "A few clouds, wind 13 km/h, gusts 41");
});

test("a window that has already begun uses the first hour there is", () => {
  const hours = hoursWith().slice(1);
  const light = { startMs: START + 10 * 60_000, endMs: START + 58 * 60_000 };
  assert.equal(lightOutlook(hours, light).rating, "warm");
});

test("no rating without data for the window", () => {
  assert.equal(rate({ cloud_cover_mid: null }), null);
  assert.equal(rate({ precipitation: null }), null);
  assert.equal(lightOutlook(hoursWith(), { startMs: START + 5 * HOUR, endMs: START + 6 * HOUR }), null);
  assert.equal(lightOutlook([], LIGHT), null);
});

function payload(rows = hoursWith()) {
  const fields = Object.keys(CLEAR);
  return {
    hourly: {
      time: rows.map((row) => row.timeMs / 1000),
      ...Object.fromEntries(fields.map((field) => [field, rows.map((row) => row[field])])),
    },
  };
}

/** A stand-in for fetch that answers each call with the next response and counts the calls. */
function fakeFetch(...responses) {
  const fetchImpl = async (url) => {
    fetchImpl.urls.push(url);
    const response = responses[Math.min(fetchImpl.urls.length, responses.length) - 1];
    if (response instanceof Error) throw response;
    return response;
  };
  fetchImpl.urls = [];
  return fetchImpl;
}

const ok = (body) => ({ ok: true, status: 200, json: async () => body });

test("a loaded forecast can be rated", async () => {
  const hours = await loadForecast(50.1, -80.1, { fetchImpl: fakeFetch(ok(payload())) });
  assert.equal(lightOutlook(hours, LIGHT).rating, "warm");
});

test("sightings in one area share a forecast for half an hour", async () => {
  const fetchImpl = fakeFetch(ok(payload()));
  await loadForecast(50.21, -80.21, { fetchImpl, nowMs: 0 });
  await loadForecast(50.19, -80.19, { fetchImpl, nowMs: 29 * 60_000 });
  assert.equal(fetchImpl.urls.length, 1);
  await loadForecast(50.21, -80.21, { fetchImpl, nowMs: 30 * 60_000 });
  await loadForecast(50.31, -80.21, { fetchImpl, nowMs: 30 * 60_000 });
  assert.equal(fetchImpl.urls.length, 3);
});

test("a failure is reported and asked again next time", async () => {
  const limit = { ok: false, status: 429, json: async () => ({ error: true, reason: "limit" }) };
  const fetchImpl = fakeFetch(limit, new TypeError("offline"), ok({ hourly: {} }), ok(payload()));
  const load = () => loadForecast(50.4, -80.4, { fetchImpl, nowMs: 0 });
  await assert.rejects(load(), /HTTP 429/);
  await assert.rejects(load(), /offline/);
  await assert.rejects(load(), /no hours/);
  assert.equal((await load()).length, 4);
  assert.equal(fetchImpl.urls.length, 4);
});

test("a response that lacks a series is refused", async () => {
  const body = payload();
  delete body.hourly.wind_gusts_10m;
  const fetchImpl = fakeFetch(ok(body));
  await assert.rejects(loadForecast(50.5, -80.5, { fetchImpl }), /wind_gusts_10m/);
});
