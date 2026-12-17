/** Things to do, offered by the jump box when the page they happen on is visible. */
export interface Action {
  label: string;
  /** Other words people type for it. */
  words: string;
  /** The page it happens on; offered only to people who can see it. */
  section: string;
  to: string;
}

export const actions: readonly Action[] = [
  { label: "Log time", words: "time entry hours record", section: "/my-time", to: "/my-time" },
  { label: "Start a timer", words: "timer clock track", section: "/my-time", to: "/my-time" },
  { label: "Submit my week", words: "timesheet send", section: "/my-time", to: "/my-time" },
  {
    label: "Approve timesheets",
    words: "review team week",
    section: "/timesheets",
    to: "/timesheets",
  },
  {
    label: "Request an exception",
    words: "waive waiver accept risk finding",
    section: "/findings",
    to: "/findings?state=open",
  },
  {
    label: "Plan a fix",
    words: "remediation repair",
    section: "/remediation",
    to: "/remediation/new",
  },
  {
    label: "New change set",
    words: "bulk change template apply",
    section: "/governance/change-sets",
    to: "/governance/change-sets?new=1",
  },
  {
    label: "New baseline",
    words: "policy rules create",
    section: "/governance",
    to: "/governance/baselines/new",
  },
  {
    label: "New label taxonomy",
    words: "labels create",
    section: "/labels",
    to: "/labels/taxonomy/new",
  },
  {
    label: "Export evidence",
    words: "audit package download zip",
    section: "/evidence",
    to: "/evidence",
  },
  {
    label: "Close the month",
    words: "period finance closing",
    section: "/closing",
    to: "/closing",
  },
  {
    label: "Collect now",
    words: "refresh sync connection",
    section: "/connections",
    to: "/connections",
  },
];

/** Actions whose name or words start with each word typed, among those the person can reach. */
export function matchActions(query: string, sections: ReadonlySet<string>): Action[] {
  const typed = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (typed.length === 0) return [];
  return actions.filter((action) => {
    if (!sections.has(action.section)) return false;
    const known = `${action.label} ${action.words}`.toLowerCase().split(/\s+/);
    return typed.every((word) => known.some((term) => term.startsWith(word)));
  });
}
