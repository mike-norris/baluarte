import type { FindingFilters } from "../api/evaluations";
import { listFindings } from "../api/evaluations";
import { useLoad } from "../api/useLoad";
import { countText, SavedViews, type FilterChip, type ListView } from "../ui/ListViews";
import { readFindingFilters, writeFindingFilters } from "./filters";
import { findingStateLabels, outcomeLabels, severityLabels } from "./format";

/** A query in the order ``writeFindingFilters`` writes, so views compare with the URL. */
function normal(query: string): string {
  return writeFindingFilters(readFindingFilters(new URLSearchParams(query))).toString();
}

const VIEWS = [
  { label: "Open", query: normal("state=open") },
  { label: "Mine", query: normal("state=open&owner=me") },
  { label: "Overdue", query: normal("state=open&overdue=true") },
  { label: "Excepted", query: normal("state=excepted") },
  { label: "All", query: "" },
] as const;

function useCount(query: string, skip: boolean): string | undefined {
  const loaded = useLoad(`findings-view:${query}:${String(skip)}`, (signal) =>
    skip
      ? Promise.resolve(null)
      : listFindings(readFindingFilters(new URLSearchParams(query)), null, signal),
  );
  return loaded.data
    ? countText(loaded.data.items.length, loaded.data.next_after_id !== null)
    : undefined;
}

/** Open, Mine, Overdue, Excepted and All, with today's counts; no counts in the past. */
export function FindingViews({ filters, past }: { filters: FindingFilters; past: boolean }) {
  const counts = [
    useCount(VIEWS[0].query, past),
    useCount(VIEWS[1].query, past),
    useCount(VIEWS[2].query, past),
    useCount(VIEWS[3].query, past),
    useCount(VIEWS[4].query, past),
  ];
  const views: ListView[] = VIEWS.map((view, index) => ({ ...view, count: counts[index] }));
  return (
    <SavedViews
      path="/findings"
      label="Finding views"
      views={views}
      current={writeFindingFilters(filters).toString()}
    />
  );
}

function ownerText(owner: string): string {
  if (owner === "me") return "Owner: me";
  if (owner === "none") return "No owner";
  return `Owner: #${owner}`;
}

/** Each active filter as a chip that removes just that filter. */
export function findingChips(filters: FindingFilters, asOf: string | null): FilterChip[] {
  const without = (key: keyof FindingFilters): string => {
    const rest = Object.fromEntries(
      Object.entries(filters).filter(([name]) => name !== key),
    ) as FindingFilters;
    const query = writeFindingFilters(rest);
    if (asOf) query.set("as_of", asOf);
    const text = query.toString();
    return text ? `/findings?${text}` : "/findings";
  };
  const chips: FilterChip[] = [];
  const add = (key: keyof FindingFilters, label: string): void => {
    chips.push({ label, without: without(key) });
  };
  if (filters.state) add("state", `State: ${findingStateLabels[filters.state]}`);
  if (filters.outcome) add("outcome", `Outcome: ${outcomeLabels[filters.outcome]}`);
  if (filters.severity) {
    add("severity", `Severity: ${severityLabels[filters.severity] ?? filters.severity}`);
  }
  if (filters.project !== undefined) add("project", `Project #${String(filters.project)}`);
  if (filters.policy) add("policy", `Baseline: ${filters.policy}`);
  if (filters.rule) add("rule", `Rule: ${filters.rule}`);
  if (filters.rule_type) add("rule_type", `Rule type: ${filters.rule_type}`);
  if (filters.tag) add("tag", `Tag: ${filters.tag.replace(":", "=")}`);
  if (filters.overdue !== undefined) add("overdue", filters.overdue ? "Overdue" : "Not overdue");
  if (filters.owner) add("owner", ownerText(filters.owner));
  return chips;
}
