import { useEffect, useState } from "react";

import { getPeriod, listLeaveTypes, type LeaveType } from "../api/calendars";
import { getMe, getMyExpected } from "../api/people";
import { errorReasons } from "../api/send";
import {
  createRecord,
  duration,
  getTimesheet,
  getTimer,
  listCategories,
  listRecords,
  parseDuration,
  removeRecord,
  startTimer,
  stopTimer,
  type TimeRecord,
  type Timer,
  type WorkCategory,
} from "../api/timecapture";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { TimesheetPanel } from "../components/TimesheetPanel";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";

function useCsrf(): string {
  const { session } = useAuth();
  return session.status === "signed_in" ? session.user.csrf_token : "";
}

function isoDay(value: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${String(value.getFullYear())}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
}

function shift(day: string, days: number): string {
  const [y, m, d] = day.split("-").map(Number);
  return isoDay(new Date(y ?? 1970, (m ?? 1) - 1, (d ?? 1) + days));
}

function useChange(): {
  problems: string[];
  busy: boolean;
  run: (change: () => Promise<unknown>) => Promise<boolean>;
} {
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  async function run(change: () => Promise<unknown>): Promise<boolean> {
    setBusy(true);
    setProblems([]);
    try {
      await change();
      return true;
    } catch (error) {
      const apiError = asApiError(error);
      setProblems([apiError.message, ...errorReasons(apiError)]);
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { problems, busy, run };
}

function categoryName(categories: WorkCategory[], key: string): string {
  return categories.find((item) => item.key === key)?.name ?? key;
}

function Elapsed({ since }: { since: string }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => {
      setNow(Date.now());
    }, 30_000);
    return () => {
      window.clearInterval(id);
    };
  }, []);
  const minutes = Math.max(0, Math.floor((now - new Date(since).getTime()) / 60_000));
  return <strong>{duration(minutes)}</strong>;
}

function WorkItemField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <label className="fw-medium">
      Work item
      <input
        value={value}
        maxLength={500}
        placeholder="group/project#12"
        onChange={(event) => {
          onChange(event.currentTarget.value);
        }}
        className="form-control mt-1"
      />
    </label>
  );
}

