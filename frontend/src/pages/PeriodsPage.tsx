import { useState } from "react";
import { Link } from "react-router";

import { plain } from "../api/finance";
import { personName } from "../api/manager";
import { closeMonth, getPeriods, reopenMonth, type Close } from "../api/periods";
import { errorReasons } from "../api/send";
import { getCosts, monthOf } from "../api/costs";
import { useLoad } from "../api/useLoad";
import { closeSteps } from "../closing/steps";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { stateLabel } from "../ui/stateLabel";

const KINDS = { added: "Added", changed: "Changed", removed: "Removed" } as const;

function ReopenForm({
  close,
  busy,
  onReopen,
}: {
  close: Close;
  busy: boolean;
  onReopen: (reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  return (
    <form
      className="d-flex gap-1"
      onSubmit={(event) => {
        event.preventDefault();
        onReopen(reason.trim());
      }}
    >
      <input
        required
        aria-label={`Why reopen ${close.month}`}
        placeholder="Reason"
        value={reason}
        maxLength={2000}
        onChange={(event) => {
          setReason(event.currentTarget.value);
        }}
        className="form-control form-control-sm"
      />
      <button type="submit" className="btn btn-sm" disabled={busy || !reason.trim()}>
        Reopen
      </button>
    </form>
  );
}

/** Closed months, the next month to close and adjustments waiting to be posted. */
/** ``2026-11`` as "November 2026". */
function monthName(month: string): string {
  const date = new Date(`${month}-01T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return month;
  return date.toLocaleString("en", { month: "long", year: "numeric", timeZone: "UTC" });
}

function Checklist({ month }: { month: string }) {
  const [today] = useState(() => new Date().toISOString().slice(0, 10));
  const { since, until } = monthOf(`${month}-01`);
  const costs = useLoad(`close-costs?${month}`, (signal) => getCosts(since, until, signal));
  if (costs.error) return <ErrorMessage error={costs.error} retry={costs.retry} />;
  if (!costs.data) return <Loading label="Checking the month…" rows={2} />;
  const steps = closeSteps(month, costs.data.totals, today);
  const done = steps.filter((step) => step.done).length;
  return (
    <div className="mb-3">
      <div
        className="progress mb-2"
        role="progressbar"
        aria-label={`Ready to close ${monthName(month)}`}
        aria-valuenow={done}
        aria-valuemin={0}
        aria-valuemax={steps.length}
      >
        <div
          className="progress-bar bg-success"
          style={{ width: `${String((done / steps.length) * 100)}%` }}
        />
      </div>
      <ul className="list-unstyled mb-0" aria-label={`Before closing ${monthName(month)}`}>
        {steps.map((step) => (
          <li key={step.label} className="d-flex gap-2 align-items-start py-1">
            <Badge tone={step.done ? "success" : "warning"}>{step.done ? "Done" : "To do"}</Badge>
            <span>
              <span className="fw-medium">{step.label}</span>
              {!step.done && (
                <span className="d-block text-secondary">
                  {step.detail} {step.to && <Link to={step.to}>Fix it</Link>}
                </span>
              )}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function PeriodsPage() {
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const canClose =
    session.status === "signed_in" && session.user.permissions.includes("periods:close");
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [month, setMonth] = useState("");
  const [note, setNote] = useState("");
  const found = useLoad(`periods#${String(version)}`, (signal) => getPeriods(signal));

  async function run(change: () => Promise<unknown>, done: string) {
    setBusy(true);
    setProblems([]);
    try {
      await change();
      setMessage(done);
      setVersion((value) => value + 1);
    } catch (error) {
      const apiError = asApiError(error);
      setProblems([apiError.message, ...errorReasons(apiError)]);
    } finally {
      setBusy(false);
    }
  }

  const latest = found.data?.closes.find((c) => c.reopened_at === null);
  const target = month || found.data?.next_month || "";
  return (
    <div className="stack-3">
      <PageHeader
        title="Closing"
        subtitle="Close each month's labor cost; later changes post as adjustments to the next close."
      />
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading closes…" rows={3} />
      ) : (
        <>
          {canClose && (
            <section aria-labelledby="close-title" className={cardClass}>
              <h2 id="close-title" className="card-title">
                Close a month
              </h2>
              <p className="text-secondary">
                Months close in order, once they have ended. Only approved time is included; time
                not yet approved is listed in the close and priced later as an adjustment.
              </p>
              {target && <Checklist month={target} />}
              <form
                className="row g-2 align-items-end"
                onSubmit={(event) => {
                  event.preventDefault();
                  void run(() => closeMonth(target, note, csrf), `Closed ${monthName(target)}.`);
                }}
              >
                <label className="col-sm-3 fw-medium">
                  Month
                  <input
                    type="month"
                    required
                    value={target}
                    onChange={(event) => {
                      setMonth(event.currentTarget.value);
                    }}
                    className="form-control mt-1"
                  />
                </label>
                <label className="col-sm-6 fw-medium">
                  Note
                  <input
                    value={note}
                    maxLength={2000}
                    onChange={(event) => {
                      setNote(event.currentTarget.value);
                    }}
                    className="form-control mt-1"
                  />
                </label>
                <div className="col-sm-3">
                  <button type="submit" className="btn btn-primary" disabled={busy || !target}>
                    {target ? `Close ${monthName(target)}` : "Close the month"}
                  </button>
                </div>
              </form>
            </section>
          )}
          <section aria-labelledby="pending-title" className={cardClass}>
            <h2 id="pending-title" className="card-title">
              Waiting to be posted
            </h2>
            {found.data.pending_adjustments.length === 0 ? (
              <p>No closed month has changed since it closed.</p>
            ) : (
              <div className="table-responsive">
                <table className="table table-vcenter">
                  <thead>
                    <tr>
                      <th>Month</th>
                      <th>Date</th>
                      <th>Work</th>
                      <th>Change</th>
                      <th>Amount</th>
                      <th>CapEx</th>
                      <th>OpEx</th>
                    </tr>
                  </thead>
                  <tbody>
                    {found.data.pending_adjustments.map((a) => (
                      <tr key={a.line_key}>
                        <td>{a.month}</td>
                        <td>{a.work_date}</td>
                        <td>{a.reference ?? a.category ?? ""}</td>
                        <td>
                          {KINDS[a.kind]}
                          {a.previous_state && a.state && a.previous_state !== a.state
                            ? ` (${stateLabel(a.previous_state).toLowerCase()} to ${stateLabel(a.state).toLowerCase()})`
                            : ""}
                        </td>
                        <td>{plain(a.amount_delta)}</td>
                        <td>{plain(a.capex_delta)}</td>
                        <td>{plain(a.opex_delta)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          <section aria-labelledby="closes-title" className={cardClass}>
            <h2 id="closes-title" className="card-title">
              Closes
            </h2>
            {found.data.closes.length === 0 ? (
              <p>No month has been closed yet.</p>
            ) : (
              <div className="table-responsive">
                <table className="table table-vcenter">
                  <thead>
                    <tr>
                      <th>Month</th>
                      <th>Actual</th>
                      <th>Provisional</th>
                      <th>Adjustments</th>
                      <th>Outstanding</th>
                      <th>Closed</th>
                      <th>State</th>
                    </tr>
                  </thead>
                  <tbody>
                    {found.data.closes.map((c) => (
                      <tr key={c.id}>
                        <td>{c.month}</td>
                        <td>
                          {plain(c.totals.actual)} {c.reporting_currency ?? ""} (CapEx{" "}
                          {plain(c.totals.capex)}, OpEx {plain(c.totals.opex)})
                        </td>
                        <td>{plain(c.totals.provisional)}</td>
                        <td>
                          {String(c.adjustments)}
                          {c.totals.adjustments && c.adjustments > 0
                            ? ` (${plain(c.totals.adjustments.amount)})`
                            : ""}
                        </td>
                        <td>{String(c.totals.outstanding?.length ?? 0)} periods</td>
                        <td>
                          {c.closed_at.slice(0, 10)} by {personName(c.closed_by)}
                        </td>
                        <td>
                          {c.reopened_at ? (
                            <>
                              <Badge tone="secondary">Reopened</Badge> {c.reopen_reason}
                            </>
                          ) : canClose && latest?.id === c.id ? (
                            <div className="d-flex gap-2 align-items-center">
                              <Badge tone="success">Closed</Badge>
                              <ReopenForm
                                close={c}
                                busy={busy}
                                onReopen={(reason) => {
                                  void run(
                                    () => reopenMonth(c.month, reason, csrf),
                                    `Reopened ${c.month}.`,
                                  );
                                }}
                              />
                            </div>
                          ) : (
                            <Badge tone="success">Closed</Badge>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
