import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { ProjectIdsField } from "../inventory/fields";

import {
  exceptionStates,
  listExceptions,
  type ExceptionFilters,
  type ExceptionPage,
  type ExceptionState,
  type PolicyException,
} from "../api/exceptions";
import { usePaged } from "../api/usePaged";
import { useLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import {
  exceptionStateLabels,
  readExceptionFilters,
  requesterName,
  writeExceptionFilters,
} from "../exceptions/format";
import { plural } from "../plural";
import { formatTime } from "../time";
import { Badge, type Tone } from "../ui/Badge";
import { EmptyState } from "../ui/EmptyState";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { ResponsiveTable, type Column } from "../ui/ResponsiveTable";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const stateTone: Record<ExceptionState, Tone> = {
  requested: "info",
  approved: "success",
  rejected: "danger",
  revoked: "secondary",
  expired: "secondary",
  replaced: "secondary",
};

function Filters({ filters }: { filters: ExceptionFilters }) {
  const [, setParams] = useSearchParams();

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const query = new URLSearchParams();
    for (const field of ["state", "project", "policy", "rule"]) {
      const value = form.get(field);
      if (typeof value === "string" && value.trim()) query.set(field, value.trim());
    }
    setParams(writeExceptionFilters(readExceptionFilters(query)));
  }

  const active = writeExceptionFilters(filters).size > 0;
  return (
    <form
      key={writeExceptionFilters(filters).toString()}
      onSubmit={apply}
      aria-label="Filter exceptions"
      className="card-body border-bottom row g-2 align-items-end mx-0"
    >
      <label className="form-label col-sm-6 col-lg-3 mb-0">
        State
        <select name="state" defaultValue={filters.state ?? ""} className="form-select mt-1">
          <option value="">Any</option>
          {exceptionStates.map((state) => (
            <option key={state} value={state}>
              {exceptionStateLabels[state]}
            </option>
          ))}
        </select>
      </label>
      <div className="col-sm-6 col-lg-3">
        <ProjectIdsField
          name="project"
          label="Project"
          multiple={false}
          initial={
            filters.project === undefined || filters.project === null ? "" : String(filters.project)
          }
        />
      </div>
      <label className="form-label col-sm-6 col-lg-3 mb-0">
        Policy name
        <input
          name="policy"
          defaultValue={filters.policy ?? ""}
          maxLength={63}
          className="form-control mt-1"
        />
      </label>
      <label className="form-label col-sm-6 col-lg-3 mb-0">
        Rule ID
        <input
          name="rule"
          defaultValue={filters.rule ?? ""}
          maxLength={63}
          className="form-control mt-1"
        />
      </label>
      <div className="col-12 btn-list">
        <button type="submit" className="btn">
          <Icon icon={ACTION_ICONS.filter} size="md" inButton />
          Apply filters
        </button>
        {active && (
          <Link to="/exceptions" className="btn btn-ghost-secondary">
            Clear
          </Link>
        )}
      </div>
    </form>
  );
}

const columns: readonly Column<PolicyException>[] = [
  {
    key: "exception",
    header: "Exception",
    rowHeader: true,
    render: (exception) => (
      <Link to={`/exceptions/${String(exception.id)}`} className="fw-medium">
        {`Exception ${String(exception.id)}`}
      </Link>
    ),
  },
  {
    key: "project",
    header: "Project",
    render: (exception) => exception.project.path,
  },
  {
    key: "rule",
    header: "Policy and rule",
    render: (exception) => `${exception.policy_name} / ${exception.rule_id}`,
  },
  {
    key: "state",
    header: "State",
    render: (exception) => (
      <>
        <Badge tone={stateTone[exception.state]}>{exceptionStateLabels[exception.state]}</Badge>
        {exception.in_force && <span className="ms-1 text-secondary">(in force)</span>}
      </>
    ),
  },
  { key: "by", header: "Requested by", render: requesterName, priority: 2 },
  {
    key: "expires",
    header: "Expires",
    render: (exception) => (
      <>
        <span className="text-nowrap">{formatTime(exception.expires_at)}</span>
        {exception.expiring && (
          <p className="small text-warning-emphasis mb-0">
            {exception.reassessment ? "Ends soon; reassessment waiting" : "Ends soon"}
          </p>
        )}
        {exception.reassesses_id !== null && (
          <p className="small text-secondary mb-0">
            {`Reassesses exception ${String(exception.reassesses_id)}`}
          </p>
        )}
      </>
    ),
    priority: 2,
  },
];