function CategorySelect({
  categories,
  value,
  onChange,
}: {
  categories: WorkCategory[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="fw-medium">
      Category
      <select
        value={value}
        onChange={(event) => {
          onChange(event.currentTarget.value);
        }}
        className="form-select mt-1"
      >
        {categories.map((item) => (
          <option key={item.key} value={item.key}>
            {item.name}
            {item.needs_work_item ? " (needs a work item)" : ""}
          </option>
        ))}
      </select>
    </label>
  );
}

function TimerCard({
  csrf,
  version,
  categories,
  onChanged,
}: {
  csrf: string;
  version: number;
  categories: WorkCategory[];
  onChanged: (message: string) => void;
}) {
  const found = useLoad(`my-timer#${String(version)}`, (signal) => getTimer(signal));
  const { problems, busy, run } = useChange();
  const timed = categories.filter((item) => !item.is_leave);
  const [category, setCategory] = useState(timed[0]?.key ?? "");
  const [reference, setReference] = useState("");
  const [description, setDescription] = useState("");

  async function stop(discard: boolean) {
    let written: TimeRecord[] = [];
    const ok = await run(async () => {
      written = (await stopTimer(discard, csrf)).written;
    });
    if (!ok) return;
    const total = written.reduce((sum, item) => sum + item.minutes, 0);
    onChanged(
      discard
        ? "The timer was discarded; nothing was recorded."
        : total === 0
          ? "The timer was stopped; it ran less than a minute, so nothing was recorded."
          : `The timer was stopped: ${duration(total)} recorded.`,
    );
  }

  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading your timer…" rows={1} />;
  const timer: Timer | null = found.data.timer;
  const expired = found.data.written.filter((item) => item.flagged);
  return (
    <section aria-labelledby="timer-title" className={cardClass}>
      <h2 id="timer-title" className="card-title">
        Timer
      </h2>
      {expired.length > 0 && (
        <p className="text-warning-emphasis">
          Your last timer ran more than a day, so it was stopped at the end of its first day. Check
          the flagged entry.
        </p>
      )}
      <Problems messages={problems} />
      {timer ? (
        <div className="d-flex flex-wrap align-items-center gap-2">
          <span>
            <Elapsed since={timer.started_at} /> on {categoryName(categories, timer.category)}
            {timer.target ? ` for ${timer.target.reference}` : ""}
            {timer.description ? `: ${timer.description}` : ""}
          </span>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={() => void stop(false)}
          >
            Stop and record
          </button>
          <button type="button" className="btn" disabled={busy} onClick={() => void stop(true)}>
            Discard
          </button>
        </div>
      ) : (
        <form
          className="d-flex flex-wrap align-items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() =>
              startTimer(
                { category, reference: reference.trim() || null, description: description || null },
                csrf,
              ),
            ).then((ok) => {
              if (ok) onChanged(`A timer started on ${categoryName(categories, category)}.`);
            });
          }}
        >
          <CategorySelect categories={timed} value={category} onChange={setCategory} />
          <WorkItemField value={reference} onChange={setReference} />
          <label className="fw-medium">
            Description
            <input
              value={description}
              maxLength={1000}
              onChange={(event) => {
                setDescription(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <button type="submit" className="btn btn-primary" disabled={busy || !category}>
            Start timer
          </button>
        </form>
      )}
      <p className="text-secondary mt-2 mb-0">
        Starting a timer stops the running one. A timer that runs past midnight records one entry
        per day.
      </p>
    </section>
  );
}

function AddEntry({
  csrf,
  categories,
  leaveTypes,
  onChanged,
}: {
  csrf: string;
  categories: WorkCategory[];
  leaveTypes: LeaveType[];
  onChanged: (message: string) => void;
}) {
  const { problems, busy, run } = useChange();
  const [day, setDay] = useState(isoDay(new Date()));
  const [length, setLength] = useState("");
  const [category, setCategory] = useState(categories[0]?.key ?? "");
  const [leave, setLeave] = useState(leaveTypes[0]?.key ?? "");
  const [reference, setReference] = useState("");
  const [description, setDescription] = useState("");
  const chosen = categories.find((item) => item.key === category);
  const minutes = parseDuration(length);

  return (
    <section aria-labelledby="add-entry-title" className={cardClass}>
      <h2 id="add-entry-title" className="card-title">
        Add time
      </h2>
      <Problems messages={problems} />
      <form
        className="d-flex flex-wrap align-items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          if (minutes === null) return;
          void run(() =>
            createRecord(
              {
                work_date: day,
                minutes,
                category,
                leave_type: chosen?.is_leave ? leave : null,
                reference: chosen?.is_leave ? null : reference.trim() || null,
                description: description.trim() || null,
              },
              csrf,
            ),
          ).then((ok) => {
            if (ok) {
              setLength("");
              setDescription("");
              onChanged(`${duration(minutes)} recorded on ${day}.`);
            }
          });
        }}
      >
        <label className="fw-medium">
          Day
          <input
            type="date"
            required
            value={day}
            onChange={(event) => {
              setDay(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          Time
          <input
            required
            value={length}
            placeholder="1:30"
            aria-invalid={length !== "" && minutes === null}
            onChange={(event) => {
              setLength(event.currentTarget.value);
            }}
            className="form-control mt-1"
            style={{ width: "7rem" }}
          />
        </label>
        <CategorySelect categories={categories} value={category} onChange={setCategory} />
        {chosen?.is_leave ? (
          <label className="fw-medium">
            Leave type
            <select
              value={leave}
              onChange={(event) => {
                setLeave(event.currentTarget.value);
              }}
              className="form-select mt-1"
            >
              {leaveTypes.map((item) => (
                <option key={item.key} value={item.key}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <WorkItemField value={reference} onChange={setReference} />
        )}
        <label className="fw-medium">
          Description
          <input
            value={description}
            maxLength={1000}
            onChange={(event) => {
              setDescription(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <button type="submit" className="btn btn-primary" disabled={busy || minutes === null}>
          Add
        </button>
      </form>
      <p className="text-secondary mt-2 mb-0">
        Write time as 1:30, 90, 1.5h or 45m. Name a work item as group/project, group/project#12 for
        an issue, group/project!3 for a merge request or group&amp;5 for an epic.
      </p>
    </section>
  );
}

function Period({
  csrf,
  version,
  categories,
  leaveTypes,
  onChanged,
}: {
  csrf: string;
  version: number;
  categories: WorkCategory[];
  leaveTypes: LeaveType[];
  onChanged: (message: string) => void;
}) {
  const [on, setOn] = useState(isoDay(new Date()));
  const { problems, busy, run } = useChange();
  const period = useLoad(`my-period-${on}`, (signal) => getPeriod(signal, on));
  const range = period.data?.current;
  const key = range ? `${range.start}-${range.end}#${String(version)}` : "none";
  const found = useLoad(`my-records-${key}`, (signal) =>
    range ? listRecords(range.start, range.end, signal) : Promise.resolve(null),
  );
  const expected = useLoad(`my-expected-${key}`, (signal) =>
    range ? getMyExpected(range.start, range.end, signal) : Promise.resolve(null),
  );
  const sheet = useLoad(`my-timesheet-${key}`, (signal) =>
    range ? getTimesheet(range.start, null, signal) : Promise.resolve(null),
  );

  if (period.error) return <ErrorMessage error={period.error} retry={period.retry} />;
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!range || !found.data || !expected.data) return <Loading label="Loading your time…" />;
  const items = found.data.items;
  const leaveNames = new Map(leaveTypes.map((item) => [item.key, item.name]));
  return (
    <section aria-labelledby="period-title" className={cardClass}>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
        <h2 id="period-title" className="card-title mb-0">
          {range.start} to {range.end}
        </h2>
        <div className="d-flex gap-2">
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setOn(shift(range.start, -1));
            }}
          >
            Previous period
          </button>
          <button
            type="button"
            className="btn btn-sm"
            onClick={() => {
              setOn(shift(range.end, 1));
            }}
          >
            Next period
          </button>
        </div>
      </div>
      <p className="mt-2">
        Recorded <strong>{duration(found.data.minutes)}</strong> of{" "}
        {duration(expected.data.expected_minutes)} expected.
      </p>
      {sheet.error ? (
        <ErrorMessage error={sheet.error} retry={sheet.retry} />
      ) : sheet.data ? (
        <div className="rounded border p-3 mb-3">
          <TimesheetPanel view={sheet.data} csrf={csrf} review={false} onChanged={onChanged} />
        </div>
      ) : null}
      <Problems messages={problems} />
      <ul className="list-unstyled stack-2">
        {expected.data.days.map((day) => {
          const entries = items.filter((item) => item.work_date === day.day);
          const total = entries.reduce((sum, item) => sum + item.minutes, 0);
          if (entries.length === 0 && day.expected_minutes === 0) return null;
          return (
            <li key={day.day} className="rounded border p-2">
              <div className="d-flex flex-wrap gap-2">
                <strong>{day.day}</strong>
                <span className="text-secondary">
                  {duration(total)} of {duration(day.expected_minutes)}
                  {day.holiday ? `, ${day.holiday}` : ""}
                </span>
              </div>
              {entries.length > 0 && (
                <ul className="list-unstyled stack-1 mt-1">
                  {entries.map((item) => (
                    <li key={item.id} className="d-flex flex-wrap align-items-center gap-2">
                      <span>
                        {duration(item.minutes)} {categoryName(categories, item.category)}
                        {item.leave_type
                          ? ` (${leaveNames.get(item.leave_type) ?? item.leave_type})`
                          : ""}
                        {item.target ? ` for ${item.target.reference}` : ""}
                        {item.target?.title ? `, ${item.target.title}` : ""}
                        {item.description ? `: ${item.description}` : ""}
                      </span>
                      {item.source === "timer" && <Badge tone="info">Timer</Badge>}
                      {item.flagged && <Badge tone="warning">Stopped after a day</Badge>}
                      <button
                        type="button"
                        className="btn btn-sm ms-auto"
                        disabled={busy}
                        aria-label={`Remove ${duration(item.minutes)} on ${item.work_date}`}
                        onClick={() =>
                          void run(() => removeRecord(item.id, csrf)).then((ok) => {
                            if (ok) onChanged(`${duration(item.minutes)} was removed.`);
                          })
                        }
                      >
                        Remove
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

/** The signed-in user's own time: the timer, entries for a period, and expected time (M16.3). */
export function MyTimePage() {
  const csrf = useCsrf();
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const me = useLoad("my-person", (signal) => getMe(signal));
  const categories = useLoad("my-categories", (signal) => listCategories(signal));
  const leave = useLoad("my-leave-types", (signal) => listLeaveTypes(false, signal));

  function changed(text: string) {
    setMessage(text);
    setVersion((value) => value + 1);
  }

  const header = (
    <PageHeader
      title="My time"
      subtitle="Record your work and leave, by entry or with a timer, against your expected hours."
    />
  );
  const failed = me.error ?? categories.error ?? leave.error;
  const retry = me.error ? me.retry : categories.error ? categories.retry : leave.retry;
  if (failed || !me.data || !categories.data || !leave.data) {
    return (
      <div className="stack-3">
        {header}
        {failed ? <ErrorMessage error={failed} retry={retry} /> : <Loading label="Loading…" />}
      </div>
    );
  }
  if (!me.data.person || !me.data.person.active) {
    return (
      <div className="stack-3">
        {header}
        <p className={cardClass}>
          You are not set up to record time yet. An administrator adds you on the People page.
        </p>
      </div>
    );
  }
  return (
    <div className="stack-3">
      {header}
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
      <TimerCard csrf={csrf} version={version} categories={categories.data} onChanged={changed} />
      <Period
        csrf={csrf}
        version={version}
        categories={categories.data}
        leaveTypes={leave.data}
        onChanged={changed}
      />
      <AddEntry
        csrf={csrf}
        categories={categories.data}
        leaveTypes={leave.data}
        onChanged={changed}
      />
    </div>
  );
}
