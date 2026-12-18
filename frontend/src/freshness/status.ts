import type { FreshnessReport } from "../api/gitlab";

/**
 * Every status a freshness signal can show. ``unknown`` means the status could not be read,
 * which is never treated as current; ``checking`` is the first load only.
 */
export type SignalStatus = FreshnessReport["status"] | "unknown" | "checking";

/** Worst first; the overall status of several signals is the first one present. */
const severity: readonly SignalStatus[] = [
  "failed",
  "unknown",
  "never",
  "stale",
  "not_configured",
  "partial",
  "checking",
  "fresh",
];

export function worst(statuses: readonly SignalStatus[]): SignalStatus {
  return statuses.reduce<SignalStatus>(
    (current, status) => (severity.indexOf(status) < severity.indexOf(current) ? status : current),
    "fresh",
  );
}

/** "failed" and "stale" are neutral: an unreachable provider needs no action. */
export const freshnessLabels: Record<SignalStatus, string> = {
  failed: "Showing last values",
  never: "Never collected",
  stale: "Showing last values",
  partial: "Partial",
  fresh: "Up to date",
  not_configured: "Not configured",
  unknown: "Status unknown",
  checking: "Checking…",
};

/** Tabler's colour name for each status, for status dots in the Tabler shell. */
export const freshnessColor: Record<SignalStatus, "danger" | "secondary" | "warning" | "success"> =
  {
    unknown: "danger",
    never: "secondary",
    not_configured: "secondary",
    checking: "secondary",
    failed: "secondary",
    stale: "secondary",
    partial: "secondary",
    fresh: "success",
  };

/** Only when Baluarte's own status cannot be read; a lost provider connection never is. */
export function needsAttention(status: SignalStatus): boolean {
  return status === "unknown";
}

/** The status label for one source; "never" names what has never happened. */
export function statusLabel(source: "collection" | "evaluation", status: SignalStatus): string {
  if (source === "evaluation" && status === "never") return "Never evaluated";
  if (source === "evaluation" && (status === "stale" || status === "failed")) {
    return "Showing last results";
  }
  return freshnessLabels[status];
}
