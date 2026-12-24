# Bird desk MCP server

A small, separate Cloudflare Worker that lets AI agents read the desk's board through the [Model Context Protocol](https://modelcontextprotocol.io). It is read-only and every caller needs a key.

It reads one thing: the shareable copy that the desk writes to KV on every run (`src/twitch_desk/shareable.py`). That copy has no coordinates, exact report times or checklist counts, and this server has no access to the desk's database.

## Tools

| Tool | What it gives |
|---|---|
| `find_animals` | Lines by name, corridor, animal group, rarity or odds, up to 25 at a time |
| `hard_to_find` | Every owl first, then strays, animals with few records, and winter wanderers |
| `get_line` | One line in full: odds, trend, reasons, weather, briefing, photo, source link |
| `what_changed` | New, rising and fading lines from the last day |
| `about_the_desk` | How the odds work, corridors, sources and terms |

The desk decides what counts as hard to find (`src/twitch_desk/rarity.py`) and marks it in the copy. If the mark is missing, `hard_to_find` lists the owls only and says so.

Every answer carries the board's update time, source credits, terms and a caution that the odds are probably too high.

## Keys and limits

- A key goes in the `Authorization: Bearer` header. A key in the web address is refused.
- The database holds a SHA-256 hash, a label, dates and the terms version. The key itself can't be recovered, so a lost key is replaced.
- Each key gets about 30 requests a minute and 500 a UTC day. All keys together get 10,000 a day. The daily numbers are `vars` in `wrangler.jsonc`. Connecting and listing tools count as requests too.

Make a key on your own computer, so nobody else sees it:

```bash
node scripts/new-key.ts "Label for this person"
```

It prints the key once, and the SQL that saves its hash. Run that SQL on the key database, in the D1 console or with `npx wrangler d1 execute KEYS_DB --remote --command "..."`. These work the same way and take effect on the next request:

```sql
-- See every key and today's use
SELECT id, label, created_at, revoked_at, requests FROM api_keys
LEFT JOIN daily_usage ON key_id = id AND day = date('now');

-- Turn one key off
UPDATE api_keys SET revoked_at = datetime('now') WHERE id = 1;

-- Turn the whole server off, or back on
UPDATE settings SET value = 'off' WHERE name = 'server';
UPDATE settings SET value = 'on' WHERE name = 'server';
```

## Connecting

Claude Code, for example:

```bash
claude mcp add --transport http bird-desk https://YOUR-ADDRESS/mcp --header "Authorization: Bearer YOUR-KEY"
```

Apps that can only sign in through a web page, such as ChatGPT and the Claude apps, can't use a key yet.

## Developing

Needs Node 22.18 or later. The tests run the Worker in Cloudflare's local runtime, with made-up sightings and keys made on the spot.

```bash
npm ci
npm run check   # types, then tests
```

`src/board.ts` describes the layout of the shareable copy. When `SHAREABLE_SCHEMA_VERSION` changes in the desk, update `src/board.ts` and deploy this Worker too. Until then it answers that the board isn't available.

## First deploy

Merging to `main` doesn't create or deploy this Worker. That takes these steps in Cloudflare, once:

1. Create a D1 database named `ontario-bird-desk-mcp-keys`.
2. Apply `migrations/` to it: `npx wrangler d1 migrations apply KEYS_DB --remote`, with its real ID in `wrangler.jsonc` locally. Don't commit the ID.
3. Create the Worker from this repository (**Workers & Pages → Create → Import a repository**) with:

   | Setting | Value |
   |---|---|
   | Project name | `ontario-bird-desk-mcp` |
   | Production branch | `main` |
   | Root directory | `mcp` |
   | Build command | `bash scripts/build.sh` |
   | Deploy command | `npx wrangler deploy` |
   | Build watch paths | `mcp/*` |
   | Build variable `BOARD_KV_ID` | ID of the desk's `BOARD_KV` namespace |
   | Build variable `MCP_KEYS_D1_ID` | ID of the new key database |

4. On the desk's own Worker, exclude `mcp/*` under **Settings → Build → Build watch paths**, so changes here don't rebuild the desk.
5. Make the first key.

It starts on a `workers.dev` address. A custom domain can be added later under **Settings → Domains & Routes**.
