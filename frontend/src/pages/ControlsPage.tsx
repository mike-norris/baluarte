import { Link, useSearchParams } from "react-router";

import {
  controlPath,
  controlStatuses,
  frameworkIds,
  listControls,
  listMappingChanges,
  type Control,
  type ControlStatus,
  type FrameworkId,
} from "../api/controls";
import { useLoad } from "../api/useLoad";
import { useAsOf } from "../asof/context";
import { AsOfResult } from "../asof/AsOfResult";
import { ErrorMessage } from "../components/ErrorMessage";
import { frameworkLabels, ruleTypeLabel, statusLabels } from "../controls/format";
import { StatusBadge } from "../controls/StatusBadge";
import { APPLY_VIEW, CHANGES_VIEW } from "../policies/format";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/EmptyState";
import { Loading } from "../ui/Loading";
import { plural } from "../plural";
import { PageHeader } from "../ui/PageHeader";
import { ResponsiveTable, type Column } from "../ui/ResponsiveTable";

function readFramework(value: string | null): FrameworkId {
  return frameworkIds.find((id) => id === value) ?? "soc2";
}

function readStatus(value: string | null): ControlStatus | "" {
  return controlStatuses.find((status) => status === value) ?? "";
}

function Mapped({ control }: { control: Control }) {
  if (control.mapped.length === 0) return <span className="text-secondary">None</span>;
  return (
    <ul className="list-unstyled mb-0">
      {control.mapped.map((rule) => (
        <li key={rule.rule_type}>
          {ruleTypeLabel(rule.rule_type)}{" "}
          <Badge tone="secondary">{rule.source === "default" ? "Built in" : "Organization"}</Badge>
        </li>
      ))}
    </ul>
  );
}

function Results({ control }: { control: Control }) {
  const { counts } = control;
  const compensated = counts.compensated ?? 0;
  if (counts.pass + counts.fail + counts.unknown + counts.excepted + compensated === 0) {
    return <span className="text-secondary">No results</span>;
  }
  return (
    <span className="text-nowrap tabular-nums">
      {`${String(counts.pass)} pass, ${String(counts.fail)} fail, ${String(counts.unknown)} unknown`}
      {counts.excepted > 0 && `, ${String(counts.excepted)} excepted`}
      {compensated > 0 && `, ${String(compensated)} compensated`}
      <span className="d-block small text-secondary">{`${String(counts.projects)} projects`}</span>
    </span>
  );
}

/** Mapping changes waiting for someone else's approval; nothing is shown when it can't be read. */
function PendingNotice() {
  const pending = useLoad("control-mapping:proposed", (signal) =>
    listMappingChanges("proposed", signal),
  );
  const waiting = pending.data?.items.length ?? 0;
  if (waiting === 0) return null;
  return (
    <p role="status" className="alert alert-info text-body">
      {`${String(waiting)} mapping ${waiting === 1 ? "change is" : "changes are"} waiting for review. `}
      <Link to={CHANGES_VIEW}>Review changes</Link>
    </p>
  );
}

/** The weakest link for a control's status, and where it is put right; null when nothing is owed. */
export function nextStep(control: Control): { gap: string; label: string; to: string } | null {
  const evidence = `/evidence-items?${new URLSearchParams({
    framework: control.framework,
    control: control.id,
  }).toString()}`;
  const detail = controlPath(control.framework, control.id);
  switch (control.status) {
    case "not_met":
      return {
        gap: plural(control.counts.fail, "failing result"),
        label: "See the failing rules",
        to: detail,
      };
    case "review_overdue":
      return { gap: "Its review is overdue", label: "Review it", to: detail };
    case "unknown":
      return { gap: "Results could not be decided", label: "Check collection", to: "/connections" };
    case "no_results":
      return { gap: "No baseline checks its rules", label: "Apply a baseline", to: APPLY_VIEW };
    case "not_covered":
      return { gap: "No rule covers it", label: "Add evidence", to: evidence };
    case "manual":
      return { gap: "Met outside Baluarte", label: "Keep its evidence", to: evidence };
    default:
      return null;
  }
}

function NextStep({ control }: { control: Control }) {
  const step = nextStep(control);
  if (!step) return <span className="text-secondary">Nothing owed</span>;
  return (
    <span>
      <span className="d-block small text-secondary">{step.gap}</span>
      <Link to={step.to}>{step.label}</Link>
    </span>
  );
}

/** Statuses that rules cannot decide, left out of readiness. */
const UNCHECKED: ReadonlySet<ControlStatus> = new Set(["not_applicable", "not_covered", "manual"]);

/** Of the controls rules can check, the share met: "12 of 20 (60%)". */
export function readiness(controls: readonly Control[]): { met: number; checkable: number } {
  const checkable = controls.filter((control) => !UNCHECKED.has(control.status));
  return { met: checkable.filter((c) => c.status === "met").length, checkable: checkable.length };
}