function Listing({ filters }: { filters: ExceptionFilters }) {
  const key = writeExceptionFilters(filters).toString();
  const first = useLoad(`exceptions?${key}`, (signal) => listExceptions(filters, null, signal));
  const paged = usePaged<PolicyException, ExceptionPage>(
    key,
    first,
    (page) => page.next_after_id,
    (after) => listExceptions(filters, after),
  );

  if (first.error) {
    return (
      <div className="card-body">
        <ErrorMessage error={first.error} retry={first.retry} />
      </div>
    );
  }
  if (first.loading) {
    return (
      <div className="card-body">
        <Loading label="Loading exceptions…" />
      </div>
    );
  }
  if (paged.items.length === 0) {
    return (
      <EmptyState
        title={key ? "No exceptions match these filters." : "No exceptions have been requested."}
      />
    );
  }
  const more = paged.next !== null ? " (more available)" : "";
  return (
    <>
      <ResponsiveTable
        caption="Policy exceptions"
        columns={columns}
        rows={paged.items}
        rowKey={(exception) => exception.id}
      />
      <div className="card-footer d-flex flex-wrap align-items-center gap-2">
        <p className="text-secondary mb-0 me-auto" aria-live="polite">
          {`Showing ${String(paged.items.length)} exceptions${more}.`}
        </p>
        {paged.next !== null && (
          <button
            type="button"
            onClick={() => void paged.loadMore()}
            disabled={paged.pending}
            className="btn"
          >
            {paged.pending ? "Loading…" : "Load more exceptions"}
          </button>
        )}
      </div>
      {paged.moreError && (
        <div className="card-body">
          <ErrorMessage error={paged.moreError} retry={() => void paged.loadMore()} />
        </div>
      )}
    </>
  );
}

const DAY_MS = 24 * 60 * 60 * 1000;

/** Approved exceptions ending within 30 days, soonest first, each one click from renewal. */
function ExpiryTimeline() {
  const approved = useLoad("exceptions:expiring", (signal) =>
    listExceptions({ state: "approved" }, null, signal),
  );
  const [now] = useState(() => Date.now());
  if (!approved.data) return null;
  function endsWithin(exception: PolicyException, days: number): boolean {
    return Date.parse(exception.expires_at) - now <= days * DAY_MS;
  }
  const soon = approved.data.items
    .filter((exception) => endsWithin(exception, 30))
    .sort((a, b) => a.expires_at.localeCompare(b.expires_at));
  if (soon.length === 0) return null;
  const thisWeek = soon.filter((exception) => endsWithin(exception, 7)).length;
  return (
    <section aria-label="Expiring soon" className="card card-body mb-3">
      <p className="mb-2">
        {`${plural(soon.length, "exception")} ${soon.length === 1 ? "expires" : "expire"} in the next 30 days`}
        {thisWeek > 0 ? `, ${String(thisWeek)} this week.` : "."}
        {" When one ends, its findings count as failing again."}
      </p>
      <ul className="list-unstyled mb-0">
        {soon.slice(0, 5).map((exception) => (
          <li key={exception.id}>
            <Link to={`/exceptions/${String(exception.id)}`}>
              {`${exception.rule_id} on ${exception.project.path}`}
            </Link>
            <span className="text-secondary">{` · ends ${formatTime(exception.expires_at)} · `}</span>
            <Link
              to={`/exceptions/${String(exception.id)}?reassess=1`}
              aria-label={`Reassess ${exception.rule_id} on ${exception.project.path}`}
            >
              Reassess
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ExceptionsPage() {
  const [params] = useSearchParams();
  const filters = readExceptionFilters(params);

  return (
    <section aria-labelledby="page-title">
      <PageHeader
        title="Exceptions"
        subtitle="Time-limited waivers of one rule for one project, approved by someone else."
      />
      <ExpiryTimeline />
      <div className="card">
        <Filters filters={filters} />
        <Listing filters={filters} />
      </div>
    </section>
  );
}
