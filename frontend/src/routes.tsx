import { lazy, Suspense, type ComponentType, type ReactNode } from "react";
import { Navigate, useLocation, useParams, type RouteObject } from "react-router";

import { AuthProvider } from "./auth/AuthProvider";
import { withStaleChunkReload } from "./chunkReload";
import { RequireSession } from "./auth/RequireSession";
import { Layout } from "./components/Layout";
import { navTitle, sectionItems } from "./navigation";
import { DashboardPage } from "./pages/DashboardPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { PlaceholderPage } from "./pages/PlaceholderPage";
import { RouteErrorPage } from "./pages/RouteErrorPage";
import { ChangePasswordPage } from "./pages/ChangePasswordPage";
import { MfaPage } from "./pages/MfaPage";
import { SignInPage } from "./pages/SignInPage";
import {
  APPLY_VIEW,
  baselineHref,
  CHANGES_VIEW,
  GOVERNANCE,
  SECURITY_POLICIES_VIEW,
  RELEASE_PRACTICES_VIEW,
  RELEASES_VIEW,
  TEMPLATES_VIEW,
  CHANGE_SETS_VIEW,
} from "./policies/format";

/** A page loaded on first visit, so the first screen doesn't download every page. */
function page<Name extends string>(
  load: () => Promise<Record<Name, ComponentType>>,
  name: Name,
): ReactNode {
  const loadCurrent = withStaleChunkReload(load);
  const Page = lazy(async (): Promise<{ default: ComponentType }> => ({
    default: (await loadCurrent())[name],
  }));
  return (
    <Suspense
      fallback={
        <p role="status" className="text-secondary">
          Loading…
        </p>
      }
    >
      <Page />
    </Suspense>
  );
}

/** Old Policies links keep working: they open the same view under Governance. */
function OldBaselineLink() {
  const { name = "" } = useParams();
  const { search } = useLocation();
  const version = Number(new URLSearchParams(search).get("version"));
  return (
    <Navigate
      to={baselineHref(name, Number.isInteger(version) && version > 0 ? version : undefined)}
      replace
    />
  );
}

function OldEditorLink() {
  const { search } = useLocation();
  return <Navigate to={`${GOVERNANCE}/baselines/new${search}`} replace />;
}

/** Sections that are implemented; the rest render a placeholder. */
const pages: Partial<Record<string, ReactNode>> = {
  "/": page(() => import("./pages/HomePage"), "HomePage"),
  "/posture": <DashboardPage />,
  "/inbox": page(() => import("./pages/ReviewsPage"), "ReviewsPage"),
  "/inventory": page(() => import("./pages/InventoryPage"), "InventoryPage"),
  "/findings": page(() => import("./pages/FindingsPage"), "FindingsPage"),
  "/changes-to-request": page(() => import("./pages/ChangeRequestsPage"), "ChangeRequestsPage"),
  "/merged-changes": page(() => import("./pages/ChangesPage"), "ChangesPage"),
  "/labels": page(() => import("./pages/LabelsPage"), "LabelsPage"),
  "/manager": page(() => import("./pages/ManagerPage"), "ManagerPage"),
  "/evidence": page(() => import("./pages/EvidencePage"), "EvidencePage"),
  "/controls": page(() => import("./pages/ControlsPage"), "ControlsPage"),
  "/own-controls": page(() => import("./pages/OwnControlsPage"), "OwnControlsPage"),
  "/control-reviews": page(() => import("./pages/ControlReviewsPage"), "ControlReviewsPage"),
  "/evidence-calendar": page(() => import("./pages/EvidenceCalendarPage"), "EvidenceCalendarPage"),
  "/exceptions": page(() => import("./pages/ExceptionsPage"), "ExceptionsPage"),
  "/fixes": page(() => import("./pages/RemediationPage"), "RemediationPage"),
  [GOVERNANCE]: page(() => import("./pages/BaselinesPage"), "BaselinesPage"),
  "/own-security": page(() => import("./pages/CompliancePage"), "CompliancePage"),
  "/audit-log": page(() => import("./pages/AuditLogPage"), "AuditLogPage"),
  "/register": page(() => import("./pages/RegisterPage"), "RegisterPage"),
  "/evidence-items": page(() => import("./pages/EvidenceItemsPage"), "EvidenceItemsPage"),
  "/assessments": page(() => import("./pages/AssessmentsPage"), "AssessmentsPage"),
  "/evidence-gaps": page(() => import("./pages/EvidenceGapsPage"), "EvidenceGapsPage"),
  "/workspaces": page(() => import("./pages/WorkspacesPage"), "WorkspacesPage"),
  "/connections": page(() => import("./pages/ConnectionsPage"), "ConnectionsPage"),
  "/people": page(() => import("./pages/PeoplePage"), "PeoplePage"),
  "/accounts": page(() => import("./pages/AccountsPage"), "AccountsPage"),
  "/calendars": page(() => import("./pages/CalendarsPage"), "CalendarsPage"),
  "/rates": page(() => import("./pages/RatesPage"), "RatesPage"),
  "/costs": page(() => import("./pages/CostsPage"), "CostsPage"),
  "/closing": page(() => import("./pages/PeriodsPage"), "PeriodsPage"),
  "/portfolio": page(() => import("./pages/PortfolioPage"), "PortfolioPage"),
  "/capacity": page(() => import("./pages/CapacityPage"), "CapacityPage"),
  "/portfolio-costs": page(() => import("./pages/PortfolioCostsPage"), "PortfolioCostsPage"),
  "/reports": page(() => import("./pages/ReportsPage"), "ReportsPage"),
  "/metrics": page(() => import("./pages/DashboardsPage"), "DashboardsPage"),
  "/reconciliation": page(() => import("./pages/ReconciliationPage"), "ReconciliationPage"),
  "/capex-opex": page(() => import("./pages/ClassificationsPage"), "ClassificationsPage"),
  "/label-map": page(() => import("./pages/LabelMapPage"), "LabelMapPage"),
  "/my-time": page(() => import("./pages/MyTimePage"), "MyTimePage"),
  "/timesheets": page(() => import("./pages/TimesheetsPage"), "TimesheetsPage"),
  "/settings": page(() => import("./pages/SettingsPage"), "SettingsPage"),
  "/help": page(() => import("./pages/HelpPage"), "HelpPage"),
};

