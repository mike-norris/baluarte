import { useState } from "react";

import { plain } from "../api/finance";
import { exportUrl, getReconciliation, type ReconGroup } from "../api/reconciliation";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { cardClass } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { stateLabel } from "../ui/stateLabel";

function View({
  id,
  title,
  groups,
  selected,
  onSelect,
}: {
  id: string;
  title: string;
  groups: ReconGroup[];
  selected: string | null;
  onSelect: (key: string | null) => void;
}) {
  return (
    <section aria-labelledby={id} className={`${cardClass} col-lg-6`}>
      <h2 id={id} className="card-title">
        {title}
      </h2>
      {groups.length === 0 ? (
        <p>No approved time in this month.</p>
      ) : (
        <div className="table-responsive">
          <table className="table table-vcenter">
            <thead>
              <tr>
                <th>{title === "By person" ? "Person" : "Work"}</th>
                <th>Hours</th>
                <th>CapEx</th>
                <th>OpEx</th>
                <th>Provisional</th>
              </tr>
            </thead>
            <tbody>
              {groups.map((g) => (
                <tr key={g.key} className={selected === g.key ? "table-active" : undefined}>
                  <td>
                    <button
                      type="button"
                      className="btn btn-link p-0"
                      aria-pressed={selected === g.key}
                      onClick={() => {
                        onSelect(selected === g.key ? null : g.key);
                      }}
                    >
                      {g.label}
                    </button>
                  </td>
                  <td>{plain(g.totals.hours)}</td>
                  <td>{plain(g.totals.capex)}</td>
                  <td>{plain(g.totals.opex)}</td>
                  <td>{plain(g.totals.provisional)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** A month's cost by person and by project and epic, which reconcile (M17.5). Finance only. */
export function ReconciliationPage() {
  const { session } = useAuth();
  const canExport =
    session.status === "signed_in" && session.user.permissions.includes("costs:export");
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));
  const [selected, setSelected] = useState<string | null>(null);
  const found = useLoad(`reconciliation-${month}`, (signal) => getReconciliation(month, signal));
  const data = found.data;
  const group = data
    ? [...data.by_person, ...data.by_work].find((g) => g.key === selected)
    : undefined;
  const keys = new Set(group?.line_keys ?? []);
  const balanced = data ? Object.values(data.difference).every((v) => Number(v) === 0) : false;

  return (
    <div className="stack-3">
      <PageHeader
        title="Reconciliation"
        subtitle="A month's labor cost by person and by project, from the same lines. Finance only."
      />
      <div className="d-flex gap-3 align-items-end flex-wrap">
        <label className="fw-medium">
          Month
          <input
            type="month"
            value={month}
            onChange={(event) => {
              if (event.currentTarget.value) {
                setMonth(event.currentTarget.value);
                setSelected(null);
              }
            }}
            className="form-control mt-1"
            style={{ maxWidth: "12rem" }}
          />
        </label>
        {canExport && (
          <a className="btn" href={exportUrl(month)} download>
            Download CSV and JSON Lines
          </a>
        )}
      </div>
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !data ? (
        <Loading label="Reconciling…" rows={4} />
      ) : (
        <>
          <section aria-labelledby="summary-title" className={cardClass}>
            <h2 id="summary-title" className="card-title">
              {data.month}{" "}
              <Badge tone={data.source === "closed" ? "success" : "secondary"}>
                {data.source === "closed" ? "Closed" : "Not closed"}
              </Badge>
            </h2>
            <p>
              Total {plain(data.totals.amount)} {data.reporting_currency ?? ""}: CapEx{" "}
              {plain(data.totals.capex)}, OpEx {plain(data.totals.opex)}, provisional{" "}
              {plain(data.totals.provisional)}; unpriced {plain(data.totals.unpriced_hours)} h.
            </p>
            <p className={balanced ? "text-success-emphasis" : "text-danger-emphasis"}>
              {balanced
                ? "By person and by work agree: the difference is zero."
                : "By person and by work differ. Report this: every line belongs to one person and one work group."}
            </p>
            <ul className="mb-0">
              <li>{String(data.pending_approvals)} timesheets waiting for approval</li>
              <li>{String(data.outstanding.length)} timesheet periods not approved, left out</li>
              <li>{String(data.missing.length)} periods with time missing</li>
              {data.source === "closed" && (
                <li>{String(data.adjustments.length)} adjustments posted by later closes</li>
              )}
            </ul>
          </section>
          <div className="row g-3">
            <View
              id="person-title"
              title="By person"
              groups={data.by_person}
              selected={selected}
              onSelect={setSelected}
            />
            <View
              id="work-title"
              title="By project and epic"
              groups={data.by_work}
              selected={selected}
              onSelect={setSelected}
            />
          </div>
          {group && (
            <section aria-labelledby="lines-title" className={cardClass}>
              <h2 id="lines-title" className="card-title">
                Lines for {group.label}
              </h2>
              <div className="table-responsive">
                <table className="table table-vcenter">
                  <thead>
                    <tr>
                      <th>Date</th>
                      <th>Work</th>
                      <th>Hours</th>
                      <th>Amount</th>
                      <th>State</th>
                      <th>Records</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.lines
                      .filter((line) => keys.has(line.line_key))
                      .map((line) => (
                        <tr key={line.line_key}>
                          <td>{line.work_date}</td>
                          <td>{line.reference ?? line.category ?? ""}</td>
                          <td>{plain(line.hours)}</td>
                          <td>{line.reporting_amount ? plain(line.reporting_amount) : ""}</td>
                          <td>{stateLabel(line.state)}</td>
                          <td className="text-secondary">
                            timesheet {String(line.timesheet_id)} v{String(line.timesheet_version)}
                            {line.rate_id ? `, rate ${String(line.rate_id)}` : ""}
                            {line.classification_id
                              ? `, classification ${String(line.classification_id)}`
                              : ""}
                            {line.policy_version_id
                              ? `, policy version ${String(line.policy_version_id)}`
                              : ""}
                          </td>
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
