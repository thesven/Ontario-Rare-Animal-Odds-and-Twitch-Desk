/**
 * Fill the placeholder KV and D1 IDs in wrangler.jsonc from build variables.
 *
 * The repo is public, so it holds no real IDs. This fails, which stops the build, unless both
 * real IDs are set and each placeholder appears exactly once.
 */

import { readFileSync, writeFileSync } from "node:fs";
import { pathToFileURL } from "node:url";

const IDS = [
  {
    variable: "BOARD_KV_ID",
    entry: (id: string) => `"id": "${id}"`,
    placeholder: "0".repeat(32),
    shape: /^[0-9a-f]{32}$/,
  },
  {
    variable: "MCP_KEYS_D1_ID",
    entry: (id: string) => `"database_id": "${id}"`,
    placeholder: "00000000-0000-0000-0000-000000000000",
    shape: /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/,
  },
];

export function fillIds(config: string, variables: Record<string, string | undefined>): string {
  let filled = config;
  for (const { variable, entry, placeholder, shape } of IDS) {
    const id = variables[variable]?.trim() ?? "";
    if (id === placeholder || !shape.test(id)) {
      throw new Error(`${variable} is missing or is not a valid ID`);
    }
    const parts = filled.split(entry(placeholder));
    if (parts.length !== 2) throw new Error(`Expected one placeholder for ${variable}`);
    filled = parts.join(entry(id));
  }
  return filled;
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const path = new URL("../wrangler.jsonc", import.meta.url);
  try {
    writeFileSync(path, fillIds(readFileSync(path, "utf8"), process.env));
    console.log("Filled the KV and D1 IDs in wrangler.jsonc");
  } catch (error) {
    console.error(`Not deploying: ${error instanceof Error ? error.message : error}`);
    process.exitCode = 1;
  }
}
