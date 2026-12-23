import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { getTeamFixes, type FixKind, type PersonFixes } from "../api/gitlabFixes";
import {
  decideTimesheet,
  duration,
  getMissingTime,
  getTimesheet,
  getTimesheetQueue,
  stateLabels,
  type MissingTime,
  type PeriodStatus,
  type QueueItem,
  type TimesheetState,
} from "../api/timecapture";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { TimesheetPanel } from "../components/TimesheetPanel";
import { plural } from "../plural";
import { asApiError, cardClass } from "../settings/parts";
import { formatTime } from "../time";
import { Badge, type Tone } from "../ui/Badge";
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
  return (
    <div className="stack-2">
      <TimesheetPanel view={found.data} csrf={csrf} review onChanged={onChanged} />
      <div>
        <Link to={personTime(item.person_id, item.period_start)} className="btn btn-sm">
          Open their time
        </Link>
      </div>
    </div>
  );
}

/** Where an approver or administrator reviews and changes a person's time. */
export function personTime(personId: number, on?: string): string {
  return `/timesheets/people/${String(personId)}${on ? `?on=${on}` : ""}`;
}

const GRID_PERIODS = 6;

/** People down, their latest periods across, each cell the timesheet's standing. */
export function teamGrid(periods: readonly PeriodStatus[]): {
  starts: string[];
  people: { id: number; name: string; cells: Map<string, PeriodStatus> }[];
} {
  const starts = [...new Set(periods.map((p) => p.period_start))].sort().slice(-GRID_PERIODS);
  const people = new Map<number, { id: number; name: string; cells: Map<string, PeriodStatus> }>();
  for (const period of periods) {
    if (!starts.includes(period.period_start)) continue;
    const row = people.get(period.person_id) ?? {
      id: period.person_id,
      name: period.person,
      cells: new Map<string, PeriodStatus>(),
    };
    row.cells.set(period.period_start, period);
    people.set(period.person_id, row);
  }
  return { starts, people: [...people.values()].sort((a, b) => a.name.localeCompare(b.name)) };
}

const gridTones: Record<TimesheetState, Tone> = {
  open: "secondary",
  submitted: "secondary",
  approved: "success",
  rejected: "danger",
  superseded: "secondary",
};

function GridCell({ period }: { period: PeriodStatus | undefined }) {
  if (!period) return <span className="text-secondary">—</span>;
  if (period.missing) return <Badge tone="danger">Missing</Badge>;
  if (period.short_minutes > 0) {
    return <Badge tone="warning">{`Short ${duration(period.short_minutes)}`}</Badge>;
  }
  if (!period.state) return <span className="text-secondary">Not yet due</span>;
  return <Badge tone={gridTones[period.state]}>{stateLabels[period.state]}</Badge>;
}

