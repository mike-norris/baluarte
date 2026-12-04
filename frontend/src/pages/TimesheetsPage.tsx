import { useState } from "react";
import { useSearchParams } from "react-router";

import {
  duration,
  getMissingTime,
  getTimesheet,
  getTimesheetQueue,
  stateLabels,
  type MissingTime,
  type QueueItem,
} from "../api/timecapture";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { TimesheetPanel } from "../components/TimesheetPanel";
import { cardClass } from "../settings/parts";
import { formatTime } from "../time";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";

function Review({
  item,
  csrf,
  version,
  onChanged,
}: {
  item: QueueItem;
  csrf: string;
  version: number;
  onChanged: (message: string) => void;
}) {
  const found = useLoad(`timesheet-${String(item.id)}#${String(version)}`, (signal) =>
    getTimesheet(item.period_start, item.person_id, signal),
  );
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading the timesheet…" rows={2} />;
  return <TimesheetPanel view={found.data} csrf={csrf} review onChanged={onChanged} />;
}

/** Ended periods not submitted or short of schedule, and unallocated time (M16.5). */
function MissingSection({ data }: { data: MissingTime }) {
  const flagged = data.periods.filter((p) => p.missing || p.short_minutes > 0);
  return (
    <section aria-labelledby="missing-title" className={cardClass}>
      <h2 id="missing-title" className="card-title">
        Missing and short
      </h2>
      <p className="text-secondary">
        Periods ended since {data.since} for the people you approve. A timesheet is missing{" "}
        {String(data.grace_days)} days after its period ends without a submission.
      </p>
      {flagged.length === 0 ? (
        <p className="text-secondary">Every ended period is submitted and meets its schedule.</p>
      ) : (
        <div className="table-responsive">
          <table className="table table-vcenter">
            <thead>
              <tr>
                <th>Person</th>
                <th>Period</th>
                <th>Timesheet</th>
                <th>Expected</th>
                <th>Recorded</th>
                <th>Short</th>
              </tr>
            </thead>
            <tbody>
              {flagged.map((p) => (
                <tr key={`${String(p.person_id)}-${p.period_start}`}>
                  <td>{p.person}</td>
                  <td>
                    {p.period_start} to {p.period_end}
                  </td>
                  <td>
                    {p.missing ? (
                      <Badge tone="danger">Missing</Badge>
                    ) : p.state ? (
                      stateLabels[p.state]
                    ) : (
                      "Not yet due"
                    )}
                  </td>
                  <td>{duration(p.expected_minutes)}</td>
                  <td>{duration(p.worked_minutes + p.leave_minutes)}</td>
                  <td>{p.short_minutes > 0 ? duration(p.short_minutes) : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data.unallocated.length > 0 && (
        <>
          <h3 className="h4 mt-3">Without a work item</h3>
          <ul className="list-unstyled stack-1">
            {data.unallocated.map((u) => (
              <li key={u.record_id}>
                {u.person}: {u.work_date}, {duration(u.minutes)} of {u.category}
              </li>
            ))}
          </ul>
        </>
      )}
      {data.unattributed.length > 0 && (
        <>
          <h3 className="h4 mt-3">GitLab time attributed to nobody</h3>
          <p className="text-secondary">Link these usernames to people on the People page.</p>
          <ul className="list-unstyled stack-1">
            {data.unattributed.map((u) => (
              <li key={`${String(u.connection_id)}-${u.username}`}>
                {u.username} on {u.connection}: {duration(u.minutes)} in {String(u.time_entries)}{" "}
                logs, last {u.last_spent_on}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

/** Submitted timesheets waiting for the signed-in user's decision (M16.4). */
export function TimesheetsPage() {
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  // A link from Waiting for you names the timesheet to open for review.
  const [params] = useSearchParams();
  const [open, setOpen] = useState<number | null>(() => {
    const asked = Number(params.get("open"));
    return Number.isSafeInteger(asked) && asked > 0 ? asked : null;
  });
  const queue = useLoad(`timesheet-queue#${String(version)}`, (signal) =>
    getTimesheetQueue(signal),
  );
  const missing = useLoad(`timesheet-missing#${String(version)}`, (signal) =>
    getMissingTime(signal),
  );

  function changed(text: string) {
    setMessage(text);
    setOpen(null);
    setVersion((value) => value + 1);
  }

  return (
    <div className="stack-3">
      <PageHeader
        title="Timesheets"
        subtitle="Timesheets waiting for your decision, and periods missing or short."
      />
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
      <section aria-labelledby="queue-title" className={cardClass}>
        <h2 id="queue-title" className="card-title">
          Waiting for a decision
        </h2>
        {queue.error ? (
          <ErrorMessage error={queue.error} retry={queue.retry} />
        ) : !queue.data ? (
          <Loading label="Loading timesheets…" />
        ) : queue.data.length === 0 ? (
          <p className="text-secondary">No timesheets are waiting for you.</p>
        ) : (
          <ul className="list-unstyled stack-2">
            {queue.data.map((item) => (
              <li key={item.id} className="rounded border p-3">
                <div className="d-flex flex-wrap align-items-center gap-2">
                  <strong>{item.person}</strong>
                  <span className="text-secondary">
                    {item.period_start} to {item.period_end}
                    {item.version > 1 ? `, version ${String(item.version)}` : ""}
                    {item.corrects_id ? ", a correction" : ""} · {duration(item.minutes ?? 0)} ·
                    submitted {formatTime(item.submitted_at)}
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm ms-auto"
                    aria-expanded={open === item.id}
                    onClick={() => {
                      setOpen(open === item.id ? null : item.id);
                    }}
                  >
                    {open === item.id ? "Close" : "Review"}
                  </button>
                </div>
                {open === item.id && (
                  <div className="pt-2">
                    <Review item={item} csrf={csrf} version={version} onChanged={changed} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
      {missing.error ? (
        <ErrorMessage error={missing.error} retry={missing.retry} />
      ) : !missing.data ? (
        <Loading label="Loading missing time…" />
      ) : (
        <MissingSection data={missing.data} />
      )}
    </div>
  );
}
