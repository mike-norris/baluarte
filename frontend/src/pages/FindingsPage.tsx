import type { FormEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { ProjectIdsField } from "../inventory/fields";

import {
  listFindings,
  outcomes,
  severities,
  type Finding,
  type FindingFilters,
  type FindingPage,
} from "../api/evaluations";
import { usePaged } from "../api/usePaged";
import { useLoad } from "../api/useLoad";
import { useAsOf } from "../asof/context";
import { AsOfResult } from "../asof/AsOfResult";
import { ErrorMessage } from "../components/ErrorMessage";
import { ExportLink } from "../evidence/ExportLink";
import { findingsExportLink } from "../evidence/scope";
import { findingsPlanLink } from "../remediation/format";
import { PlanLink } from "../remediation/PlanLink";
import { EvaluationNote } from "../findings/EvaluationNote";
import {
  hasFindingFilters,
  readFindingFilters,
  withoutOwnerFilters,
  writeFindingFilters,
} from "../findings/filters";
import { FindingStateBadge, OutcomeBadge, SeverityBadge } from "../findings/badges";
import { FindingViews, findingChips } from "../findings/views";
import { outcomeLabels, severityLabels } from "../findings/format";
import { RuleName, ruleLabel } from "../findings/RuleName";
import { formatTime } from "../time";
import { useDeviceClass } from "../ui/device";
import { EmptyState } from "../ui/EmptyState";
import { ListFooter } from "../ui/ListFooter";
import { Loading } from "../ui/Loading";
import { Badge } from "../ui/Badge";
import { FilterChips } from "../ui/ListViews";
import { PageHeader } from "../ui/PageHeader";
import { ResponsiveTable, type Column } from "../ui/ResponsiveTable";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

function withoutTag(filters: FindingFilters): FindingFilters {
  const rest = { ...filters };
  delete rest.tag;
  return rest;
}

function Filters({ filters }: { filters: FindingFilters }) {
  const [params, setParams] = useSearchParams();

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const query = new URLSearchParams();
    for (const field of [
      "state",
      "outcome",
      "severity",
      "project",
      "policy",
      "rule",
      "overdue",
      "owner",
    ]) {
      const value = form.get(field);
      if (typeof value === "string" && value.trim()) query.set(field, value.trim());
    }
    // The rule type and tag come from links (such as Labels and Manager), not the form; keep them.
    if (filters.rule_type) query.set("rule_type", filters.rule_type);
    if (filters.tag) query.set("tag", filters.tag);
    const next = writeFindingFilters(readFindingFilters(query));
    const asOf = params.get("as_of");
    if (asOf) next.set("as_of", asOf);
    setParams(next);
  }

  return (
    // Remount when the URL changes so the fields follow navigation.
    <form
      key={writeFindingFilters(filters).toString()}
      onSubmit={apply}
      aria-label="Filter findings"
      className="card-body border-bottom row g-2 align-items-end mx-0"
    >
      <label className="form-label col-6 col-md-4 col-xl-2 mb-0">
        State
        <select name="state" defaultValue={filters.state ?? ""} className="form-select mt-1">
          <option value="">Any</option>
          <option value="open">Open</option>
          <option value="resolved">Resolved</option>
          <option value="excepted">Excepted</option>
        </select>
      </label>
      <label className="form-label col-6 col-md-4 col-xl-2 mb-0">
        Latest outcome
        <select name="outcome" defaultValue={filters.outcome ?? ""} className="form-select mt-1">
          <option value="">Any</option>
          {outcomes.map((outcome) => (
            <option key={outcome} value={outcome}>
              {outcomeLabels[outcome]}
            </option>
          ))}
        </select>
      </label>
      <label className="form-label col-6 col-md-4 col-xl-2 mb-0">
        Severity
        <select name="severity" defaultValue={filters.severity ?? ""} className="form-select mt-1">
          <option value="">Any</option>
          {severities.map((severity) => (
            <option key={severity} value={severity}>
              {severityLabels[severity]}
            </option>
          ))}
        </select>
      </label>
      <label className="form-label col-6 col-md-4 col-xl-2 mb-0">
        Deadline
        <select
          name="overdue"
          defaultValue={filters.overdue === undefined ? "" : String(filters.overdue)}
          className="form-select mt-1"
        >
          <option value="">Any</option>
          <option value="true">Overdue</option>
          <option value="false">Not overdue</option>
        </select>
      </label>
      <label className="form-label col-6 col-md-4 col-xl-2 mb-0">
        Owner
        <select
          name="owner"
          defaultValue={filters.owner === "me" || filters.owner === "none" ? filters.owner : ""}
          className="form-select mt-1"
        >
          <option value="">Anyone</option>
          <option value="me">Mine</option>
          <option value="none">No owner</option>
        </select>
      </label>
      <label className="form-label col-6 col-md-4 col-xl-2 mb-0">
        Policy name
        <input
          name="policy"
          defaultValue={filters.policy ?? ""}
          maxLength={63}
          className="form-control mt-1"
        />
      </label>
      <label className="form-label col-6 col-md-4 col-xl-2 mb-0">
        Rule ID
        <input
          name="rule"
          defaultValue={filters.rule ?? ""}
          maxLength={63}
          className="form-control mt-1"
        />
      </label>
      <div className="col-6 col-md-4 col-xl-2">
        <ProjectIdsField
          name="project"
          label="Project"
          multiple={false}
          initial={
            filters.project === undefined || filters.project === null ? "" : String(filters.project)
          }
        />
      </div>
      {filters.tag && (
        <p className="col-12 mb-0">
          {`Projects tagged ${filters.tag.replace(":", "=")} only. `}
          <Link to={`?${writeFindingFilters(withoutTag(filters)).toString()}`}>
            Remove the tag filter
          </Link>
        </p>
      )}
      <div className="col-12 btn-list">
        <button type="submit" className="btn">
          <Icon icon={ACTION_ICONS.filter} size="md" inButton />
          Apply filters
        </button>
        {hasFindingFilters(filters) && (
          <Link to="/findings" className="btn btn-ghost-secondary">
            Clear
          </Link>
        )}
      </div>
    </form>
  );
}

