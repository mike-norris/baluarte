import type { PickerOption, PickerSearch } from "./Picker";

/** How long a loaded list answers searches before it is loaded again. */
const FRESH_MS = 30_000;

/**
 * A picker search over a list small enough to load whole (tags, templates, baselines): loaded
 * once, kept for half a minute, and filtered here by value, label or detail, any case.
 */
export function listSearch(
  load: (signal: AbortSignal) => Promise<PickerOption[]>,
  shown = 20,
): PickerSearch {
  let cached: { at: number; options: Promise<PickerOption[]> } | null = null;
  return async (query, signal) => {
    if (cached === null || Date.now() - cached.at > FRESH_MS) {
      // The list outlives one search, so it is not tied to the search's signal.
      const options = load(new AbortController().signal);
      cached = { at: Date.now(), options };
      options.catch(() => {
        cached = null;
      });
    }
    const options = await cached.options;
    signal.throwIfAborted();
    const typed = query.trim().toLowerCase();
    const found = typed
      ? options.filter((option) =>
          [option.value, option.label, option.detail ?? ""].some((text) =>
            text.toLowerCase().includes(typed),
          ),
        )
      : options;
    return found.slice(0, shown);
  };
}
