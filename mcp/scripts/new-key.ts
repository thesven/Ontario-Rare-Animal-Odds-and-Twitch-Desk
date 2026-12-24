/**
 * Make a key for one person: node scripts/new-key.ts "Label"
 *
 * Prints the key once and the SQL that saves its hash. It touches no database itself, so the key
 * exists only on the screen of whoever runs it.
 */

import { pathToFileURL } from "node:url";
import { hashKey } from "../src/access.ts";

export const TERMS_VERSION = "trial-1";

export function makeKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(32));
  return `bird_${Buffer.from(bytes).toString("base64url")}`;
}

/** Return the SQL that saves a key's hash. Labels are limited to characters safe inside SQL. */
export async function saveKeySql(key: string, label: string, now = new Date()): Promise<string> {
  if (!/^[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}$/.test(label)) {
    throw new Error(
      "Use a label of up to 60 letters, digits, spaces, dots, dashes or underscores.",
    );
  }
  const values = [await hashKey(key), label, TERMS_VERSION, now.toISOString()];
  return `INSERT INTO api_keys (key_hash, label, terms_version, created_at) VALUES (${values.map((value) => `'${value}'`).join(", ")});`;
}

if (process.argv[1] !== undefined && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const key = makeKey();
    const sql = await saveKeySql(key, process.argv[2] ?? "");
    console.log(`Key, shown only this once. Give it to its owner privately:\n\n  ${key}\n`);
    console.log(`Save its hash by running this SQL on the key database:\n\n  ${sql}`);
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exitCode = 1;
  }
}