function StateCell({ finding }: { finding: Finding }) {
  return (
    <>
      <FindingStateBadge state={finding.state} />
      {finding.state === "excepted" && finding.exception && (
        <span className="d-block small text-secondary">
          {`until ${formatTime(finding.exception.expires_at)}; not passing`}
        </span>
      )}
      {finding.state === "resolved" && finding.resolution === "project_archived" && (
        <span className="d-block small text-secondary">project archived; not checked</span>
      )}
      {finding.state === "resolved" && finding.resolution === "project_removed" && (
        <span className="d-block small text-secondary">project no longer exists</span>
      )}
    </>
  );
}

function DueCell({ finding }: { finding: Finding }) {
  if (!finding.due_on || finding.state === "resolved") return <>—</>;
  return (
    <span className="text-nowrap">
      {finding.due_on}
      {finding.overdue && (
        <span className="d-block">
          <Badge tone="danger">Overdue</Badge>
        </span>
      )}
    </span>
  );
}

const columns: readonly Column<Finding>[] = [
  {
    key: "project",
    header: "Project",
    rowHeader: true,
    render: (finding) => (
      <Link to={`/findings/${String(finding.id)}`} className="fw-medium text-break">
        {finding.project.path}
      </Link>
    ),
  },
  {
    key: "rule",
    header: "Rule",
    render: (finding) => (
      <RuleName ruleType={finding.latest_evaluation?.rule_type} ruleId={finding.rule_id} />
    ),
  },
  {
    key: "policy",
    header: "Baseline",
    render: (finding) => (
      <>
        {finding.policy.name}{" "}
        <span className="text-secondary">{`v${String(finding.policy.version)}`}</span>
      </>
    ),
    priority: 3,
  },
  {
    key: "severity",
    header: "Severity",
    render: (finding) => <SeverityBadge severity={finding.severity} />,
  },
  { key: "state", header: "State", render: (finding) => <StateCell finding={finding} /> },
  {
    key: "outcome",
    header: "Latest outcome",
    render: (finding) => <OutcomeBadge outcome={finding.latest_outcome} />,
    priority: 2,
  },
  {
    key: "owner",
    header: "Owner",
    render: (finding) => finding.owner?.name ?? "—",
    priority: 2,
  },
  {
    key: "due",
    header: "Due",
    render: (finding) => <DueCell finding={finding} />,
  },
  {
    key: "first",
    header: "First seen",
    render: (finding) => <span className="text-nowrap">{formatTime(finding.first_seen_at)}</span>,
    priority: 3,
  },
  {
    key: "last",
    header: "Last seen",
    render: (finding) => <span className="text-nowrap">{formatTime(finding.last_seen_at)}</span>,
    priority: 2,
  },
];

/** Loaded findings by policy and rule, widest first, each with one fix for all of them. */
interface RuleGroup {
  policy: string;
  rule: string;
  ruleType: string | undefined;
  count: number;
}

export function byRule(items: readonly Finding[]): RuleGroup[] {
  const groups = new Map<string, RuleGroup>();
  for (const finding of items) {
    const key = `${finding.policy.name}/${finding.rule_id}`;
    const group = groups.get(key) ?? {
      policy: finding.policy.name,
      rule: finding.rule_id,
      ruleType: finding.latest_evaluation?.rule_type,
      count: 0,
    };
    group.count += 1;
    groups.set(key, group);
  }
  return [...groups.values()].sort((a, b) => b.count - a.count || a.rule.localeCompare(b.rule));
}

