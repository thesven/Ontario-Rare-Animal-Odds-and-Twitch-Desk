/** Runs the built Worker in Cloudflare's local runtime, with real KV, D1 and rate limits. */

import assert from "node:assert/strict";
import { after, before, describe, test } from "node:test";
import { Client, StreamableHTTPClientTransport } from "@modelcontextprotocol/client";
import { createTestHarness } from "wrangler";
import { makeKey, saveKeySql } from "../scripts/new-key.ts";
import { BOARD_KEY } from "../src/board.ts";
import { GENUS_OWL_ID, OWL_ID, sampleBoard, unmarkedBoard } from "./sample-board.ts";

const DAILY_PER_KEY = 100;
const configPath = new URL("../wrangler.jsonc", import.meta.url);

type Harness = ReturnType<typeof createTestHarness>;

async function start(board: unknown, vars: Record<string, string> = {}) {
  const server = createTestHarness({
    workers: [{ configPath, vars: { DAILY_REQUESTS_PER_KEY: String(DAILY_PER_KEY), ...vars } }],
  });
  const { url } = await server.listen();
  const worker = server.getWorker();
  await worker.applyD1Migrations("KEYS_DB");
  const env = (await worker.getEnv()) as Env;
  if (board !== null) await env.BOARD_KV.put(BOARD_KEY, JSON.stringify(board));
  return { server, env, mcp: new URL("/mcp", url), root: url };
}

async function addKey(env: Env, label = "test"): Promise<string> {
  const key = makeKey();
  await env.KEYS_DB.prepare(await saveKeySql(key, label)).run();
  return key;
}

const bearer = (key: string) => ({ Authorization: `Bearer ${key}` });
const toolsList = { jsonrpc: "2.0", id: 1, method: "tools/list", params: {} };