/** Redirects from menu names people type and from pages' old addresses. */
export const NAME_ADDRESSES: Record<string, string> = {
  "/waiting": "/inbox",
  "/templates": TEMPLATES_VIEW,
  "/change-sets": CHANGE_SETS_VIEW,
  "/baselines": GOVERNANCE,
  "/label-plans": "/labels/plans",
  "/reviews": "/inbox",
  "/remediation": "/fixes",
  "/changes": "/merged-changes",
  "/classifications": "/capex-opex",
  "/dashboards": "/metrics",
  "/compliance": "/own-security",
};

/** Old addresses with something after them, such as /remediation/12, kept working. */
const OLD_PREFIXES: Record<string, string> = {
  "/remediation": "/fixes",
  "/changes": "/merged-changes",
};

/** Swaps an old address prefix for the new one, keeping the rest, the query and the hash. */
function NewPrefix({ from, to }: { from: string; to: string }) {
  const { pathname, search, hash } = useLocation();
  return <Navigate to={`${to}${pathname.slice(from.length)}${search}${hash}`} replace />;
}

/** A redirect that keeps the query string, so filters in a typed or shared address survive. */
function KeepQuery({ to }: { to: string }) {
  const { search, hash } = useLocation();
  return <Navigate to={`${to}${search}${hash}`} replace />;
}