function RuleGroups({
  items,
  filters,
  more,
}: {
  items: readonly Finding[];
  filters: FindingFilters;
  more: boolean;
}) {
  return (
    <div className="table-responsive">
      <table className="table table-vcenter card-table mb-0">
        <caption className="visually-hidden">Findings by rule</caption>
        <thead>
          <tr>
            <th scope="col">Rule</th>
            <th scope="col">Baseline</th>
            <th scope="col">{more ? "Findings loaded" : "Findings"}</th>
            <th scope="col">Fix</th>
          </tr>
        </thead>
        <tbody>
          {byRule(items).map(({ policy, rule, ruleType, count }) => {
            const plan = findingsPlanLink({ policy, rule });
            return (
              <tr key={`${policy}/${rule}`} data-keyrow>
                <th scope="row" className="fw-medium">
                  <RuleName ruleType={ruleType} ruleId={rule} />
                </th>
                <td>{policy}</td>
                <td>
                  <Link
                    to={`/findings?${writeFindingFilters({ ...filters, policy, rule }).toString()}`}
                    aria-label={`${String(count)} findings for ${ruleLabel(ruleType, rule)} in ${policy}`}
                  >
                    {String(count)}
                  </Link>
                </td>
                <td>
                  {plan && (
                    <PlanLink label={count > 1 ? "Plan one fix for all" : "Plan a fix"} {...plan} />
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Listing({ filters: asked, grouped }: { filters: FindingFilters; grouped: boolean }) {
  const asOf = useAsOf();
  // Owners and deadlines are today's only: in a point-in-time view their filters are left out.
  const filters = asOf ? withoutOwnerFilters(asked) : asked;
  const ignored = asOf !== null && (asked.overdue !== undefined || asked.owner !== undefined);
  const key = `${writeFindingFilters(filters).toString()}@${asOf ?? "now"}`;
  const first = useLoad(`findings?${key}`, (signal) => listFindings(filters, null, signal, asOf));
  const paged = usePaged<Finding, FindingPage>(
    key,
    first,
    (page) => page.next_after_id,
    (after) => listFindings(filters, after, undefined, asOf),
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
        <Loading label="Loading findings…" />
      </div>
    );
  }
  if (paged.items.length === 0) {
    return (
      <>
        <div className="card-body pb-0">
          <AsOfResult answer={first.data} />
        </div>
        <EmptyState
          title={
            hasFindingFilters(filters)
              ? "No findings match these filters."
              : "No findings yet. A finding opens when a rule fails; it does not mean every rule passed."
          }
        />
      </>
    );
  }
  return (
    <>
      <div className="card-body pb-0">
        <AsOfResult answer={first.data} />
        {ignored && (
          <p className="text-secondary small">
            Owners and deadlines have no history, so those filters are left out of this view.
          </p>
        )}
      </div>
      {grouped ? (
        <RuleGroups items={paged.items} filters={filters} more={paged.next !== null} />
      ) : (
        <ResponsiveTable
          caption="Findings"
          columns={columns}
          rows={paged.items}
          rowKey={(finding) => finding.id}
        />
      )}
      <ListFooter
        noun="findings"
        shown={paged.items.length}
        hasMore={paged.next !== null}
        pending={paged.pending}
        error={paged.moreError}
        onMore={() => void paged.loadMore()}
      />
    </>
  );
}

export function FindingsPage() {
  const [params] = useSearchParams();
  const filters = readFindingFilters(params);
  const planLink = findingsPlanLink(filters);
  const device = useDeviceClass();
  const asOf = useAsOf();
  // Filters the views and chips cannot show keep the form open.
  const openFilters = Boolean(filters.rule_type);
  const grouped = params.get("group") === "rule";
  const groupHref = (rule: boolean) => {
    const next = new URLSearchParams(params);
    if (rule) next.set("group", "rule");
    else next.delete("group");
    const query = next.toString();
    return query ? `/findings?${query}` : "/findings";
  };

  return (
    <section aria-labelledby="page-title">
      <PageHeader title="Findings" subtitle="Rules a project failed, followed until they pass." />
      <EvaluationNote />
      <div className="d-flex flex-column gap-1 mb-3">
        <ExportLink label="Export evidence for this view" {...findingsExportLink(filters)} />
        {planLink && device !== "phone" && (
          <PlanLink label="Plan a dry-run fix for this view" {...planLink} />
        )}
      </div>
      <FindingViews filters={filters} past={asOf !== null} />
      <div className="card">
        <div className="card-body border-bottom py-2">
          <div className="d-flex flex-wrap align-items-center gap-2">
            <FilterChips chips={findingChips(filters, asOf)} />
            <nav
              data-help="findings-group"
              aria-label="Show findings as"
              className="btn-group btn-group-sm ms-auto"
            >
              <Link
                to={groupHref(false)}
                className={`btn ${grouped ? "" : "btn-primary"}`}
                aria-current={grouped ? undefined : "page"}
              >
                List
              </Link>
              <Link
                to={groupHref(true)}
                className={`btn ${grouped ? "btn-primary" : ""}`}
                aria-current={grouped ? "page" : undefined}
              >
                By rule
              </Link>
            </nav>
          </div>
          <details className="mt-1" open={openFilters} data-help="findings-filters">
            <summary className="text-secondary small">More filters</summary>
            <Filters filters={filters} />
          </details>
        </div>
        <Listing filters={filters} grouped={grouped} />
      </div>
    </section>
  );
}
