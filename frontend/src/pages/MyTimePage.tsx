import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { WorkItemField as WorkItemPicker } from "../ui/WorkItemField";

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
  durationProblem,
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
import { GitLabFixes } from "../components/GitLabFixes";
import { TimesheetPanel } from "../components/TimesheetPanel";
import { plural } from "../plural";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { SubmitButton } from "../ui/FormParts";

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

/** Time is booked to an epic, story, issue, task or merge request, never a project alone. */
const BOOKABLE = ["issue", "epic", "merge_request"] as const;

function WorkItemField({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return <WorkItemPicker value={value} onChange={onChange} kinds={BOOKABLE} />;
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
  personId = null,
}: {
  csrf: string;
  categories: WorkCategory[];
  leaveTypes: LeaveType[];
  onChanged: (message: string) => void;
  /** Someone else's time, written on their behalf. */
  personId?: number | null;
}) {
  const { problems, busy, run } = useChange();
  const [day, setDay] = useState(isoDay(new Date()));
  const [length, setLength] = useState("");
  const [category, setCategory] = useState(categories[0]?.key ?? "");
  const [leave, setLeave] = useState(leaveTypes[0]?.key ?? "");
  const [reference, setReference] = useState("");
  const [description, setDescription] = useState("");
  const chosen = categories.find((item) => item.key === category);
  const lengthProblem = durationProblem(length);
  const minutes = lengthProblem ? null : parseDuration(length);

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
              personId,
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
            placeholder="1h 30m"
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
        <SubmitButton busy={busy} reason={length ? lengthProblem : "Enter the time."}>
          Add
        </SubmitButton>
      </form>
      <p className="text-secondary mt-2 mb-0">
        Write time with its unit: 45m, 1.5h, 1h 30m or 1d (8h). Find the epic, story, issue or task
        by its title, or type its reference; time is not booked to a project alone.
      </p>
    </section>
  );
}

/** One line of work typed across the period's working days, recorded together. */
function WeekGrid({
  csrf,
  days,
  categories,
  onChanged,
  personId = null,
}: {
  csrf: string;
  days: readonly string[];
  categories: WorkCategory[];
  onChanged: (message: string) => void;
  personId?: number | null;
}) {
  const work = categories.filter((item) => !item.is_leave);
  const { problems, busy, run } = useChange();
  const [category, setCategory] = useState(work[0]?.key ?? "");
  const [reference, setReference] = useState("");
  const [cells, setCells] = useState<Record<string, string>>({});
  const filled = days.filter((day) => (cells[day] ?? "").trim() !== "");
  const invalid = filled.filter((day) => durationProblem(cells[day] ?? "") !== null);
  const total = filled.reduce((sum, day) => sum + (parseDuration(cells[day] ?? "") ?? 0), 0);
  if (work.length === 0 || days.length === 0) return null;
  return (
    <form
      aria-labelledby="grid-title"
      className="rounded border p-3 mb-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (filled.length === 0 || invalid.length > 0) return;
        void run(async () => {
          for (const day of filled) {
            await createRecord(
              {
                work_date: day,
                minutes: parseDuration(cells[day] ?? "") ?? 0,
                category,
                leave_type: null,
                reference: reference.trim() || null,
                description: null,
              },
              csrf,
              personId,
            );
            // Saved days leave the grid at once, so a retry after a refusal never repeats them.
            setCells((current) =>
              Object.fromEntries(Object.entries(current).filter(([d]) => d !== day)),
            );
          }
        }).then((ok) => {
          if (ok) {
            onChanged(`${duration(total)} recorded over ${plural(filled.length, "day")}.`);
          }
        });
      }}
    >
      <h3 id="grid-title" className="h4">
        Fill in the period
      </h3>
      <Problems messages={problems} />
      <div className="d-flex flex-wrap align-items-end gap-2 mb-2">
        <CategorySelect categories={work} value={category} onChange={setCategory} />
        <WorkItemField value={reference} onChange={setReference} />
      </div>
      <div className="d-flex flex-wrap gap-2 mb-2">
        {days.map((day) => (
          <label key={day} className="small fw-medium">
            {weekday(day)}
            <input
              value={cells[day] ?? ""}
              placeholder="0h"
              aria-label={`Time on ${day}`}
              aria-invalid={invalid.includes(day)}
              onChange={(event) => {
                const value = event.currentTarget.value;
                setCells((current) => ({ ...current, [day]: value }));
              }}
              className="form-control form-control-sm mt-1"
              style={{ width: "4.5rem" }}
            />
          </label>
        ))}
      </div>
      <SubmitButton busy={busy} reason={gridReason(filled, invalid)}>
        {filled.length > 0 && invalid.length === 0 ? `Record ${duration(total)}` : "Record"}
      </SubmitButton>
    </form>
  );
}

function gridReason(filled: readonly string[], invalid: readonly string[]): string | null {
  if (filled.length === 0) return "Type a time under at least one day.";
  if (invalid.length > 0) {
    return `Write each time with its unit, such as 1h 30m (check ${invalid.join(", ")}).`;
  }
  return null;
}

