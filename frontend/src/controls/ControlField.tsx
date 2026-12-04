import { useMemo } from "react";

import { getJson } from "../api/client";
import type { FrameworkId } from "../api/controls";
import { Picker, type PickerOption, type PickerSearch } from "../ui/Picker";

interface ControlMatches {
  framework: FrameworkId;
  version: string;
  items: { control_id: string; title: string; area: string }[];
}

/** Controls of the framework's current version whose ID or title contains what was typed. */
export function searchControls(framework: FrameworkId): PickerSearch {
  return async (query, signal) => {
    const found = await getJson<ControlMatches>(
      "/api/v1/framework-controls",
      { framework, q: query || null, limit: 20 },
      signal,
    );
    return found.items.map((control) => ({
      value: control.control_id,
      label: control.control_id,
      detail: control.title,
    }));
  };
}

/**
 * One control of the chosen framework, by ID or title. Without a framework there is nothing to
 * choose from, so the field waits for one; choosing another framework clears the control.
 */
export function ControlField({
  framework,
  value,
  onChange,
  name,
  label = "Control",
  hint,
}: {
  framework: FrameworkId | "";
  value: string;
  onChange: (controlId: string) => void;
  name?: string;
  label?: string;
  hint?: string | undefined;
}) {
  const search = useMemo(() => (framework ? searchControls(framework) : null), [framework]);
  const selected: PickerOption[] = value ? [{ value, label: value }] : [];
  return (
    <Picker
      // A new framework starts a new search.
      key={framework}
      label={label}
      hint={framework ? hint : "Choose a framework first."}
      search={search ?? (() => Promise.resolve([]))}
      selected={selected}
      onChange={(chosen) => {
        onChange(chosen[0]?.value ?? "");
      }}
      disabled={!framework}
      {...(name ? { name } : {})}
    />
  );
}
