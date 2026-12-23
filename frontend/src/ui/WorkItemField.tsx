import { useState } from "react";

import { getJson } from "../api/client";
import { Picker, type PickerOption, type PickerSearch } from "./Picker";

export type WorkItemKind = "project" | "epic" | "issue" | "merge_request";

interface WorkItem {
  kind: WorkItemKind;
  reference: string;
  title: string | null;
  container: string;
  state: string | null;
  /** The provider's type: Epic, or for an issue Issue, Task, Story and so on, when read. */
  type?: string | null;
}

const kindLabels: Record<WorkItemKind, string> = {
  project: "Project",
  epic: "Epic",
  issue: "Issue",
  merge_request: "Merge request",
};

/** The shape of a reference: group/project, with #12, !3, or group&5; words are not one. */
const REFERENCE = /^[A-Za-z0-9_.][A-Za-z0-9_./-]*?(?:[#!&]\d+)?$/;

function looksLikeReference(typed: string, projects: boolean): boolean {
  const numbered = /[#!&]\d+$/.test(typed);
  return REFERENCE.test(typed) && (numbered || (projects && typed.includes("/")));
}

/** "task" or "Task" as "Task"; the provider's words otherwise. */
function typeLabel(item: WorkItem): string {
  const type = item.type?.trim();
  return type ? type.charAt(0).toUpperCase() + type.slice(1) : kindLabels[item.kind];
}

/** A result as a choice: its title (or reference), then kind, reference and state. A project
 * shows its path, since its name alone may be shared by several. */
export function workItemOption(item: WorkItem): PickerOption {
  const titled = item.kind !== "project" && item.title !== null;
  const detail = [typeLabel(item), titled ? item.reference : null, item.state]
    .filter(Boolean)
    .join(" · ");
  return { value: item.reference, label: titled ? (item.title ?? "") : item.reference, detail };
}

/** Work items Baluarte has read, of these kinds, by title or reference. */
export function searchWorkItems(kinds: readonly WorkItemKind[]): PickerSearch {
  return async (query, signal) => {
    const params = new URLSearchParams();
    if (query) params.set("q", query);
    for (const kind of kinds) params.append("kind", kind);
    params.set("limit", "20");
    const found = await getJson<{ items: WorkItem[] }>(
      `/api/v1/work-items?${params.toString()}`,
      undefined,
      signal,
    );
    return found.items.map(workItemOption);
  };
}

/**
 * One project, epic, issue or merge request, found by its words; the form gets its reference.
 * A reference typed in full can still be used as it is, for work not read yet.
 */
export function WorkItemField({
  value,
  onChange,
  kinds,
  label = "Work item",
  hint,
  required,
}: {
  value: string;
  onChange: (reference: string) => void;
  kinds: readonly WorkItemKind[];
  label?: string;
  hint?: string | undefined;
  required?: boolean | undefined;
}) {
  const [search] = useState(() => searchWorkItems(kinds));
  // The chosen option, so its title stays on the chip; a value set from outside shows as is.
  const [chosen, setChosen] = useState<PickerOption | null>(null);
  const selected: PickerOption[] = value
    ? [chosen?.value === value ? chosen : { value, label: value }]
    : [];
  return (
    <Picker
      label={label}
      hint={hint}
      search={search}
      selected={selected}
      onChange={(options) => {
        const option = options[0] ?? null;
        setChosen(option);
        onChange(option?.value ?? "");
      }}
      allowNew="Use this reference as typed"
      acceptNew={(typed) => looksLikeReference(typed, kinds.includes("project"))}
      required={required}
    />
  );
}
