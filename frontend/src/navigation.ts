import {
  IconAlertTriangle,
  IconCertificate,
  IconChartHistogram,
  IconChecklist,
  IconClipboardCheck,
  IconClockCheck,
  IconFileAlert,
  IconFileExport,
  IconGitMerge,
  IconHelp,
  IconHistoryToggle,
  IconInbox,
  IconLayoutDashboard,
  IconListDetails,
  IconPaperclip,
  IconScale,
  IconBuildingCommunity,
  IconPlugConnected,
  IconSettings,
  IconShieldHalf,
  IconSitemap,
  IconTag,
  IconTags,
  IconTool,
  IconUserShield,
  IconUsers,
  IconCalendar,
  IconClock,
  IconCoin,
  IconReceipt,
  IconCash,
  IconCalendarCheck,
  IconReportMoney,
  IconChartBar,
  IconGauge,
  IconStack2,
  IconTemplate,
  IconHierarchy2,
  IconUsersGroup,
  IconCoins,
  type Icon,
} from "@tabler/icons-react";

/** Sidebar groups: one per product area. */
export type NavGroup =
  | "Overview"
  | "Connections and inventory"
  | "Templates and bulk changes"
  | "Policies and findings"
  | "Compliance and evidence"
  | "Portfolios"
  | "Time and approvals"
  | "Finance and closing"
  | "Reports"
  | "Administration"
  | "Help";

export interface NavItem {
  path: string;
  /** The name in the sidebar. */
  label: string;
  /** The page's own heading, where it differs from the sidebar name. */
  title?: string;
  description: string;
  group: NavGroup;
  icon: Icon;
  /** Shown only to users with this permission; the API enforces it regardless. */
  permission?: string;
  /** False for pages routed on their own rather than as a top-level section. */
  section?: false;
  /** Shown in the phone's bottom bar. */
  phoneBar?: true;
}

/** Sidebar groups, in order. */
export const navGroups: readonly NavGroup[] = [
  "Overview",
  "Connections and inventory",
  "Templates and bulk changes",
  "Policies and findings",
  "Compliance and evidence",
  "Portfolios",
  "Time and approvals",
  "Finance and closing",
  "Reports",
  "Administration",
  "Help",
];

/** The page heading for a navigation item. */
export function navTitle(item: NavItem): string {
  return item.title ?? item.label;
}

/** The path of the item a location belongs to: the longest item path it is under, so
 * /labels/plans selects Label plans and not also Label taxonomy. */
export function activeNavPath(
  pathname: string,
  items: readonly NavItem[] = navItems,
): string | null {
  let found: string | null = null;
  for (const { path } of items) {
    const under =
      path === "/" ? pathname === "/" : pathname === path || pathname.startsWith(`${path}/`);
    if (under && (found === null || path.length > found.length)) found = path;
  }
  return found;
}

/** The items a user with these permissions sees. */
export function visibleNavItems(permissions: readonly string[]): NavItem[] {
  return navItems.filter((item) => !item.permission || permissions.includes(item.permission));
}

