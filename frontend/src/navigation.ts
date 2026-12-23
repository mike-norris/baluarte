import {
  type Icon,
  IconAlertTriangle,
  IconBuildingCommunity,
  IconCalendar,
  IconCalendarCheck,
  IconCalendarDue,
  IconCalendarRepeat,
  IconCash,
  IconCertificate,
  IconChartBar,
  IconChartHistogram,
  IconChecklist,
  IconClipboardCheck,
  IconClock,
  IconClockCheck,
  IconClockDollar,
  IconCoins,
  IconFileExport,
  IconFileTime,
  IconFolders,
  IconGauge,
  IconGitMerge,
  IconGitPullRequest,
  IconHelp,
  IconHierarchy2,
  IconHistoryToggle,
  IconHome,
  IconInbox,
  IconLayoutDashboard,
  IconListCheck,
  IconListDetails,
  IconMailForward,
  IconPaperclip,
  IconPlugConnected,
  IconReportMoney,
  IconRocket,
  IconSettings,
  IconShieldHalf,
  IconShieldLock,
  IconSitemap,
  IconTag,
  IconTags,
  IconTemplate,
  IconTool,
  IconUserShield,
  IconUsers,
  IconUsersGroup,
} from "@tabler/icons-react";
import {
  IconBaseline,
  IconCapexOpex,
  IconChangeSet,
  IconEvidenceGap,
  IconLabelPlan,
  IconReleasePractice,
} from "./ui/customIcons";

/** The seven areas of the sidebar, by job (docs/UX_REVIEW.md), and Help. */
export type NavGroup = "Home" | "Fix" | "Change" | "Audit" | "Plan" | "Team" | "Admin" | "Help";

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
  /** The heading this page's tab sits under, in an area with many tabs. */
  cluster?: string;
}

/** Areas, in sidebar order. */
export const navGroups: readonly NavGroup[] = [
  "Home",
  "Fix",
  "Change",
  "Audit",
  "Plan",
  "Team",
  "Admin",
  "Help",
];

/** Each area's sidebar entry. */
export const areaIcons: Record<NavGroup, Icon> = {
  Home: IconHome,
  Fix: IconTool,
  Change: IconChangeSet,
  Audit: IconClipboardCheck,
  Plan: IconHierarchy2,
  Team: IconUsersGroup,
  Admin: IconSettings,
  Help: IconHelp,
};

/** The area a location belongs to, or null outside every area. */
export function areaOf(pathname: string, items: readonly NavItem[] = navItems): NavGroup | null {
  const path = activeNavPath(pathname, items);
  return items.find((item) => item.path === path)?.group ?? null;
}

/** The pages of an area among ``items``, in tab order. */
export function areaItems(area: NavGroup, items: readonly NavItem[]): NavItem[] {
  return items.filter((item) => item.group === area);
}

/** An area's tabs grouped by heading, in order of each heading's first tab. */
export function areaClusters(
  tabs: readonly NavItem[],
): { heading: string | null; tabs: NavItem[] }[] {
  const clusters: { heading: string | null; tabs: NavItem[] }[] = [];
  for (const tab of tabs) {
    const heading = tab.cluster ?? null;
    const cluster = clusters.find((c) => c.heading === heading);
    if (cluster) cluster.tabs.push(tab);
    else clusters.push({ heading, tabs: [tab] });
  }
  return clusters;
}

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

