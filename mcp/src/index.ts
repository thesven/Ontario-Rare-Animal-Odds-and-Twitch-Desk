/**
 * MCP server for the Ontario bird desk.
 *
 * Every request passes the same checks in order before the MCP library sees it: no key in the
 * address, not from a web page, a known key, and room under the limits.
 */

import { env } from "cloudflare:workers";
import { createMcpHandler, readRequestBody } from "@modelcontextprotocol/server";
import { HOW_TO_SEND, checkAccess, refuse, refuseKeyInUrl, refuseWebPage } from "./access.ts";
import { createServer } from "./server.ts";

const MAX_BODY_BYTES = 64 * 1024;

const handler = createMcpHandler(() => createServer(env.BOARD_KV, env.DESK_URL), {
  // The tools never change while the server runs, so there is nothing to subscribe to.
  maxSubscriptions: 0,
  maxRequestBodySize: MAX_BODY_BYTES,
  onerror: (error) => console.warn({ message: "mcp request problem", error: error.message }),
});

const WELCOME = `Ontario bird desk: MCP server

Refind odds for rare and notable wildlife in Ontario, for AI agents.
Point an MCP client at /mcp on this address with an "Authorization: Bearer" header holding your key.
Keys are free for non-commercial use and are handed out by the person who runs the desk.
`;

/** The method and tool of a request, for the log. Arguments are left out on purpose. */
function describe(body: unknown): { method?: string; tool?: string } {
  if (typeof body !== "object" || body === null || !("method" in body)) return {};
  const method = String(body.method).slice(0, 60);
  const params = "params" in body ? body.params : undefined;
  if (method !== "tools/call" || typeof params !== "object" || params === null) return { method };
  return "name" in params ? { method, tool: String(params.name).slice(0, 60) } : { method };
}

async function serveMcp(request: Request): Promise<Response> {
  const webPage = refuseWebPage(request);
  if (webPage !== undefined) return webPage;
  if (request.method !== "POST") {
    return refuse(405, "Send MCP requests with POST.", { Allow: "POST" });
  }

  const access = await checkAccess(request, env);
  if (!access.allowed) {
    console.log({ message: "refused", status: access.response.status });
    return access.response;
  }

  const body = await readRequestBody(request, MAX_BODY_BYTES);
  if (body.tooLarge) return refuse(413, "That request is too large.");
  let parsedBody: unknown;
  try {
    parsedBody = JSON.parse(body.text);
  } catch {
    return refuse(400, "The request isn't valid JSON.");
  }
  // One HTTP request counts once against the limits, so it may hold only one MCP message.
  if (Array.isArray(parsedBody))
    return refuse(400, "Send one MCP message per request, not a batch.");

  const response = await handler.fetch(request, { parsedBody });
  console.log({
    message: "request",
    status: response.status,
    key_id: access.keyId,
    ...describe(parsedBody),
  });
  return response;
}

export default {
  async fetch(request): Promise<Response> {
    const url = new URL(request.url);
    const leaked = refuseKeyInUrl(url);
    if (leaked !== undefined) return leaked;
    if (url.pathname === "/" && (request.method === "GET" || request.method === "HEAD")) {
      return new Response(WELCOME, { headers: { "Content-Type": "text/plain; charset=utf-8" } });
    }
    if (url.pathname !== "/mcp")
      return refuse(404, `Nothing here. The MCP server is at /mcp and needs a key. ${HOW_TO_SEND}`);
    try {
      return await serveMcp(request);
    } catch (error) {
      console.error({
        message: "request failed",
        error: error instanceof Error ? error.message : String(error),
      });
      return refuse(503, "The bird desk's MCP server has a problem. Try again in a minute.");
    }
  },
} satisfies ExportedHandler<Env>;
