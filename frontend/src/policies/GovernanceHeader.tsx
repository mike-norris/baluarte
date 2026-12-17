import type { ReactNode } from "react";
import { Link, useLocation } from "react-router";

import { listPolicyChanges } from "../api/policies";
import { useLoad } from "../api/useLoad";
import { APPLY_VIEW, CHANGES_VIEW, GOVERNANCE } from "./format";
import { activeNavPath, navItems, navTitle } from "../navigation";
import { PageHeader } from "../ui/PageHeader";

/**
 * Whether baseline changes need a second person, and how many wait for one. Shown on every
 * Governance view; when it cannot be read it shows nothing rather than guessing.
 */
export function ReviewStatus() {
  const pending = useLoad("policy-changes:proposed", (signal) =>
    listPolicyChanges({ state: "proposed" }, signal),
  );
  const page = pending.data;
  if (!page) return null;
  const waiting = page.items.length;
  const count = page.next_before_id === null ? String(waiting) : `${String(waiting)}+`;
  if (!page.review_required) {
    return (
      <p role="status" className="alert alert-warning text-body">
        <span className="fw-medium">Baseline changes take effect without review.</span>
        {" New versions and where baselines apply change as soon as one person saves them. An "}
        administrator can require a second person to approve them in Settings.
        {waiting > 0 && (
          <>
            {` ${count} earlier ${waiting === 1 ? "proposal is" : "proposals are"} still waiting: `}
            <Link to={CHANGES_VIEW}>review them</Link>.
          </>
        )}
      </p>
    );
  }
  if (waiting === 0) return null;
  return (
    <p role="status" className="alert alert-info text-body">
      {`${count} baseline ${waiting === 1 ? "change is" : "changes are"} waiting for review. `}
      <Link to={CHANGES_VIEW}>Review changes</Link>
    </p>
  );
}

/** Views whose changes the baseline review rule governs. */
const REVIEWED_VIEWS: readonly string[] = [GOVERNANCE, APPLY_VIEW, CHANGES_VIEW];

/** A Governance view's heading, with the review status on baseline views. */
export function GovernanceHeader({ intro, action }: { intro: ReactNode; action?: ReactNode }) {
  const { pathname } = useLocation();
  const current = activeNavPath(pathname);
  const item = navItems.find((entry) => entry.path === current);
  return (
    <>
      <PageHeader title={item ? navTitle(item) : "Governance"} subtitle={intro} actions={action} />
      {current && REVIEWED_VIEWS.includes(current) && <ReviewStatus />}
    </>
  );
}
