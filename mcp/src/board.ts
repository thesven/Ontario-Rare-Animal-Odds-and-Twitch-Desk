/**
 * Reads the desk's shareable board copy and answers questions about it.
 *
 * The desk's Python Worker writes the copy to KV on every run (`src/twitch_desk/shareable.py`).
 * It already leaves out coordinates, exact report times and checklist counts, and this Worker
 * reads nothing else of the desk's.
 */

export const BOARD_KEY = "shareable:ca-on:v1";
export const BOARD_SCHEMA_VERSION = 1;

/** Parsing the copy is most of a request's CPU time, so each isolate keeps it this long. */
const KEEP_PARSED_MS = 2 * 60 * 1000;
/** The desk updates every 30 minutes, so a copy this old means several updates failed. */
const OLD_DATA_MS = 3 * 60 * 60 * 1000;
/** Percentage points the odds must move in a day to count as rising or fading. */
export const NOTABLE_MOVE = 5;

export type AnimalGroup = "birds" | "mammals" | "amphibians" | "insects";
export type RarityTier = "mega" | "notable" | "irruptive";
export type HardToFindReason = "owl" | "rarest tier" | "at-risk species";
export type ChangeKind = "new" | "rising" | "fading";

export interface Sighting {
  id: string;
  common_name: string;
  scientific_name: string;
  taxon_group: AnimalGroup;
  rarity_tier: RarityTier;
  is_threatened: boolean;
  corridor: string;
  county: string | null;
  place: string | null;
  is_private_location: boolean;
  refind_percent: number;
  american_odds: string;
  trend: "new" | "rising" | "fading" | "steady";
  recent_change: { percentage_points: number; over_hours: number } | null;
  last_reported: string;
  reasons: { reason: string; effect: string }[];
  weather: Record<string, unknown> | null;
  briefing: Record<string, unknown> | null;
  photo: { url: string; credit: string } | null;
  source: "ebird" | "inaturalist" | "ebird+inat";
  source_url: string | null;
}

export interface Board {
  schema_version: number;
  generated_at: string;
  corridors: string[];
  taxon_groups: string[];
  method: string;
  terms: string;
  sources: { name: string; url: string; used_for: string; terms: string }[];
  sightings: Sighting[];
}

/** The copy is missing, or is in a layout this version of the server does not know. */
export class BoardUnavailableError extends Error {}

let parsed: { board: Board; readAt: number } | undefined;

/** Return the newest board copy. The parsed copy is public data, so requests may share it. */
export async function loadBoard(kv: KVNamespace, now = Date.now()): Promise<Board> {
  if (parsed !== undefined && now - parsed.readAt < KEEP_PARSED_MS) return parsed.board;
  const board = await kv.get<Board>(BOARD_KEY, "json");
  if (board === null) throw new BoardUnavailableError("The board copy is missing from KV");
  if (board.schema_version !== BOARD_SCHEMA_VERSION || !Array.isArray(board.sightings)) {
    throw new BoardUnavailableError(`Unknown board schema version ${board.schema_version}`);
  }
  parsed = { board, readAt: now };
  return board;
}

export function isOld(board: Board, now = Date.now()): boolean {
  return now - Date.parse(board.generated_at) > OLD_DATA_MS;
}

// iNaturalist sometimes has no common name, so owls are also recognized by genus.
const OWL_NAME = /\bowl(et)?\b/i;
const OWL_GENUS =
  /^(Aegolius|Asio|Athene|Bubo|Glaucidium|Megascops|Psiloscops|Strix|Surnia|Tyto)\b/;

export function isOwl(sighting: Sighting): boolean {
  return (
    sighting.taxon_group === "birds" &&
    (OWL_NAME.test(sighting.common_name) || OWL_GENUS.test(sighting.scientific_name))
  );
}