/** Navigation items in sidebar order. Sections each map to a v0.1 milestone in docs/ROADMAP.md. */
export const navItems: readonly NavItem[] = [
  {
    path: "/",
    label: "Dashboard",
    description: "Compliance posture across groups and projects.",
    group: "Overview",
    icon: IconLayoutDashboard,
    phoneBar: true,
  },
  {
    path: "/reviews",
    label: "Waiting for you",
    description: "Every decision and task waiting for you, across all areas.",
    group: "Overview",
    icon: IconInbox,
    phoneBar: true,
  },
  {
    path: "/manager",
    label: "Manager",
    description:
      "Posture, change review, label drift and time rolled up by group or tag, with trends.",
    group: "Overview",
    icon: IconChartHistogram,
    permission: "manager:read",
    phoneBar: true,
  },
  {
    path: "/connections",
    label: "Connections",
    description: "The GitLab deployments Baluarte collects from, with each one's health.",
    group: "Connections and inventory",
    icon: IconPlugConnected,
    permission: "settings:manage",
  },
  {
    path: "/inventory",
    label: "Inventory",
    description: "GitLab groups, subgroups and projects with collection freshness.",
    group: "Connections and inventory",
    icon: IconSitemap,
  },
  {
    path: "/governance/templates",
    label: "Templates",
    title: "Governance",
    description:
      "Configuration templates, drift from them and reviewed change sets that apply them in bulk.",
    group: "Templates and bulk changes",
    icon: IconTemplate,
    // A Governance view, routed with the others.
    section: false,
  },
  {
    path: "/governance/change-sets",
    label: "Change sets",
    title: "Governance",
    description:
      "Reviewed bulk changes to GitLab settings: planned, approved, applied and rolled back.",
    group: "Templates and bulk changes",
    icon: IconStack2,
    // A Governance view, routed with the others.
    section: false,
  },
  {
    path: "/labels",
    label: "Label taxonomy",
    title: "Labels",
    description:
      "One label taxonomy for every group, where groups and projects drift from it, and reviewed fixes.",
    group: "Templates and bulk changes",
    icon: IconTag,
  },
  {
    path: "/labels/plans",
    label: "Label plans",
    description: "Reviewed plans that bring GitLab labels in line with the taxonomy.",
    group: "Templates and bulk changes",
    icon: IconTags,
    section: false,
  },
  {
    path: "/remediation",
    label: "Remediation plans",
    title: "Remediation",
    description: "Reviewed plans to fix failing findings, applied to GitLab only once approved.",
    group: "Templates and bulk changes",
    icon: IconTool,
  },
  {
    path: "/governance",
    label: "Baselines",
    title: "Governance",
    description: "Baselines Baluarte checks, and GitLab security policies GitLab enforces.",
    group: "Policies and findings",
    icon: IconScale,
  },
  {
    path: "/findings",
    label: "Findings",
    description: "Rule outcomes with expected and observed values.",
    group: "Policies and findings",
    icon: IconAlertTriangle,
    phoneBar: true,
  },
  {
    path: "/changes",
    label: "Code changes",
    title: "Changes",
    description:
      "Merged merge requests and direct pushes, with their review and pipeline evidence.",
    group: "Policies and findings",
    icon: IconGitMerge,
  },
  {
    path: "/controls",
    label: "Controls",
    description: "SOC 2, ISO 27001 and NIST 800-53 controls the baseline rules support.",
    group: "Policies and findings",
    icon: IconChecklist,
  },
  {
    path: "/exceptions",
    label: "Exceptions",
    description: "Time-limited, approved waivers of known failures.",
    group: "Policies and findings",
    icon: IconShieldHalf,
  },
  {
    path: "/register",
    label: "Issue register",
    description:
      "Auditable issues: selection rules, inclusions and exclusions, and why each is listed.",
    group: "Compliance and evidence",
    icon: IconListDetails,
  },
  {
    path: "/evidence-items",
    label: "Evidence items",
    description: "Files and links people add for controls, reviewed by someone else.",
    group: "Compliance and evidence",
    icon: IconPaperclip,
  },
  {
    path: "/assessments",
    label: "Assessments",
    description: "People's conclusions about controls, citing evidence, approved by a reviewer.",
    group: "Compliance and evidence",
    icon: IconClipboardCheck,
  },
  {
    path: "/evidence-gaps",
    label: "Evidence gaps",
    description: "Controls with missing, stale, inaccessible or incomplete evidence for a period.",
    group: "Compliance and evidence",
    icon: IconFileAlert,
  },
  {
    path: "/evidence",
    label: "Evidence exports",
    title: "Evidence",
    description: "Observation history and scoped evidence exports.",
    group: "Compliance and evidence",
    icon: IconFileExport,
  },
  {
    path: "/audit-log",
    label: "Audit log",
    description: "Who did what in Baluarte, with each event's digest check.",
    group: "Compliance and evidence",
    icon: IconHistoryToggle,
    permission: "audit_log:read",
  },
  {
    path: "/compliance",
    label: "Baluarte compliance",
    title: "Compliance",
    description: "How Baluarte itself meets SOC 2, ISO 27001 and NIST 800-53 controls.",
    group: "Compliance and evidence",
    icon: IconCertificate,
    permission: "compliance:read",
  },
  {
    path: "/portfolio",
    label: "Portfolio",
    description:
      "Portfolios, programs, initiatives and milestones, linked to the work in GitLab and GitHub.",
    group: "Portfolios",
    icon: IconHierarchy2,
    permission: "portfolio:read",
  },
  {
    path: "/capacity",
    label: "Capacity",
    description: "Teams, monthly capacity and allocations to initiatives, beside approved time.",
    group: "Portfolios",
    icon: IconUsersGroup,
    permission: "portfolio:manage",
  },
  {
    path: "/portfolio-costs",
    label: "Portfolio costs",
    description: "Approved time and cost per initiative, budgets and estimates, as aggregates.",
    group: "Portfolios",
    icon: IconCoins,
    permission: "portfolio:costs",
  },
  {
    path: "/my-time",
    label: "My time",
    description:
      "Record your work and leave, by entry or with a timer, against your expected hours.",
    group: "Time and approvals",
    icon: IconClock,
  },
  {
    path: "/timesheets",
    label: "Timesheets",
    description:
      "Timesheets waiting for your decision, as an approver, a backup or an administrator.",
    group: "Time and approvals",
    icon: IconClipboardCheck,
  },
  {
    path: "/time/issue-plans",
    label: "Issue time plans",
    title: "Closed issue time",
    description: "Reviewed plans that label closed issues missing time and set their estimates.",
    group: "Time and approvals",
    icon: IconClockCheck,
    section: false,
  },
  {
    path: "/costs",
    label: "Labor cost",
    description: "Approved time priced at each person's rate, split into CapEx and OpEx.",
    group: "Finance and closing",
    icon: IconCash,
    permission: "costs:read",
  },
  {
    path: "/classifications",
    label: "Classifications",
    description:
      "Whether approved time is CapEx or OpEx: proposals, finance decisions and policies.",
    group: "Finance and closing",
    icon: IconReceipt,
    permission: "classifications:propose",
  },
  {
    path: "/rates",
    label: "Rates",
    description: "Hourly rates per person, the reporting currency and exchange rates.",
    group: "Finance and closing",
    icon: IconCoin,
    permission: "rates:read",
  },
  {
    path: "/reconciliation",
    label: "Reconciliation",
    description: "A month's labor cost by person and by project and epic, which agree.",
    group: "Finance and closing",
    icon: IconReportMoney,
    permission: "costs:read",
  },
  {
    path: "/closing",
    label: "Closing",
    description: "Close each month's labor cost; later changes are posted as adjustments.",
    group: "Finance and closing",
    icon: IconCalendarCheck,
    permission: "costs:read",
  },
  {
    path: "/reports",
    label: "Reports",
    description: "Hours and cost by any dimension, each figure drilling down to its lines.",
    group: "Reports",
    icon: IconChartBar,
    permission: "time:read",
  },
  {
    path: "/dashboards",
    label: "Dashboards",
    description:
      "Delivery (DORA where data exists) and security over time, by project, team or initiative.",
    group: "Reports",
    icon: IconGauge,
  },
  {
    path: "/workspaces",
    label: "Workspaces",
    description: "Separate organizations' connections and data, and who works in each.",
    group: "Administration",
    icon: IconBuildingCommunity,
    permission: "settings:manage",
  },
  {
    path: "/accounts",
    label: "Accounts",
    description: "Local accounts: create them, give them roles, reset, disable or delete them.",
    group: "Administration",
    icon: IconUserShield,
    permission: "users:manage",
  },
  {
    path: "/people",
    label: "People",
    description: "Whose time is recorded, their provider usernames, and who approves their time.",
    group: "Administration",
    icon: IconUsers,
    permission: "settings:manage",
  },
  {
    path: "/calendars",
    label: "Calendars",
    description: "The timesheet period, work schedules, holidays and leave types.",
    group: "Administration",
    icon: IconCalendar,
    permission: "settings:manage",
  },
  {
    path: "/settings",
    label: "Settings",
    description: "Identity provider, GitLab connection and system information.",
    group: "Administration",
    icon: IconSettings,
    permission: "settings:manage",
  },
  {
    path: "/help",
    label: "Help",
    description: "How to use Baluarte, and the gaps in GitLab it covers.",
    group: "Help",
    icon: IconHelp,
  },
];

/** Top-level sections, each routed from this list. */
export const sectionItems: readonly NavItem[] = navItems.filter((item) => item.section !== false);