function Readiness({ controls, framework }: { controls: readonly Control[]; framework: string }) {
  const { met, checkable } = readiness(controls);
  if (checkable === 0) return null;
  const share = Math.round((met * 100) / checkable);
  return (
    <div className="mb-3">
      <div className="d-flex justify-content-between small mb-1">
        <span className="fw-medium">{`${framework} readiness`}</span>
        <span>{`${String(met)} of ${String(checkable)} checkable controls met (${String(share)}%)`}</span>
      </div>
      <div
        className="progress"
        role="meter"
        aria-label={`${framework} readiness`}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={share}
        aria-valuetext={`${String(met)} of ${String(checkable)} checkable controls met`}
      >
        <div className="progress-bar bg-success" style={{ width: `${String(share)}%` }} />
      </div>
    </div>
  );
}

/** Framework controls, the baseline rules that count toward each, and their posture. */
export function ControlsPage() {
  const [params, setParams] = useSearchParams();
  const framework = readFramework(params.get("framework"));
  const status = readStatus(params.get("status"));
  const asOf = useAsOf();
  const loaded = useLoad(`controls:${framework}@${asOf ?? "now"}`, (signal) =>
    listControls(framework, signal, asOf),
  );

  function choose(next: { framework?: FrameworkId; status?: ControlStatus | "" }) {
    const query = new URLSearchParams();
    if (asOf) query.set("as_of", asOf);
    const nextFramework = next.framework ?? framework;
    const nextStatus = next.status ?? status;
    if (nextFramework !== "soc2") query.set("framework", nextFramework);
    if (nextStatus) query.set("status", nextStatus);
    setParams(query);
  }

  const columns: readonly Column<Control>[] = [
    {
      key: "control",
      header: "Control",
      rowHeader: true,
      render: (control) => (
        <>
          <Link to={controlPath(control.framework, control.id)} className="fw-medium">
            {control.id}
          </Link>
          <span className="d-block">{control.title}</span>
          <span className="d-block small text-secondary">{control.area}</span>
        </>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (control) => <StatusBadge status={control.status} />,
    },
    {
      key: "mapped",
      header: "Mapped rules",
      render: (control) => <Mapped control={control} />,
      priority: 3,
    },
    {
      key: "results",
      header: "Results",
      render: (control) => <Results control={control} />,
      priority: 2,
    },
    {
      key: "next",
      header: "Next step",
      render: (control) => <NextStep control={control} />,
    },
  ];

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
        <Loading label="Loading controls…" />
      </div>
    );
  } else {
    const all = loaded.data.controls;
    const shown = status ? all.filter((control) => control.status === status) : all;
    const tally = new Map<ControlStatus, number>();
    for (const control of all) tally.set(control.status, (tally.get(control.status) ?? 0) + 1);
    body = (
      <>
        <div className="card-body border-bottom">
          <AsOfResult answer={loaded.data} />
          <Readiness controls={all} framework={frameworkLabels[framework]} />
          <div className="d-flex flex-wrap align-items-end gap-3">
            <label className="form-label mb-0">
              Status
              <select
                value={status}
                onChange={(event) => {
                  choose({ status: readStatus(event.target.value) });
                }}
                className="form-select mt-1"
              >
                <option value="">Any</option>
                {controlStatuses.map((item) => (
                  <option key={item} value={item}>
                    {statusLabels[item]}
                  </option>
                ))}
              </select>
            </label>
            <p className="text-secondary mb-0">
              {controlStatuses
                .filter((item) => tally.has(item))
                .map((item) => `${String(tally.get(item))} ${statusLabels[item].toLowerCase()}`)
                .join(", ")}
              {` (mapping version ${loaded.data.mapping_version})`}
            </p>
          </div>
        </div>
        {shown.length === 0 ? (
          <EmptyState title="No control has this status." />
        ) : (
          <ResponsiveTable
            caption={`${frameworkLabels[framework]} controls`}
            columns={columns}
            rows={shown}
            rowKey={(control) => control.id}
          />
        )}
      </>
    );
  }

  return (
    <section aria-labelledby="page-title">
      <PageHeader
        title="Controls"
        subtitle="Which rules count toward each control. Not a certification: your auditor decides."
      />
      <PendingNotice />
      <div className="card">
        <div className="card-header">
          <nav aria-label="Frameworks">
            <ul className="nav nav-tabs card-header-tabs flex-nowrap overflow-auto">
              {frameworkIds.map((id) => (
                <li key={id} className="nav-item">
                  <button
                    type="button"
                    aria-current={id === framework ? "page" : undefined}
                    onClick={() => {
                      choose({ framework: id, status: "" });
                    }}
                    className={`nav-link text-nowrap ${id === framework ? "active" : ""}`}
                  >
                    {frameworkLabels[id]}
                  </button>
                </li>
              ))}
            </ul>
          </nav>
        </div>
        {body}
      </div>
    </section>
  );
}