/** Days the schedule expects work on; without a schedule, the period's weekdays. */
export function workingDays(days: readonly { day: string; expected_minutes: number }[]): string[] {
  const scheduled = days.filter((day) => day.expected_minutes > 0);
  const chosen = scheduled.length > 0 ? scheduled : days.filter((day) => isWeekday(day.day));
  return chosen.map((day) => day.day);
}

function isWeekday(day: string): boolean {
  const weekday = new Date(`${day}T00:00:00Z`).getUTCDay();
  return weekday !== 0 && weekday !== 6;
}

/** "Mon 14": short enough for a column, with the day for the date. */
function weekday(day: string): string {
  const date = new Date(`${day}T00:00:00Z`);
  return `${date.toLocaleDateString("en", { weekday: "short", timeZone: "UTC" })} ${String(date.getUTCDate())}`;
}

function Period({
  csrf,
  version,
  categories,
  leaveTypes,
  onChanged,
  personId = null,
  initialDay,
}: {
  csrf: string;
  version: number;
  categories: WorkCategory[];
  leaveTypes: LeaveType[];
  onChanged: (message: string) => void;
  personId?: number | null;
  initialDay?: string | undefined;
}) {
  const [on, setOn] = useState(initialDay ?? isoDay(new Date()));
  const { problems, busy, run } = useChange();
  const period = useLoad(`my-period-${on}`, (signal) => getPeriod(signal, on));
  const range = period.data?.current;
  const key = range
    ? `${String(personId ?? "me")}-${range.start}-${range.end}#${String(version)}`
    : "none";
  const found = useLoad(`my-records-${key}`, (signal) =>
    range ? listRecords(range.start, range.end, signal, personId) : Promise.resolve(null),
  );
  const expected = useLoad(`my-expected-${key}`, (signal) =>
    range ? getMyExpected(range.start, range.end, signal, personId) : Promise.resolve(null),
  );
  const sheet = useLoad(`my-timesheet-${key}`, (signal) =>
    range ? getTimesheet(range.start, personId, signal) : Promise.resolve(null),
  );

  if (period.error) return <ErrorMessage error={period.error} retry={period.retry} />;
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!range || !found.data || !expected.data) {
    return <Loading label={personId ? "Loading their time…" : "Loading your time…"} />;
  }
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
          <TimesheetPanel
            view={sheet.data}
            csrf={csrf}
            review={false}
            onBehalf={personId !== null}
            onChanged={onChanged}
          />
        </div>
      ) : null}
      <WeekGrid
        csrf={csrf}
        days={workingDays(expected.data.days)}
        categories={categories}
        onChanged={onChanged}
        personId={personId}
      />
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
                      {item.changed_by && (
                        <Badge tone="secondary">{`Changed by ${item.changed_by}`}</Badge>
                      )}
                      <button
                        type="button"
                        className="btn btn-sm ms-auto"
                        disabled={busy}
                        aria-label={`Remove ${duration(item.minutes)} on ${item.work_date}`}
                        onClick={() =>
                          void run(() => removeRecord(item.id, csrf, personId)).then((ok) => {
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

/** The signed-in user's own time: the timer, entries for a period, and expected time. */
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
      <GitLabFixes csrf={csrf} version={version} onChanged={changed} />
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

/**
 * A person's time, reviewed and changed on their behalf by their approver or an administrator:
 * entries for a period, the timesheet to submit or decide, and expected time. No timer.
 */
export function PersonTimePage() {
  const csrf = useCsrf();
  const personId = Number(useParams().personId);
  const [params] = useSearchParams();
  const initialDay = params.get("on") ?? undefined;
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const sheet = useLoad(`person-time-${String(personId)}`, (signal) =>
    getTimesheet(initialDay ?? isoDay(new Date()), personId, signal),
  );
  const categories = useLoad("my-categories", (signal) => listCategories(signal));
  const leave = useLoad("my-leave-types", (signal) => listLeaveTypes(false, signal));

  function changed(text: string) {
    setMessage(text);
    setVersion((value) => value + 1);
  }

  const name = sheet.data?.person;
  const header = (
    <PageHeader
      title={name ? `Time for ${name}` : "Time"}
      subtitle="Review, change and submit their time. Each change shows who made it, here and in their own time."
      actions={
        <Link to="/timesheets" className="btn">
          Back to timesheets
        </Link>
      }
    />
  );
  const failed = [sheet, categories, leave].find((load) => load.error);
  if (failed?.error || !sheet.data || !categories.data || !leave.data) {
    return (
      <div className="stack-3">
        {header}
        {failed?.error ? (
          <ErrorMessage error={failed.error} retry={failed.retry} />
        ) : (
          <Loading label="Loading…" />
        )}
      </div>
    );
  }
  return (
    <div className="stack-3">
      {header}
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
      <Period
        csrf={csrf}
        version={version}
        categories={categories.data}
        leaveTypes={leave.data}
        onChanged={changed}
        personId={personId}
        initialDay={initialDay}
      />
      <GitLabFixes csrf={csrf} personId={personId} version={version} onChanged={changed} />
      <AddEntry
        csrf={csrf}
        categories={categories.data}
        leaveTypes={leave.data}
        onChanged={changed}
        personId={personId}
      />
    </div>
  );
}