/** Say why an animal counts as hard to find. An empty list means that it doesn't. */
export function hardToFindReasons(sighting: Sighting): HardToFindReason[] {
  const reasons: HardToFindReason[] = [];
  if (isOwl(sighting)) reasons.push("owl");
  if (sighting.rarity_tier === "mega") reasons.push("rarest tier");
  if (sighting.is_threatened) reasons.push("at-risk species");
  return reasons;
}

/** Say how a line changed in the last day, or return null when it held steady. */
export function changeKind(sighting: Sighting): ChangeKind | null {
  const change = sighting.recent_change;
  // The desk reports a change over less than 24 hours only when it has no older price, which
  // means the line joined the board within the day.
  if (change === null || change.over_hours < 24) return "new";
  if (change.percentage_points >= NOTABLE_MOVE) return "rising";
  if (change.percentage_points <= -NOTABLE_MOVE) return "fading";
  return null;
}

const byBestOdds = (a: Sighting, b: Sighting) => b.refind_percent - a.refind_percent;

function hardToFindRank(sighting: Sighting): number {
  return (
    (isOwl(sighting) ? 4 : 0) +
    (sighting.rarity_tier === "mega" ? 2 : 0) +
    (sighting.is_threatened ? 1 : 0)
  );
}

/** Owls first, then the rarest tier, then at-risk species; best odds first within each. */
export const byHardestToFind = (a: Sighting, b: Sighting) =>
  hardToFindRank(b) - hardToFindRank(a) || byBestOdds(a, b);

const FRESHNESS = ["within 2 hours", "within 6 hours", "within 18 hours", "within 36 hours"];

function freshnessRank(sighting: Sighting): number {
  const rank = FRESHNESS.indexOf(sighting.last_reported);
  return rank === -1 ? FRESHNESS.length : rank;
}

export const SORTS = {
  best_odds: byBestOdds,
  hardest_to_find: byHardestToFind,
  most_recent: (a: Sighting, b: Sighting) =>
    freshnessRank(a) - freshnessRank(b) || byBestOdds(a, b),
} as const;

/** Largest move first, in the direction that the kind describes. */
export function sortChanges(kind: ChangeKind, sightings: Sighting[]): Sighting[] {
  const move = (sighting: Sighting) => sighting.recent_change?.percentage_points ?? 0;
  if (kind === "new") return sightings.toSorted(byHardestToFind);
  return sightings.toSorted((a, b) => (kind === "rising" ? move(b) - move(a) : move(a) - move(b)));
}

const simplify = (text: string) =>
  text
    .normalize("NFKD")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, " ")
    .trim();

/** Match an animal by any part of its common or scientific name, ignoring case and hyphens. */
export function nameMatches(sighting: Sighting, wanted: string): boolean {
  const target = simplify(wanted);
  const names = [sighting.common_name, sighting.scientific_name];
  return target !== "" && names.some((name) => simplify(name).includes(target));
}

/** Return the corridors that a full or partial name fits, on whole words. */
export function matchCorridors(corridors: string[], wanted: string): string[] {
  const target = simplify(wanted);
  if (target === "") return [];
  const exact = corridors.filter((corridor) => simplify(corridor) === target);
  if (exact.length > 0) return exact;
  return corridors.filter((corridor) => ` ${simplify(corridor)} `.includes(` ${target} `));
}

/** The fields shown when several lines are listed together. */
export function summarize(sighting: Sighting) {
  const reasons = hardToFindReasons(sighting);
  return {
    id: sighting.id,
    animal: sighting.common_name,
    scientific_name: sighting.scientific_name,
    animal_group: sighting.taxon_group,
    rarity: sighting.rarity_tier,
    ...(reasons.length > 0 && { hard_to_find_because: reasons }),
    refind_percent: sighting.refind_percent,
    american_odds: sighting.american_odds,
    change: sighting.recent_change,
    last_reported: sighting.last_reported,
    corridor: sighting.corridor,
    county: sighting.county,
    place: sighting.place,
    ...(sighting.is_private_location && { private_location: true }),
    source: sighting.source,
    source_url: sighting.source_url,
  };
}