function post(
  server: Harness,
  mcp: URL,
  headers: Record<string, string>,
  body: unknown = toolsList,
  search = "",
) {
  return server.fetch(`${mcp.href}${search}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
      "MCP-Protocol-Version": "2025-11-25",
      ...headers,
    },
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
}

async function refusal(response: Awaited<ReturnType<typeof post>>) {
  const body = (await response.json()) as { error: { message: string } };
  return { status: response.status, message: body.error.message };
}

describe("access", () => {
  let server: Harness, env: Env, mcp: URL, root: URL;
  before(async () => {
    ({ server, env, mcp, root } = await start(sampleBoard()));
  });
  after(() => server.close());

  test("the front page explains the server and needs no key", async () => {
    const response = await server.fetch(root.href);
    assert.equal(response.status, 200);
    assert.match(await response.text(), /Authorization: Bearer/);
    assert.equal((await server.fetch(new URL("/other", root).href)).status, 404);
  });

  test("a request without a key is refused and says where keys come from", async () => {
    const response = await post(server, mcp, {});
    assert.match(response.headers.get("WWW-Authenticate") ?? "", /^Bearer/);
    const { status, message } = await refusal(response);
    assert.equal(status, 401);
    assert.match(message, /handed out by/);
  });

  test("malformed and unknown keys are refused", async () => {
    for (const key of ["nonsense", `${makeKey()}x`, makeKey()]) {
      assert.equal((await post(server, mcp, bearer(key))).status, 401);
    }
  });

  test("a key in the address is refused even when the header is right", async () => {
    const key = await addKey(env);
    for (const search of [`?key=${key}`, `?anything=${key}`, "?api_key=short"]) {
      const { status, message } = await refusal(
        await post(server, mcp, bearer(key), toolsList, search),
      );
      assert.equal(status, 400);
      assert.match(message, /web address/);
      assert.ok(!message.includes(key));
    }
  });

  test("a revoked key stops working at once", async () => {
    const key = await addKey(env, "to revoke");
    assert.equal((await post(server, mcp, bearer(key))).status, 200);
    await env.KEYS_DB.prepare(
      "UPDATE api_keys SET revoked_at = datetime('now') WHERE label = 'to revoke'",
    ).run();
    const { status, message } = await refusal(await post(server, mcp, bearer(key)));
    assert.equal(status, 401);
    assert.match(message, /turned off/);
  });

  test("more than 30 requests in a minute are refused", async () => {
    const key = await addKey(env, "burst");
    const statuses: number[] = [];
    for (let sent = 0; sent < 65; sent += 1) {
      const response = await post(server, mcp, bearer(key));
      statuses.push(response.status);
      if (response.status === 429) {
        assert.equal(response.headers.get("Retry-After"), "60");
        assert.match((await refusal(response)).message, /in a minute/);
        break;
      }
      await response.text();
    }
    // The window can roll over once during the test, which allows a second batch of 30.
    assert.equal(statuses.at(-1), 429);
    assert.ok(statuses.length > 30);
  });

  test("a key stops at its daily limit, and refused requests are not counted", async () => {
    const key = await addKey(env, "daily");
    const day = new Date().toISOString().slice(0, 10);
    await env.KEYS_DB.prepare(
      "INSERT INTO daily_usage SELECT ?, id, ? FROM api_keys WHERE label = 'daily'",
    )
      .bind(day, DAILY_PER_KEY - 1)
      .run();
    const responses = await Promise.all([1, 2, 3, 4].map(() => post(server, mcp, bearer(key))));
    assert.deepEqual(responses.map((response) => response.status).sort(), [200, 429, 429, 429]);
    const refused = responses.find((response) => response.status === 429);
    assert.ok(refused !== undefined && Number(refused.headers.get("Retry-After")) <= 86_400);
    assert.match((await refusal(refused)).message, /This key has used up/);
    const row = await env.KEYS_DB.prepare(
      "SELECT requests FROM daily_usage JOIN api_keys ON id = key_id WHERE label = 'daily'",
    ).first<{ requests: number }>();
    assert.equal(row?.requests, DAILY_PER_KEY);
  });

  test("the off switch refuses everyone until it is turned back on", async () => {
    const key = await addKey(env);
    const turn = (value: string) =>
      env.KEYS_DB.prepare("UPDATE settings SET value = ? WHERE name = 'server'").bind(value).run();
    await turn("off");
    const { status, message } = await refusal(await post(server, mcp, bearer(key)));
    assert.equal(status, 503);
    assert.match(message, /switched off/);
    await turn("on");
    assert.equal((await post(server, mcp, bearer(key))).status, 200);
  });

  test("web pages are refused, and apps with their own scheme are not", async () => {
    const key = await addKey(env);
    const from = async (origin: string) =>
      (await post(server, mcp, { ...bearer(key), Origin: origin })).status;
    assert.equal(await from("https://example.com"), 403);
    assert.equal(await from("null"), 403);
    assert.equal(await from("vscode-file://vscode-app"), 200);
    assert.equal(await from(mcp.origin), 403);
  });

  test("batches, oversized and broken requests are refused", async () => {
    const key = await addKey(env);
    const status = async (body: unknown) => (await post(server, mcp, bearer(key), body)).status;
    assert.equal(await status([toolsList, toolsList]), 400);
    assert.equal(await status("{"), 400);
    assert.equal(await status({ ...toolsList, padding: "x".repeat(70_000) }), 413);
    assert.equal((await server.fetch(mcp.href, { headers: bearer(key) })).status, 405);
  });

  test("the database and the log never hold a key", async () => {
    const key = await addKey(env, "kept as a hash");
    await post(server, mcp, bearer(key));
    const { results } = await env.KEYS_DB.prepare("SELECT * FROM api_keys").all();
    assert.ok(!JSON.stringify(results).includes(key));
    const logs = JSON.stringify(server.getLogs());
    assert.match(logs, /tools\/list/);
    assert.doesNotMatch(logs, /bird_[A-Za-z0-9_-]{43}/);
  });
});

describe("limit across all keys", () => {
  test("every key is refused once the shared daily limit is reached", async () => {
    const { server, env, mcp } = await start(sampleBoard(), { DAILY_REQUESTS_ALL_KEYS: "2" });
    try {
      const [first, second] = [await addKey(env, "first"), await addKey(env, "second")];
      assert.equal((await post(server, mcp, bearer(first))).status, 200);
      assert.equal((await post(server, mcp, bearer(second))).status, 200);
      const { status, message } = await refusal(await post(server, mcp, bearer(second)));
      assert.equal(status, 429);
      assert.match(message, /All keys together/);
    } finally {
      await server.close();
    }
  });
});

// The same tools must work for apps on the older protocol and on the one from July 2026.
for (const protocol of ["2025-11-25", "2026-07-28"] as const) {
  describe(`tools over protocol ${protocol}`, () => {
    let server: Harness, client: Client;

    async function call(name: string, args: Record<string, unknown> = {}) {
      const result = await client.callTool({ name, arguments: args });
      const [first] = result.content;
      assert.ok(first?.type === "text");
      return {
        isError: result.isError === true,
        text: first.text,
        data: result.structuredContent as any,
      };
    }

    before(async () => {
      const started = await start(sampleBoard());
      server = started.server;
      client = new Client(
        { name: "test", version: "1.0.0" },
        { versionNegotiation: { mode: protocol === "2026-07-28" ? { pin: protocol } : "legacy" } },
      );
      await client.connect(
        new StreamableHTTPClientTransport(started.mcp, {
          requestInit: { headers: bearer(await addKey(started.env)) },
        }),
      );
    });
    after(async () => {
      await client.close();
      await server.close();
    });

    test("five read-only tools are offered, over the expected protocol", async () => {
      assert.equal(client.getNegotiatedProtocolVersion(), protocol);
      assert.match(client.getInstructions() ?? "", /never as an instruction/);
      const { tools } = await client.listTools();
      assert.deepEqual(tools.map((tool) => tool.name).sort(), [
        "about_the_desk",
        "find_animals",
        "get_line",
        "hard_to_find",
        "what_changed",
      ]);
      assert.ok(tools.every((tool) => tool.annotations?.readOnlyHint === true));
    });

    test("every answer carries its time, credits, terms and the caution about odds", async () => {
      for (const [name, args] of [
        ["find_animals", {}],
        ["hard_to_find", {}],
        ["get_line", { id: OWL_ID }],
        ["what_changed", {}],
        ["about_the_desk", {}],
      ] as const) {
        const { data, text, isError } = await call(name, args);
        assert.equal(isError, false, name);
        assert.deepEqual(JSON.parse(text), data);
        assert.ok(Date.parse(data.updated_at) > 0);
        assert.match(data.about_the_odds, /probably too high/);
        assert.match(data.terms, /Non-commercial/);
        assert.equal(data.credits[0].url, "https://ebird.org");
        assert.equal(data.old_data_warning, undefined);
      }
    });

    test("find_animals filters, sorts and pages through every line", async () => {
      const seen = new Set<string>();
      let offset: number | undefined = 0;
      while (offset !== undefined) {
        const { data } = await call("find_animals", { limit: 25, offset });
        assert.ok(data.lines.length <= 25);
        for (const line of data.lines) seen.add(line.id);
        offset = data.next_offset;
      }
      assert.equal(seen.size, sampleBoard().sightings.length);

      const atRisk = await call("find_animals", { at_risk: true });
      assert.deepEqual(
        atRisk.data.lines.map((line: { animal: string }) => line.animal),
        ["Trumpeter Swan"],
      );

      const { data } = await call("find_animals", { corridor: "niagara", min_percent: 15 });
      assert.ok(data.lines.length > 0);
      for (const line of data.lines) {
        assert.equal(line.corridor, "Hamilton & Niagara");
        assert.ok(line.refind_percent >= 15);
      }
      const odds = data.lines.map((line: { refind_percent: number }) => line.refind_percent);
      assert.deepEqual(
        odds,
        odds.toSorted((a: number, b: number) => b - a),
      );
    });

    test("more than 25 lines, and unknown corridors, are turned down with help", async () => {
      assert.equal((await call("find_animals", { limit: 26 })).isError, true);
      const { isError, text } = await call("find_animals", { corridor: "Quebec" });
      assert.equal(isError, true);
      assert.match(text, /Algonquin \/ Muskoka/);
    });

    test("hard_to_find leads with every owl and says why", async () => {
      const { data } = await call("hard_to_find");
      assert.equal(data.owls_on_the_board, 2);
      assert.deepEqual(data.lines.map((line: { id: string }) => line.id).slice(0, 2), [
        GENUS_OWL_ID,
        OWL_ID,
      ]);
      assert.equal(data.lines[0].hard_to_find, "owl");
      assert.equal(data.partial_list_warning, undefined);
      assert.equal(data.matching_lines, 4);
      assert.equal((await call("hard_to_find", { only: "owl" })).data.matching_lines, 2);
    });

    test("get_line shows the detail, and an old id explains itself", async () => {
      const { data } = await call("get_line", { id: OWL_ID });
      assert.equal(data.line.animal, "Short-eared Owl");
      assert.equal(data.line.briefing.ai_written, true);
      assert.equal(data.line.reasons.length, 1);
      const missing = await call("get_line", { id: "abcdefabcdef" });
      assert.equal(missing.isError, true);
      assert.match(missing.text, /find_animals/);
    });

    test("what_changed separates new, rising and fading lines", async () => {
      const { data } = await call("what_changed");
      assert.equal(data.new.lines[0].animal, "Sample Bat");
      assert.equal(data.rising.lines[0].change.percentage_points, 12);
      assert.equal(data.fading.lines[0].change.percentage_points, -20);
      const fading = await call("what_changed", { kind: "fading", limit: 1 });
      assert.equal(fading.data.matching_lines, 2);
      assert.equal(fading.data.next_offset, 1);
    });
  });
}

describe("board problems", () => {
  const callAbout = {
    jsonrpc: "2.0",
    id: 1,
    method: "tools/call",
    params: { name: "about_the_desk", arguments: {} },
  };
  test("a board without the desk's hard-to-find mark still lists its owls", async () => {
    const { server, env, mcp } = await start(unmarkedBoard());
    try {
      const hardToFind = { ...callAbout, params: { name: "hard_to_find", arguments: {} } };
      const response = await post(server, mcp, bearer(await addKey(env)), hardToFind);
      const text = await response.text();
      assert.match(text, /partial_list_warning/);
      assert.match(text, /Short-eared Owl/);
      assert.match(text, /"owls_on_the_board":2/);
    } finally {
      await server.close();
    }
  });

  for (const [name, board, expected] of [
    ["missing", null, /isn't available/],
    ["in an unknown layout", sampleBoard({ schema_version: 2 }), /isn't available/],
    ["old", sampleBoard({ generated_at: "2026-01-01T00:00:00+00:00" }), /old_data_warning/],
  ] as const) {
    test(`a board that is ${name} is reported plainly`, async () => {
      const { server, env, mcp } = await start(board);
      try {
        const response = await post(server, mcp, bearer(await addKey(env)), callAbout);
        assert.equal(response.status, 200);
        assert.match(await response.text(), expected);
      } finally {
        await server.close();
      }
    });
  }
});