export const routes: RouteObject[] = [
  {
    element: (
      <AuthProvider>
        <Layout />
      </AuthProvider>
    ),
    errorElement: <RouteErrorPage />,
    children: [
      { path: "/sign-in", element: <SignInPage /> },
      { path: "/mfa", element: <MfaPage /> },
      { path: "/change-password", element: <ChangePasswordPage /> },
      { path: "/about", element: page(() => import("./pages/AboutPage"), "AboutPage") },
      {
        element: <RequireSession />,
        children: [
          ...sectionItems.map((item): RouteObject => ({
            path: item.path,
            element: pages[item.path] ?? (
              <PlaceholderPage title={navTitle(item)} description={item.description} />
            ),
          })),
          {
            // Where GitHub sends the browser back to while the App is created and installed.
            path: "/connections/github-app",
            element: page(() => import("./pages/GitHubAppReturnPage"), "GitHubAppReturnPage"),
          },
          {
            path: "/inventory/projects/:gitlabId",
            element: page(() => import("./pages/InventoryItemPage"), "ProjectPage"),
          },
          {
            path: "/inventory/groups/:gitlabId",
            element: page(() => import("./pages/InventoryItemPage"), "GroupPage"),
          },
          {
            path: "/findings/:findingId",
            element: page(() => import("./pages/FindingDetailPage"), "FindingDetailPage"),
          },
          {
            path: "/merged-changes/:changeId",
            element: page(() => import("./pages/ChangeDetailPage"), "ChangeDetailPage"),
          },
          {
            path: "/register/issues/:projectId/:iid",
            element: page(() => import("./pages/RegisterIssuePage"), "RegisterIssuePage"),
          },
          {
            path: "/register/controls",
            element: page(() => import("./pages/RegisterControlsPage"), "RegisterControlsPage"),
          },
          {
            path: "/register/rules",
            element: page(() => import("./pages/RegisterPage"), "RegisterRulesPage"),
          },
          {
            path: "/manager/trends",
            element: page(() => import("./pages/ManagerPage"), "TrendsPage"),
          },
          {
            path: "/manager/time",
            element: page(() => import("./pages/TimePage"), "TimePage"),
          },
          {
            path: "/manager/timecard",
            element: page(() => import("./pages/TimecardPage"), "TimecardPage"),
          },
          {
            path: "/manager/tags",
            element: page(() => import("./pages/TagsPage"), "TagsPage"),
          },
          {
            path: "/manager/tags/:tagId",
            element: page(() => import("./pages/TagsPage"), "TagPage"),
          },
          {
            path: "/labels/owners/:ownerType/:gitlabId",
            element: page(() => import("./pages/LabelOwnerPage"), "LabelOwnerPage"),
          },
          {
            path: "/labels/taxonomy/new",
            element: page(() => import("./pages/TaxonomyEditorPage"), "TaxonomyEditorPage"),
          },
          {
            path: "/labels/plans",
            element: page(() => import("./pages/LabelPlansPage"), "LabelPlansPage"),
          },
          {
            path: "/labels/plans/:planId",
            element: page(() => import("./pages/LabelPlanPage"), "LabelPlanPage"),
          },
          {
            path: "/time/issue-plans",
            element: page(() => import("./pages/IssuePlansPage"), "IssuePlansPage"),
          },
          {
            path: "/time/issue-plans/:planId",
            element: page(() => import("./pages/IssuePlanPage"), "IssuePlanPage"),
          },
          {
            path: "/timesheets/people/:personId",
            element: page(() => import("./pages/MyTimePage"), "PersonTimePage"),
          },
          {
            path: "/own-controls/:controlId",
            element: page(() => import("./pages/OwnControlPage"), "OwnControlPage"),
          },
          {
            path: "/controls/:framework/:controlId",
            element: page(() => import("./pages/ControlDetailPage"), "ControlDetailPage"),
          },
          {
            path: "/exceptions/:exceptionId",
            element: page(() => import("./pages/ExceptionDetailPage"), "ExceptionDetailPage"),
          },
          {
            path: "/help/:topic",
            element: page(() => import("./pages/HelpPage"), "HelpTopicPage"),
          },
          {
            path: "/fixes/new",
            element: page(() => import("./pages/RemediationNewPage"), "RemediationNewPage"),
          },
          {
            path: "/fixes/:planId",
            element: page(() => import("./pages/RemediationPlanPage"), "RemediationPlanPage"),
          },
          {
            path: APPLY_VIEW,
            element: page(
              () => import("./pages/WhereBaselinesApplyPage"),
              "WhereBaselinesApplyPage",
            ),
          },
          {
            path: SECURITY_POLICIES_VIEW,
            element: page(
              () => import("./pages/GitLabSecurityPoliciesPage"),
              "GitLabSecurityPoliciesPage",
            ),
          },
          {
            path: `${SECURITY_POLICIES_VIEW}/coverage`,
            element: page(
              () => import("./pages/SecurityPolicyCoveragePage"),
              "SecurityPolicyCoveragePage",
            ),
          },
          {
            path: `${SECURITY_POLICIES_VIEW}/:policyId`,
            element: page(() => import("./pages/SecurityPolicyPage"), "SecurityPolicyPage"),
          },
          {
            path: TEMPLATES_VIEW,
            element: page(() => import("./pages/TemplatesPage"), "TemplatesPage"),
          },
          {
            path: CHANGE_SETS_VIEW,
            element: page(() => import("./pages/ChangeSetsPage"), "ChangeSetsPage"),
          },
          {
            path: RELEASE_PRACTICES_VIEW,
            element: page(() => import("./pages/ReleasePracticesPage"), "ReleasePracticesPage"),
          },
          {
            path: RELEASES_VIEW,
            element: page(() => import("./pages/ReleasesPage"), "ReleasesPage"),
          },
          {
            path: CHANGES_VIEW,
            element: page(() => import("./pages/PolicyChangesPage"), "PolicyChangesPage"),
          },
          {
            path: `${GOVERNANCE}/baselines/new`,
            element: page(() => import("./pages/BaselineEditorPage"), "BaselineEditorPage"),
          },
          {
            path: `${GOVERNANCE}/baselines/:name`,
            element: page(() => import("./pages/BaselinePage"), "BaselinePage"),
          },
          ...Object.entries(NAME_ADDRESSES).map(([path, to]): RouteObject => ({
            path,
            element: <KeepQuery to={to} />,
          })),
          ...Object.entries(OLD_PREFIXES).map(([from, to]): RouteObject => ({
            path: `${from}/*`,
            element: <NewPrefix from={from} to={to} />,
          })),
          { path: "/policies", element: <Navigate to={GOVERNANCE} replace /> },
          { path: "/policies/:name", element: <OldBaselineLink /> },
          { path: "/policy-versions/new", element: <OldEditorLink /> },
        ],
      },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];
