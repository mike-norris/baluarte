/** One home per job (docs/UX_REVIEW.md); a person with several roles gets several. */
export type HomeView = "week" | "compliance" | "team" | "fix" | "audit" | "close" | "health";

interface ViewInfo {
  id: HomeView;
  label: string;
  /** The one question this home answers. */
  question: string;
  /** Roles that get this home; null for everyone. */
  roles: readonly string[] | null;
}

export const homeViews: readonly ViewInfo[] = [
  { id: "week", label: "My week", question: "Is my time in?", roles: null },
  {
    id: "compliance",
    label: "Compliance",
    question: "Are our controls met, and what do I ask for next?",
    roles: ["admin"],
  },
  {
    id: "team",
    label: "Team pulse",
    question: "Is my team on track?",
    roles: ["manager", "admin"],
  },
  { id: "fix", label: "Fix queue", question: "What do I fix next?", roles: ["analyst", "admin"] },
  {
    id: "audit",
    label: "Audit readiness",
    question: "Are we ready, and what is left?",
    roles: ["auditor", "admin"],
  },
  { id: "close", label: "Month close", question: "Can I close the month?", roles: ["finance"] },
  { id: "health", label: "System health", question: "Is Baluarte itself OK?", roles: ["admin"] },
];

export const HOME_VIEW_KEY = "baluarte.home-view";

/** The homes for these roles, in a fixed order. */
export function viewsFor(roles: readonly string[]): ViewInfo[] {
  return homeViews.filter((view) => !view.roles || view.roles.some((r) => roles.includes(r)));
}

/** The home to open: the one asked for, else the last one chosen, else the first role's. */
export function chooseView(
  views: readonly ViewInfo[],
  asked: string | null,
  remembered: string | null,
): HomeView {
  const ids = views.map((view) => view.id);
  for (const wanted of [asked, remembered]) {
    const found = ids.find((id) => id === wanted);
    if (found) return found;
  }
  return ids.find((id) => id !== "week") ?? "week";
}

/** Monday of the week holding ``day``, as YYYY-MM-DD. */
export function weekStart(day: Date): string {
  const monday = new Date(Date.UTC(day.getFullYear(), day.getMonth(), day.getDate()));
  monday.setUTCDate(monday.getUTCDate() - ((monday.getUTCDay() + 6) % 7));
  return monday.toISOString().slice(0, 10);
}

const SEVERITY_RANK: Record<string, number> = { critical: 0, high: 1, medium: 2, low: 3 };

function severityRank(severity: string): number {
  return SEVERITY_RANK[severity] ?? 4;
}

interface Rankable {
  id: number;
  severity: string;
  overdue?: boolean;
  due_on?: string | null;
}

/** Overdue first, then most severe, then the nearest deadline, then the oldest. */
export function rankFindings<T extends Rankable>(findings: readonly T[]): T[] {
  return [...findings].sort(
    (a, b) =>
      Number(Boolean(b.overdue)) - Number(Boolean(a.overdue)) ||
      severityRank(a.severity) - severityRank(b.severity) ||
      (a.due_on ?? "9999").localeCompare(b.due_on ?? "9999") ||
      a.id - b.id,
  );
}

/** Most severe first, then the change that clears the most findings. */
export function rankRequests<T extends { severity: string; finding_count: number }>(
  requests: readonly T[],
): T[] {
  return [...requests].sort(
    (a, b) =>
      severityRank(a.severity) - severityRank(b.severity) || b.finding_count - a.finding_count,
  );
}
