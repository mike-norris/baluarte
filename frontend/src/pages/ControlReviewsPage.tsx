import { Link } from "react-router";

import {
  getReviewStandings,
  outcomeLabels,
  periodText,
  unitLabels,
  type ReviewStanding,
} from "../api/controlReviews";
import { accountableName, ownControlPath } from "../api/ownControls";
import { useLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/EmptyState";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { ResponsiveTable, type Column } from "../ui/ResponsiveTable";

/** What the control needs now, most urgent first. */
function standing(row: ReviewStanding) {
  if (!row.reviewed) return <span className="text-secondary">Not reviewed on a schedule</span>;
  if (!row.accountable) return <Badge tone="warning">No one to ask</Badge>;
  return (
    <span className="d-flex flex-wrap gap-1">
      {row.overdue.length > 0 && (
        <Badge tone="danger">
          {row.overdue.length === 1 ? "1 overdue" : `${String(row.overdue.length)} overdue`}
        </Badge>
      )}
      {row.due && <Badge tone="warning">{`Due by ${row.due.end}`}</Badge>}
      {row.overdue.length === 0 && !row.due && row.next && (
        <span className="text-secondary">{`Next due by ${row.next.end}`}</span>
      )}
      {row.problem && <Badge tone="danger">Owner reports a problem</Badge>}
    </span>
  );
}

const columns: Column<ReviewStanding>[] = [
  {
    key: "control",
    header: "Control",
    priority: 1,
    render: (row) => (
      <span>
        <Link to={ownControlPath(row.control_id)} className="fw-medium">
          {row.key}
        </Link>{" "}
        {row.name}
        {row.reviewed && (
          <span className="d-block small text-secondary">{unitLabels[row.reviewed]}</span>
        )}
      </span>
    ),
  },
  {
    key: "accountable",
    header: "Accountable person",
    render: (row) => accountableName(row.accountable),
  },
  { key: "standing", header: "Now", priority: 1, render: standing },
  {
    key: "last",
    header: "Last review",
    priority: 2,
    render: (row) =>
      row.last_review ? (
        <span>
          {outcomeLabels[row.last_review.outcome]}
          <span className="d-block small text-secondary">
            {periodText({ start: row.last_review.period_start, end: row.last_review.period_end })}
          </span>
        </span>
      ) : (
        <span className="text-secondary">None yet</span>
      ),
  },
];

/** Most urgent first: problems, then missed reviews, then no one to ask, then due ones. */
function urgency(row: ReviewStanding): number {
  if (row.problem) return 0;
  if (row.overdue.length > 0) return 1;
  if (row.reviewed && !row.accountable) return 2;
  if (row.due) return 3;
  return 4;
}

/** Every own control's reviews for the compliance officer: what is missed, due and reported. */
export function ControlReviewsPage() {
  const loaded = useLoad("control-review-standings", getReviewStandings);
  let body;
  if (loaded.error) {
    body = (
      <div className="card-body">
        <ErrorMessage error={loaded.error} retry={loaded.retry} />
      </div>
    );
  } else if (!loaded.data) {
    body = (
      <div className="card-body">
        <Loading label="Loading control reviews…" />
      </div>
    );
  } else if (loaded.data.controls.length === 0) {
    body = (
      <EmptyState title="No controls of your own yet">
        Add your controls in <Link to="/own-controls">Our controls</Link>, with an accountable
        person and how often each is checked.
      </EmptyState>
    );
  } else {
    const rows = [...loaded.data.controls].sort((a, b) => urgency(a) - urgency(b));
    body = (
      <ResponsiveTable
        caption="Control reviews"
        columns={columns}
        rows={rows}
        rowKey={(row) => row.control_id}
      />
    );
  }
  return (
    <section aria-labelledby="page-title">
      <PageHeader
        title="Control reviews"
        subtitle="Each control's accountable person confirms it works, on a fixed schedule. Missed reviews stay due until done."
      />
      <div className="card">{body}</div>
    </section>
  );
}