function TeamGrid({ periods }: { periods: readonly PeriodStatus[] }) {
  const { starts, people } = teamGrid(periods);
  if (people.length === 0) return null;
  return (
    <div className="table-responsive mb-3">
      <table className="table table-vcenter table-sm">
        <caption className="visually-hidden">Team by period</caption>
        <thead>
          <tr>
            <th scope="col">Person</th>
            {starts.map((start) => (
              <th key={start} scope="col" className="text-nowrap">
                {`From ${start}`}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {people.map((row) => (
            <tr key={row.id}>
              <th scope="row" className="fw-medium">
                <Link to={personTime(row.id)}>{row.name}</Link>
              </th>
              {starts.map((start) => (
                <td key={start}>
                  <GridCell period={row.cells.get(start)} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Ended periods not submitted or short of schedule, and unallocated time. */
function MissingSection({ data }: { data: MissingTime }) {
  const flagged = data.periods.filter((p) => p.missing || p.short_minutes > 0);
  return (
    <section aria-labelledby="missing-title" className={cardClass}>
      <h2 id="missing-title" className="card-title">
        Your team
      </h2>
      <TeamGrid periods={data.periods} />
      <h3 className="h4">Missing and short</h3>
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

const ON_TIME_DAYS = 2;

/** A first submission, sent within two days of its period's end: the routine case. */
export function onTime(item: QueueItem): boolean {
  if (item.version > 1 || item.corrects_id !== null || !item.submitted_at) return false;
  const deadline = Date.parse(`${item.period_end}T00:00:00Z`) + (ON_TIME_DAYS + 1) * 86_400_000;
  return Date.parse(item.submitted_at) < deadline;
}

/** One decision for the routine timesheets, confirmed first; the rest, and the caller's own, are
 * reviewed one by one. */
function ApproveOnTime({
  items,
  csrf,
  onChanged,
}: {
  items: QueueItem[];
  csrf: string;
  onChanged: (text: string) => void;
}) {
  const routine = items.filter((item) => onTime(item) && !item.own);
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  if (routine.length < 2) return null;
  async function approveAll() {
    setBusy(true);
    setFailure(null);
    let done = 0;
    try {
      for (const item of routine) {
        await decideTimesheet(item.id, "approve", "", csrf);
        done += 1;
      }
    } catch (error) {
      setFailure(
        `Approved ${String(done)} of ${String(routine.length)}; then: ${asApiError(error).message}`,
      );
    } finally {
      setBusy(false);
      setAsking(false);
    }
    if (done > 0) onChanged(`Approved ${plural(done, "timesheet")} submitted on time.`);
  }
  return (
    <div className="d-flex flex-wrap align-items-center gap-2 mb-3">
      {failure && (
        <p role="alert" className="text-danger-emphasis w-100 mb-0">
          {failure}
        </p>
      )}
      {asking ? (
        <>
          <span>{`Approve ${plural(routine.length, "timesheet")} without opening each?`}</span>
          <button
            type="button"
            className="btn btn-primary btn-sm"
            disabled={busy}
            onClick={() => void approveAll()}
          >
            {busy ? "Approving…" : `Approve ${String(routine.length)}`}
          </button>
          <button
            type="button"
            className="btn btn-sm"
            disabled={busy}
            onClick={() => {
              setAsking(false);
            }}
          >
            Cancel
          </button>
        </>
      ) : (
        <>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setAsking(true);
            }}
          >
            {`Approve all on time (${String(routine.length)})`}
          </button>
          <span className="text-secondary small">
            First submissions sent within two days of the period's end. Corrections, late ones and
            your own are reviewed one by one.
          </span>
        </>
      )}
    </div>
  );
}

const fixWords: Record<FixKind, [string, string]> = {
  missing_time: ["period missing time", "periods missing time"],
  correction: ["correction", "corrections"],
  label: ["item without a finance label", "items without a finance label"],
};

function fixSummary(row: PersonFixes): string {
  return (Object.keys(fixWords) as FixKind[])
    .filter((kind) => row.kinds[kind])
    .map((kind) => {
      const count = row.kinds[kind] ?? 0;
      const [one, many] = fixWords[kind];
      return `${String(count)} ${count === 1 ? one : many}`;
    })
    .join(", ");
}

/** The people one approves who still have something to change in GitLab; nothing when none. */
function TeamFixes({ version }: { version: number }) {
  const team = useLoad(`team-fixes#${String(version)}`, (signal) => getTeamFixes(signal));
  if (team.error) return <ErrorMessage error={team.error} retry={team.retry} />;
  if (!team.data || team.data.length === 0) return null;
  return (
    <section aria-labelledby="team-fixes-title" className={cardClass}>
      <h2 id="team-fixes-title" className="card-title">
        Still to fix in GitLab
      </h2>
      <p className="text-secondary">
        People whose issue time comes from GitLab, with changes to make there. Open their time to
        see each item or ask for a correction.
      </p>
      <ul className="list-unstyled stack-2 mb-0">
        {team.data.map((row) => (
          <li key={row.person_id} className="d-flex flex-wrap align-items-center gap-2">
            <Link to={`/timesheets/people/${String(row.person_id)}#fix-in-gitlab`}>
              {row.person}
            </Link>
            <span className="text-secondary">{fixSummary(row)}</span>
            {row.states.checking ? (
              <Badge tone="info">{`${String(row.states.checking)} checking`}</Badge>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Submitted timesheets waiting for the signed-in user's decision. */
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
          <>
            <ApproveOnTime items={queue.data} csrf={csrf} onChanged={changed} />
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
                    {item.changed_by.length > 0 && (
                      <Badge tone="warning">{`Changed by ${item.changed_by.join(", ")}`}</Badge>
                    )}
                    {item.own && <Badge tone="info">Your own</Badge>}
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
          </>
        )}
      </section>
      {missing.error ? (
        <ErrorMessage error={missing.error} retry={missing.retry} />
      ) : !missing.data ? (
        <Loading label="Loading missing time…" />
      ) : (
        <MissingSection data={missing.data} />
      )}
      <TeamFixes version={version} />
    </div>
  );
}
