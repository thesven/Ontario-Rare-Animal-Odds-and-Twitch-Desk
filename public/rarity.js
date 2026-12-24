/** Badge wording for each `hard_to_find` reason that the board snapshot can carry. */
export const HARD_TO_FIND_LABELS = {
  owl: "Owl",
  stray: "Rare visitor",
  few_records: "Few records",
  winter_wanderer: "Winter wanderer",
};

const REASON_ORDER = Object.keys(HARD_TO_FIND_LABELS);

/** Owls first, then in the order of the labels above; best odds first within each. */
export function sortHardToFind(alerts) {
  return alerts.toSorted(
    (a, b) =>
      REASON_ORDER.indexOf(a.hard_to_find) - REASON_ORDER.indexOf(b.hard_to_find) ||
      b.refind_probability - a.refind_probability,
  );
}
