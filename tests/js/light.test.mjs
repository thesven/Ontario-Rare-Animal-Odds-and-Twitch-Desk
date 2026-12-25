/** Tests for public/light.js. Run by tests/test_light.py, or with `node --test tests/js/*.mjs`. */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import {
  compassName,
  describeWindow,
  goodLightLine,
  goodLightWindows,
  nextGoodLight,
} from "../../public/light.js";

const MINUTE = 60_000;
const at = (iso) => Date.parse(iso);

// Rise, 6 degrees up, 6 degrees down and set, from the PyEphem 4.2.1 ephemeris.
const reference = JSON.parse(
  readFileSync(new URL("../fixtures/good_light.json", import.meta.url), "utf-8"),
);

for (const row of reference) {
  test(`${row.place} on ${row.date} matches the reference sun`, () => {
    const [rise, morningEnd, eveningStart, set] = row.utc.map(at);
    const windows = goodLightWindows(row.lat, row.lng, rise - 5 * MINUTE, 2);
    const actual = windows.flatMap((light) => [light.startMs, light.endMs]);
    [rise, morningEnd, eveningStart, set].forEach((expected, index) => {
      assert.ok(Math.abs(actual[index] - expected) < 30_000, `time ${index}`);
    });
    windows.forEach((light, index) => {
      assert.ok(Math.abs(light.bearing - row.bearings[index]) < 0.5, `bearing ${index}`);
    });
  });
}

test("matches published Thunder Bay sunrise and sunset times", () => {
  // sunrisesunset.io/ca/ontario/thunder-bay/2026, which doesn't give its exact position.
  const published = [
    ["2026-03-20T07:56-04:00", "2026-03-20T20:12-04:00"],
    ["2026-06-21T05:52-04:00", "2026-06-21T22:05-04:00"],
    ["2026-09-22T07:40-04:00", "2026-09-22T19:57-04:00"],
    ["2026-12-25T08:43-05:00", "2026-12-25T17:10-05:00"],
  ];
  for (const [sunrise, sunset] of published) {
    const [morning, evening] = goodLightWindows(48.38, -89.25, at(sunrise) - 30 * MINUTE, 2);
    assert.ok(Math.abs(morning.startMs - at(sunrise)) <= 5 * MINUTE, sunrise);
    assert.ok(Math.abs(evening.endMs - at(sunset)) <= 5 * MINUTE, sunset);
  }
});

test("the next four windows are in order and none has ended", () => {
  for (let hour = 0; hour < 48; hour += 1) {
    const now = at("2026-12-25T00:00Z") + hour * 60 * MINUTE;
    const windows = goodLightWindows(43.63, -79.33, now);
    assert.equal(windows.length, 4);
    let previousEnd = now;
    windows.forEach((light, index) => {
      assert.ok(light.endMs > previousEnd);
      if (index > 0) assert.ok(light.startMs > previousEnd);
      previousEnd = light.endMs;
    });
    assert.ok(windows[3].endMs - now < 60 * 60 * MINUTE);
  }
});

const LINDSAY = { lat: 44.35, lng: -78.74 };

test("the line says today, now, or tomorrow", () => {
  const line = (iso) => goodLightLine({ ...LINDSAY }, at(iso));
  assert.equal(line("2026-12-25T06:00-05:00"), "Good light 7:49 to 8:37 AM");
  assert.equal(line("2026-12-25T08:00-05:00"), "Good light until 8:37 AM");
  assert.equal(line("2026-12-25T12:00-05:00"), "Good light 3:53 to 4:41 PM");
  assert.equal(line("2026-12-25T18:00-05:00"), "Good light tomorrow 7:50 to 8:38 AM");
  assert.equal(line("2026-12-31T23:59-05:00"), "Good light tomorrow 7:51 to 8:38 AM");
});

test("a kept window is replaced once it ends", () => {
  const alert = { ...LINDSAY };
  const morning = nextGoodLight(alert, at("2026-12-25T06:00-05:00"));
  assert.equal(nextGoodLight(alert, at("2026-12-25T08:00-05:00")), morning);
  assert.ok(nextGoodLight(alert, morning.endMs).startMs > morning.endMs);
});

test("Toronto clock times follow both clock changes", () => {
  const line = (iso) => goodLightLine({ lat: 43.63, lng: -79.33 }, at(iso));
  // Clocks go forward on March 8, 2026 and back on November 1, 2026.
  assert.match(line("2026-03-07T20:00-05:00"), /^Good light tomorrow 7:4\d to 8:/);
  assert.match(line("2026-03-07T05:00-05:00"), /^Good light 6:4\d to 7:/);
  assert.match(line("2026-10-31T20:00-04:00"), /^Good light tomorrow 6:5\d to 7:/);
  assert.match(line("2026-10-31T05:00-04:00"), /^Good light 7:5\d to 8:/);
});

test("Ontario west of 90 degrees W keeps UTC-5 all year", () => {
  const kenora = { lat: 49.77, lng: -94.49 };
  assert.equal(
    goodLightLine({ ...kenora }, at("2027-06-21T03:00-05:00")),
    "Good light 5:10 to 6:01 AM local time",
  );
  // In winter that is the same clock time as Toronto's, so nothing needs saying.
  assert.equal(
    goodLightLine({ ...kenora }, at("2026-12-25T06:00-05:00")),
    "Good light 9:15 to 10:12 AM",
  );
  const thunderBay = goodLightLine({ lat: 48.38, lng: -89.25 }, at("2027-06-21T03:00-04:00"));
  assert.doesNotMatch(thunderBay, /local time/);
});

test("a window that crosses noon names both halves of the day", () => {
  const light = { startMs: at("2026-12-25T11:50-05:00"), endMs: at("2026-12-25T12:20-05:00") };
  const { times } = describeWindow(light, -79, at("2026-12-25T09:00-05:00"));
  assert.equal(times, "11:50 AM to 12:20 PM");
});

test("later days are named by weekday", () => {
  const now = at("2026-12-25T18:00-05:00");
  const days = goodLightWindows(LINDSAY.lat, LINDSAY.lng, now).map(
    (light) => describeWindow(light, LINDSAY.lng, now).day,
  );
  assert.deepEqual(days, ["tomorrow", "tomorrow", "Sunday", "Sunday"]);
});

test("a sighting without a position, or a sun that never fits, gives no line", () => {
  const now = at("2026-12-25T12:00Z");
  for (const alert of [{}, { lat: null, lng: null }, { lat: 80, lng: -80 }]) {
    assert.equal(nextGoodLight(alert, now), null);
    assert.equal(goodLightLine(alert, now), "");
  }
});

test("compass names", () => {
  assert.equal(compassName(0), "north");
  assert.equal(compassName(359), "north");
  assert.equal(compassName(127), "southeast");
  assert.equal(compassName(233), "southwest");
});
