import assert from "node:assert/strict";
import { test } from "node:test";
import {
  type Board,
  byHardestToFind,
  changeKind,
  hardToFindReason,
  hasHardToFindMarks,
  isOld,
  matchCorridors,
  nameMatches,
  sortChanges,
} from "../src/board.ts";
import { CORRIDORS, sampleBoard, sampleSighting, unmarkedBoard } from "./sample-board.ts";

const hardestFirst = (board: Board) =>
  board.sightings
    .filter((sighting) => hardToFindReason(sighting) !== null)
    .sort(byHardestToFind)
    .map((sighting) => sighting.common_name);

test("the desk's mark decides, with owls first and then its order of reasons", () => {
  assert.deepEqual(hardestFirst(sampleBoard()), [
    "Bubo scandiacus",
    "Short-eared Owl",
    "Slaty-backed Gull",
    "Sample Bat",
  ]);
  const unmarkedByDesk = sampleSighting(1, { rarity_tier: "mega", is_threatened: true });
  assert.equal(hardToFindReason(unmarkedByDesk), null);
});

test("without the desk's mark every owl still shows, and moths named after owls don't", () => {
  assert.equal(hasHardToFindMarks(sampleBoard()), true);
  assert.equal(hasHardToFindMarks(unmarkedBoard()), false);
  assert.deepEqual(hardestFirst(unmarkedBoard()), ["Bubo scandiacus", "Short-eared Owl"]);
});

test("a line younger than a day is new, and small moves are not changes", () => {
  const withChange = (percentage_points: number, over_hours: number) =>
    changeKind(sampleSighting(1, { recent_change: { percentage_points, over_hours } }));
  assert.equal(changeKind(sampleSighting(1, { recent_change: null })), "new");
  assert.equal(withChange(-30, 23), "new");
  assert.equal(withChange(5, 24), "rising");
  assert.equal(withChange(-5, 24), "fading");
  assert.equal(withChange(4, 24), null);
  assert.equal(withChange(-4, 24), null);
});

test("the largest move comes first", () => {
  const lines = [-6, -20, -9].map((percentage_points, index) =>
    sampleSighting(index, { recent_change: { percentage_points, over_hours: 24 } }),
  );
  assert.deepEqual(
    sortChanges("fading", lines).map((line) => line.recent_change?.percentage_points),
    [-20, -9, -6],
  );
});

test("corridors match on whole words, so Eastern doesn't pick Northeastern", () => {
  assert.deepEqual(matchCorridors(CORRIDORS, "eastern ontario"), [
    "Ottawa Valley & Eastern Ontario",
  ]);
  assert.deepEqual(matchCorridors(CORRIDORS, "Niagara"), ["Hamilton & Niagara"]);
  assert.equal(matchCorridors(CORRIDORS, "ontario").length, 5);
  assert.deepEqual(matchCorridors(CORRIDORS, "Quebec"), []);
  assert.deepEqual(matchCorridors(CORRIDORS, " / "), []);
});

test("names match without hyphens or case", () => {
  const owl = sampleSighting(1, {
    common_name: "Short-eared Owl",
    scientific_name: "Asio flammeus",
  });
  assert.ok(nameMatches(owl, "short eared"));
  assert.ok(nameMatches(owl, "ASIO"));
  assert.ok(!nameMatches(owl, "snowy"));
  assert.ok(!nameMatches(owl, "?"));
});

test("a board that stopped updating counts as old", () => {
  const now = Date.now();
  const at = (hours: number) =>
    sampleBoard({ generated_at: new Date(now - hours * 3_600_000).toISOString() });
  assert.equal(isOld(at(1), now), false);
  assert.equal(isOld(at(4), now), true);
});
