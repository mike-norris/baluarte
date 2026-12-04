import { useState } from "react";

import { listFindings, type Finding } from "../api/evaluations";
import { Picker, type PickerOption, type PickerSearch } from "../ui/Picker";

/** How many pages of open, failing findings a search reads before it stops. */
const PAGES = 4;

function option(finding: Finding): PickerOption {
  return {
    value: String(finding.id),
    label: `#${String(finding.id)} ${finding.rule_id}`,
    detail: `${finding.project.path} · ${finding.severity}`,
  };
}

/** Open, failing findings, the ones a plan can fix, read once and then matched as typed. */
function findingSearch(): PickerSearch {
  let loaded: Promise<Finding[]> | null = null;
  async function load(signal: AbortSignal): Promise<Finding[]> {
    const found: Finding[] = [];
    let after: number | null = null;
    for (let page = 0; page < PAGES; page += 1) {
      const answer = await listFindings({ state: "open", outcome: "fail" }, after, signal);
      found.push(...answer.items);
      if (answer.next_after_id === null) break;
      after = answer.next_after_id;
    }
    return found;
  }
  return async (query, signal) => {
    loaded ??= load(signal).catch((error: unknown) => {
      loaded = null;
      throw error;
    });
    const words = query.toLowerCase().replace(/^#/, "").split(/\s+/).filter(Boolean);
    return (await loaded)
      .filter((finding) => {
        const text = `${String(finding.id)} ${finding.rule_id} ${finding.project.path}`;
        return words.every((word) => text.toLowerCase().includes(word));
      })
      .slice(0, 20)
      .map(option);
  };
}

/** Findings for a remediation plan, chosen by rule and project; a number can still be typed. */
export function FindingsField({ name, initial }: { name: string; initial: number[] }) {
  const [search] = useState(findingSearch);
  const [selected, setSelected] = useState<PickerOption[]>(() =>
    initial.map((id) => ({ value: String(id), label: `Finding #${String(id)}` })),
  );
  return (
    <Picker
      label="Findings"
      hint="Find an open, failing finding by its rule or project. Leave empty to use the filters below."
      name={name}
      multiple
      search={search}
      selected={selected}
      onChange={(next) => {
        setSelected(next.map((chosen) => ({ ...chosen, value: chosen.value.replace(/^#/, "") })));
      }}
      allowNew="Use this finding number"
      acceptNew={(typed) => /^#?\d+$/.test(typed.trim())}
    />
  );
}