/** Navigation items, by area; within an area, in the order of its tabs. */
export const navItems: readonly NavItem[] = [
  {
    path: "/",
    label: "Home",
    description: "Your week, your team, your queue: what your role should look at first.",
    group: "Home",
    icon: IconHome,
    phoneBar: true,
  },
  {
    path: "/posture",
    label: "Posture",
    description: "Compliance posture across groups and projects.",
    group: "Home",
    icon: IconLayoutDashboard,
  },
  {
    path: "/inbox",
    label: "Inbox",
    description: "Every decision and task waiting for you, across all areas.",
    group: "Home",
    icon: IconInbox,
    phoneBar: true,
  },
  {
    path: "/manager",
    label: "Manager",
    description:
      "Posture, change review, label drift and time rolled up by group or tag, with trends.",
    group: "Home",
    icon: IconChartHistogram,
    permission: "manager:read",
    phoneBar: true,
  },
  {
    path: "/findings",
    label: "Findings",
    description: "Rule outcomes with expected and observed values.",
    group: "Fix",
    icon: IconAlertTriangle,
    phoneBar: true,
  },
  {
    path: "/changes-to-request",
    label: "Changes to request",
    description: "Open findings grouped by the one change that clears them, with who and where.",
    group: "Fix",
    icon: IconMailForward,
  },
  {
    path: "/exceptions",
    label: "Exceptions",
    description: "Time-limited, approved waivers of known failures.",
    group: "Fix",
    icon: IconShieldHalf,
  },
  {
    path: "/fixes",
    label: "Fixes",
    description: "Reviewed plans to fix failing findings, applied to GitLab only once approved.",
    group: "Fix",
    icon: IconTool,
  },
  {
    path: "/merged-changes",
    label: "Merged changes",
    description:
      "Merged merge requests and direct pushes, with their review and pipeline evidence.",
    group: "Fix",
    icon: IconGitMerge,
  },
  {
    path: "/governance",
    label: "Baselines",
    description: "Baselines Baluarte checks, and GitLab security policies GitLab enforces.",
    group: "Change",
    cluster: "Baselines",
    icon: IconBaseline,
  },
  {
    path: "/governance/where-baselines-apply",
    label: "Where baselines apply",
    description:
      "Which baseline applies to each group and project; closer settings replace broader ones.",
    group: "Change",
    cluster: "Baselines",
    icon: IconSitemap,
    section: false,
  },
  {
    path: "/governance/gitlab-security-policies",
    label: "GitLab security policies",
    description: "Security policies GitLab enforces, read from their policy projects.",
    group: "Change",
    cluster: "Baselines",
    icon: IconShieldLock,
    section: false,
  },
  {
    path: "/governance/templates",
    label: "Templates",
    description:
      "Configuration templates, drift from them and reviewed change sets that apply them in bulk.",
    group: "Change",
    cluster: "Templates",
    icon: IconTemplate,
    section: false,
  },
  {
    path: "/governance/change-sets",
    label: "Change sets",
    description:
      "Reviewed bulk changes to GitLab settings: planned, approved, applied and rolled back.",
    group: "Change",
    cluster: "Templates",
    icon: IconChangeSet,
    section: false,
  },
  {
    path: "/labels",
    label: "Label taxonomy",
    title: "Labels",
    description:
      "One label taxonomy for every group, where groups and projects drift from it, and reviewed fixes.",
    group: "Change",
    cluster: "Labels",
    icon: IconTags,
  },
  {
    path: "/labels/plans",
    label: "Label plans",
    description: "Reviewed plans that bring GitLab labels in line with the taxonomy.",
    group: "Change",
    cluster: "Labels",
    icon: IconLabelPlan,
    section: false,
  },
  {
    path: "/governance/release-practices",
    label: "Release practices",
    description: "How releases should be made, and which projects follow each practice.",
    group: "Change",
    cluster: "Releases",
    icon: IconReleasePractice,
    section: false,
  },
  {
    path: "/governance/releases",
    label: "Releases",
    description: "Production releases, with who started, approved and deployed each.",
    group: "Change",
    cluster: "Releases",
    icon: IconRocket,
    section: false,
  },
  {
    path: "/governance/changes",
    label: "Baseline changes",
    description:
      "Baseline, scope and control mapping changes, with who proposed and approved each.",
    group: "Change",
    cluster: "Baselines",
    icon: IconGitPullRequest,
    section: false,
  },
  {
    path: "/own-controls",
    label: "Our controls",
    description: "Your organization's own controls, the rules that decide them and their status.",
    group: "Audit",
    icon: IconListCheck,
  },
  {
    path: "/control-reviews",
    label: "Control reviews",
    description: "Which of your controls are due, missed or reported not working.",
    group: "Audit",
    icon: IconCalendarRepeat,
  },
  {
    path: "/evidence-calendar",
    label: "Evidence calendar",
    description: "What is due when: reviews, stale evidence, records to review, exceptions ending.",
    group: "Audit",
    icon: IconCalendarDue,
  },
  {
    path: "/controls",
    label: "Controls",
    description: "SOC 2, ISO 27001 and NIST 800-53 controls the baseline rules support.",
    group: "Audit",
    icon: IconChecklist,
  },
  {
    path: "/register",
    label: "Issue register",
    description:
      "Auditable issues: selection rules, inclusions and exclusions, and why each is listed.",
    group: "Audit",
    icon: IconListDetails,
  },
  {
    path: "/evidence-items",
    label: "Evidence items",
    description:
      "Files, links, settings snapshots and tab pictures for controls, reviewed by someone else.",
    group: "Audit",
    icon: IconPaperclip,
  },
  {
    path: "/assessments",
    label: "Assessments",
    description: "People's conclusions about controls, citing evidence, approved by a reviewer.",
    group: "Audit",
    icon: IconClipboardCheck,
  },
  {
    path: "/evidence-gaps",
    label: "Evidence gaps",
    description: "Controls with missing, stale, inaccessible or incomplete evidence for a period.",
    group: "Audit",
    icon: IconEvidenceGap,
  },
  {
    path: "/evidence",
    label: "Evidence exports",
    title: "Evidence",
    description:
      "Download what Baluarte found and the settings it read, for an auditor or a period.",
    group: "Audit",
    icon: IconFileExport,
  },
  {
    path: "/audit-log",
    label: "Audit log",
    description: "Who did what in Baluarte, with each event's digest check.",
    group: "Audit",
    icon: IconHistoryToggle,
    permission: "audit_log:read",
  },
  {
    path: "/portfolio",
    label: "Portfolio",
    description:
      "Portfolios, programs, initiatives and milestones, linked to the work in GitLab and GitHub.",
    group: "Plan",
    icon: IconHierarchy2,
    permission: "portfolio:read",
  },
  {
    path: "/portfolio-costs",
    label: "Portfolio costs",
    description: "Approved time and cost per initiative, budgets and estimates, as aggregates.",
    group: "Plan",
    icon: IconCoins,
    permission: "portfolio:costs",
  },
  {
    path: "/reports",
    label: "Reports",
    description: "Hours and cost by any dimension, each figure drilling down to its lines.",
    group: "Plan",
    icon: IconChartBar,
    permission: "time:read",
  },
  {
    path: "/metrics",
    label: "Metrics",
    description:
      "Delivery (DORA where data exists) and security over time, by project, team or initiative.",
    group: "Plan",
    icon: IconGauge,
  },
  {
    path: "/my-time",
    label: "My time",
    description:
      "Record your work and leave, by entry or with a timer, against your expected hours.",
    group: "Team",
    icon: IconClock,
  },
  {
    path: "/timesheets",
    label: "Timesheets",
    description:
      "Timesheets waiting for your decision, as an approver, a backup or an administrator.",
    group: "Team",
    icon: IconFileTime,
  },
  {
    path: "/time/issue-plans",
    label: "Issue time plans",
    title: "Closed issue time",
    description: "Reviewed plans that label closed issues missing time and set their estimates.",
    group: "Team",
    icon: IconClockCheck,
    section: false,
  },
  {
    path: "/capacity",
    label: "Capacity",
    description: "Teams, monthly capacity and allocations to initiatives, beside approved time.",
    group: "Team",
    icon: IconUsersGroup,
    permission: "portfolio:manage",
  },
  {
    path: "/capex-opex",
    label: "CapEx/OpEx",
    description:
      "Whether approved time is CapEx or OpEx: proposals, finance decisions and policies.",
    group: "Team",
    icon: IconCapexOpex,
    permission: "classifications:propose",
  },
  {
    path: "/label-map",
    label: "Label map",
    description: "Which of your labels mean CapEx, OpEx or a mixed share, and what they cover.",
    group: "Team",
    icon: IconTag,
    permission: "classifications:propose",
  },
  {
    path: "/costs",
    label: "Labor cost",
    description: "Approved time priced at each person's rate, split into CapEx and OpEx.",
    group: "Team",
    icon: IconCash,
    permission: "costs:read",
  },
  {
    path: "/rates",
    label: "Rates",
    description: "Hourly rates per person, the reporting currency and exchange rates.",
    group: "Team",
    icon: IconClockDollar,
    permission: "rates:read",
  },
  {
    path: "/reconciliation",
    label: "Reconciliation",
    description: "A month's labor cost by person and by project and epic, which agree.",
    group: "Team",
    icon: IconReportMoney,
    permission: "costs:read",
  },
  {
    path: "/closing",
    label: "Closing",
    description: "Close each month's labor cost; later changes are posted as adjustments.",
    group: "Team",
    icon: IconCalendarCheck,
    permission: "costs:read",
  },
  {
    path: "/connections",
    label: "Connections",
    description: "The GitLab deployments Baluarte collects from, with each one's health.",
    group: "Admin",
    icon: IconPlugConnected,
    permission: "settings:manage",
  },
  {
    path: "/inventory",
    label: "Inventory",
    description: "GitLab groups, subgroups and projects with collection freshness.",
    group: "Admin",
    icon: IconFolders,
  },
  {
    path: "/workspaces",
    label: "Workspaces",
    description: "Separate organizations' connections and data, and who works in each.",
    group: "Admin",
    icon: IconBuildingCommunity,
    permission: "settings:manage",
  },
  {
    path: "/accounts",
    label: "Accounts",
    description: "Local accounts: create them, give them roles, reset, disable or delete them.",
    group: "Admin",
    icon: IconUserShield,
    permission: "users:manage",
  },
  {
    path: "/people",
    label: "People",
    description: "Whose time is recorded, their provider usernames, and who approves their time.",
    group: "Admin",
    icon: IconUsers,
    permission: "settings:manage",
  },
  {
    path: "/calendars",
    label: "Calendars",
    description: "The timesheet period, work schedules, holidays and leave types.",
    group: "Admin",
    icon: IconCalendar,
    permission: "settings:manage",
  },
  {
    path: "/settings",
    label: "Settings",
    description: "Identity provider, GitLab connection and system information.",
    group: "Admin",
    icon: IconSettings,
    permission: "settings:manage",
  },
  {
    path: "/own-security",
    label: "Baluarte's own security",
    description: "How Baluarte itself meets SOC 2, ISO 27001 and NIST 800-53 controls.",
    group: "Admin",
    icon: IconCertificate,
    permission: "compliance:read",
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
