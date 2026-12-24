import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { makeKey, saveKeySql } from "../scripts/new-key.ts";
import { fillIds } from "../scripts/set-ids.ts";
import { KEY_PATTERN, hashKey } from "../src/access.ts";

const config = readFileSync(new URL("../wrangler.jsonc", import.meta.url), "utf8");
const ids = {
  BOARD_KV_ID: "a".repeat(32),
  MCP_KEYS_D1_ID: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
};

test("new keys have the accepted shape and never repeat", () => {
  const keys = new Set(Array.from({ length: 50 }, makeKey));
  assert.equal(keys.size, 50);
  for (const key of keys) assert.match(key, KEY_PATTERN);
});

test("the SQL holds the hash and never the key", async () => {
  const key = makeKey();
  const sql = await saveKeySql(key, "Sample tester");
  assert.ok(sql.includes(await hashKey(key)));
  assert.ok(!sql.includes(key) && !sql.includes(key.slice(5)));
});

test("labels that could break out of the SQL are refused", async () => {
  for (const label of ["", "x'); DROP TABLE api_keys; --", "a".repeat(61)]) {
    await assert.rejects(saveKeySql(makeKey(), label));
  }
});

test("both IDs are filled in, and a missing or placeholder ID stops the build", () => {
  const filled = fillIds(config, ids);
  assert.ok(filled.includes(ids.BOARD_KV_ID) && filled.includes(ids.MCP_KEYS_D1_ID));
  assert.throws(() => fillIds(config, { ...ids, BOARD_KV_ID: undefined }), /BOARD_KV_ID/);
  assert.throws(() => fillIds(config, { ...ids, BOARD_KV_ID: "0".repeat(32) }), /BOARD_KV_ID/);
  assert.throws(() => fillIds(filled, ids), /placeholder/);
});

test("the repo holds placeholder IDs only", () => {
  assert.match(config, /"id": "0{32}"/);
  assert.match(config, /"database_id": "00000000-0000-0000-0000-000000000000"/);
});
