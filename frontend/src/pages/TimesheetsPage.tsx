import { useState } from "react";

import { duration, getTimesheet, getTimesheetQueue, type QueueItem } from "../api/timecapture";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { TimesheetPanel } from "../components/TimesheetPanel";
import { cardClass } from "../settings/parts";
import { formatTime } from "../time";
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

/** Submitted timesheets waiting for the signed-in user's decision (M16.4). */
export function TimesheetsPage() {
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const queue = useLoad(`timesheet-queue#${String(version)}`, (signal) =>
    getTimesheetQueue(signal),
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
        subtitle="Timesheets waiting for your decision, as an approver, a backup or an administrator."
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
    </div>
  );
}
