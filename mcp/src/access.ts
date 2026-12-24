/** Decides who may use the server: origin, key, off switch and limits. */

/** `bird_` and 32 random bytes in base64url, as `scripts/new-key.ts` makes them. */
export const KEY_PATTERN = /^bird_[A-Za-z0-9_-]{43}$/;
const KEY_ANYWHERE = /bird_[A-Za-z0-9_-]{43}/;
const KEY_PARAMETERS = /^(access[_-]?token|api[_-]?key|authorization|auth|bearer|key|token)$/i;

export const HOW_TO_SEND =
  'Send it in the "Authorization: Bearer" header, never in the web address.';
const HOW_TO_GET =
  "Keys are free for non-commercial use and are handed out by the person who runs the desk.";

export type Access = { allowed: true; keyId: number } | { allowed: false; response: Response };

/** Answer in JSON-RPC form, so MCP clients can show the message. */
export function refuse(status: number, message: string, headers: HeadersInit = {}): Response {
  const response = Response.json(
    { jsonrpc: "2.0", id: null, error: { code: -32000, message } },
    { status, headers },
  );
  response.headers.set("Cache-Control", "no-store");
  return response;
}

const refuseKey = (message: string): Access => ({
  allowed: false,
  response: refuse(401, `${message} ${HOW_TO_GET} ${HOW_TO_SEND}`, {
    "WWW-Authenticate": 'Bearer realm="Ontario bird desk"',
  }),
});

/** Refuse any request that carries a key in its address, where logs and history would keep it. */
export function refuseKeyInUrl(url: URL): Response | undefined {
  const named = [...url.searchParams.keys()].some((name) => KEY_PARAMETERS.test(name));
  if (!named && !KEY_ANYWHERE.test(url.href)) return undefined;
  return refuse(
    400,
    `A key in a web address can leak, so it isn't accepted. ${HOW_TO_SEND} Ask for a new key if you sent a real one this way.`,
  );
}

/**
 * Refuse calls made by web pages, as the MCP specification asks of servers that serve none.
 *
 * Command-line and server clients send no Origin. Desktop apps built on web technology may send
 * one with their own scheme, which no website can do.
 */
export function refuseWebPage(request: Request): Response | undefined {
  const origin = request.headers.get("Origin");
  if (origin === null) return undefined;
  if (URL.canParse(origin) && !/^https?:$/.test(new URL(origin).protocol)) return undefined;
  return refuse(403, "Web pages can't call this server. Use an MCP client.");
}

/** Keys are 256 random bits, so a plain SHA-256 is enough to make the stored value one-way. */
export async function hashKey(key: string): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(key));
  return [...new Uint8Array(digest)].map((byte) => byte.toString(16).padStart(2, "0")).join("");
}

function secondsUntilUtcMidnight(now: Date): number {
  const midnight = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + 1);
  return Math.max(1, Math.ceil((midnight - now.getTime()) / 1000));
}

/** Read a limit from the configuration. A mistake there refuses requests rather than allowing all. */
function limitFrom(value: string): number {
  const limit = Number(value);
  return Number.isInteger(limit) && limit >= 0 ? limit : 0;
}

// Checks and counts in one statement, so requests that arrive together can't slip past a limit.
// It writes one row when the request is allowed and none when it isn't.
const COUNT_REQUEST = `
INSERT INTO daily_usage (day, key_id, requests)
SELECT ?1, k.id, 1 FROM api_keys AS k
WHERE k.key_hash = ?2 AND k.revoked_at IS NULL
  AND (SELECT value FROM settings WHERE name = 'server') = 'on'
  AND COALESCE((SELECT requests FROM daily_usage WHERE day = ?1 AND key_id = k.id), 0) < ?3
  AND (SELECT COALESCE(SUM(requests), 0) FROM daily_usage WHERE day = ?1) < ?4
ON CONFLICT (day, key_id) DO UPDATE SET requests = requests + 1
RETURNING key_id`;

const WHY_REFUSED = `
SELECT
  (SELECT value FROM settings WHERE name = 'server') AS server,
  (SELECT COUNT(*) FROM api_keys WHERE key_hash = ?2) AS known,
  (SELECT revoked_at FROM api_keys WHERE key_hash = ?2) AS revoked_at,
  COALESCE((
    SELECT u.requests FROM daily_usage AS u JOIN api_keys AS k ON k.id = u.key_id
    WHERE u.day = ?1 AND k.key_hash = ?2
  ), 0) AS requests`;

interface Refusal {
  server: string | null;
  known: number;
  revoked_at: string | null;
  requests: number;
}

/** Check the key and every limit, and count the request against the day's allowance. */
export async function checkAccess(request: Request, env: Env, now = new Date()): Promise<Access> {
  const header = request.headers.get("Authorization");
  if (header === null) return refuseKey("This server needs a key.");
  const key = /^Bearer +(\S+)$/i.exec(header.trim())?.[1] ?? "";
  if (!KEY_PATTERN.test(key)) return refuseKey("That isn't a valid key.");

  const hash = await hashKey(key);
  const { success } = await env.KEY_RATE_LIMIT.limit({ key: hash });
  if (!success) {
    return {
      allowed: false,
      response: refuse(429, "Too many requests in a minute. Wait a minute and try again.", {
        "Retry-After": "60",
      }),
    };
  }

  const day = now.toISOString().slice(0, 10);
  const perKey = limitFrom(env.DAILY_REQUESTS_PER_KEY);
  const allKeys = limitFrom(env.DAILY_REQUESTS_ALL_KEYS);
  const counted = await env.KEYS_DB.prepare(COUNT_REQUEST)
    .bind(day, hash, perKey, allKeys)
    .first<{ key_id: number }>();
  if (counted !== null) return { allowed: true, keyId: counted.key_id };

  const why = await env.KEYS_DB.prepare(WHY_REFUSED).bind(day, hash).first<Refusal>();
  if (why?.server !== "on") {
    return {
      allowed: false,
      response: refuse(503, "The bird desk's MCP server is switched off right now."),
    };
  }
  if (why.known === 0) return refuseKey("That key isn't known.");
  if (why.revoked_at !== null) return refuseKey("That key has been turned off.");
  const whose = why.requests >= perKey ? "This key has" : "All keys together have";
  return {
    allowed: false,
    response: refuse(429, `${whose} used up today's requests. They start again at midnight UTC.`, {
      "Retry-After": String(secondsUntilUtcMidnight(now)),
    }),
  };
}
