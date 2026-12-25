/** A made-up board in the layout that `src/twitch_desk/shareable.py` writes. */

import type { Board, Sighting } from "../src/board.ts";

export const CORRIDORS = [
  "Greater Toronto Area / York Region",
  "Hamilton & Niagara",
  "Southwestern Ontario",
  "Bruce-Grey & Huron-Waterloo",
  "Algonquin / Muskoka",
  "Kingston & Lake Ontario East",
  "Ottawa Valley & Eastern Ontario",
  "Northeastern Ontario",
  "Northwestern Ontario",
];

export function sampleSighting(number: number, changes: Partial<Sighting> = {}): Sighting {
  return {
    id: number.toString(16).padStart(12, "0"),
    common_name: `Sample Duck ${number}`,
    scientific_name: "Anas exempli",
    taxon_group: "birds",
    rarity_tier: "notable",
    hard_to_find: null,
    is_threatened: false,
    corridor: CORRIDORS[number % CORRIDORS.length] ?? "",
    county: "Sample County",
    place: `Sample Marsh ${number}`,
    is_private_location: false,
    refind_percent: 5 + (number % 90),
    american_odds: "+150",
    trend: "steady",
    is_new: false,
    recent_change: { percentage_points: 0, over_hours: 24 },
    last_reported: "within 18 hours",
    reasons: [{ reason: "Public hotspot", effect: "raises odds" }],
    weather: { temperature_c: -2, summary: "Overcast" },
    briefing: null,
    photo: null,
    source: "ebird",
    source_url: "https://ebird.org/hotspot/L0000000",
    ...changes,
  };
}

export const OWL_ID = "0000000000f1";
export const GENUS_OWL_ID = "0000000000f2-2";

/** The same board as the desk wrote it before it marked hard-to-find animals. */
export function unmarkedBoard(): Board {
  const board = sampleBoard();
  return {
    ...board,
    sightings: board.sightings.map(({ hard_to_find: _mark, ...sighting }) => sighting),
  };
}

export function sampleBoard(changes: Partial<Board> = {}): Board {
  return {
    schema_version: 1,
    generated_at: new Date().toISOString(),
    corridors: CORRIDORS,
    taxon_groups: ["birds", "mammals", "amphibians", "insects"],
    method: "Refind odds are the desk's own estimate.",
    terms: "Non-commercial use only. Keep the source credits and links with anything you pass on.",
    sources: [
      {
        name: "eBird, Cornell Lab of Ornithology",
        url: "https://ebird.org",
        used_for: "Notable bird reports",
        terms: "https://www.birds.cornell.edu/home/ebird-api-terms-of-use/",
      },
    ],
    sightings: [
      ...Array.from({ length: 40 }, (_, index) => sampleSighting(index + 1)),
      sampleSighting(100, {
        common_name: "Slaty-backed Gull",
        hard_to_find: "stray",
        rarity_tier: "mega",
        refind_percent: 80,
      }),
      sampleSighting(101, {
        common_name: "Trumpeter Swan",
        is_threatened: true,
        refind_percent: 90,
      }),
      sampleSighting(102, {
        common_name: "Sample Bat",
        hard_to_find: "few_records",
        taxon_group: "mammals",
        is_new: true,
        recent_change: { percentage_points: 0, over_hours: 3 },
      }),
      sampleSighting(103, { recent_change: { percentage_points: 12, over_hours: 24 } }),
      sampleSighting(104, { recent_change: { percentage_points: -20, over_hours: 24 } }),
      sampleSighting(105, { recent_change: { percentage_points: -6, over_hours: 24 } }),
      sampleSighting(0, {
        id: OWL_ID,
        common_name: "Short-eared Owl",
        hard_to_find: "owl",
        scientific_name: "Asio flammeus",
        refind_percent: 20,
        corridor: "Hamilton & Niagara",
        briefing: { ai_written: true, headline: "Sample headline" },
      }),
      sampleSighting(0, {
        id: GENUS_OWL_ID,
        common_name: "Bubo scandiacus",
        hard_to_find: "owl",
        scientific_name: "Bubo scandiacus",
        refind_percent: 60,
        place: null,
        is_private_location: true,
      }),
      sampleSighting(106, {
        common_name: "Owl Moth",
        scientific_name: "Brahmaea exempli",
        taxon_group: "insects",
      }),
    ],
    ...changes,
  };
}
