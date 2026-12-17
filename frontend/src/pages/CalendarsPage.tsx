import { useState } from "react";

import {
  addHoliday,
  archiveSchedule,
  createHolidayCalendar,
  createLeaveType,
  createSchedule,
  getPeriod,
  hoursOf,
  listHolidayCalendars,
  listLeaveTypes,
  listSchedules,
  periodLabel,
  removeHoliday,
  setPeriod,
  updateHolidayCalendar,
  updateLeaveType,
  weekdays,
  type HolidayCalendar,
  type PeriodKind,
} from "../api/calendars";
import { personName } from "../api/manager";
import { listCategories, type WorkCategory } from "../api/timecapture";
import { sendJson } from "../api/send";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { CardHeading } from "../ui/CardHeading";
import { EmptyState } from "../ui/EmptyState";
import { firstReason, SubmitButton } from "../ui/FormParts";
import { Loading } from "../ui/Loading";
import { Offcanvas } from "../ui/Offcanvas";
import { PageHeader } from "../ui/PageHeader";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

function useCsrf(): string {
  const { session } = useAuth();
  return session.status === "signed_in" ? session.user.csrf_token : "";
}

/** Runs a change, collecting its error as problems; resolves true when it succeeded. */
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

type Panel = "period" | "schedule" | "calendar" | "leave" | "category";

interface Section {
  csrf: string;
  version: number;
  onChanged: (message: string) => void;
  /** The form panel open on the page, if any; one at a time. */
  panel: Panel | null;
  setPanel: (panel: Panel | null) => void;
}

/** A secondary button that opens one of the page's form panels. */
function OpenPanel({ label, onOpen }: { label: string; onOpen: () => void }) {
  return (
    <button type="button" className="btn" onClick={onOpen}>
      {label}
    </button>
  );
}

function PeriodSection({ csrf, version, onChanged, panel, setPanel }: Section) {
  const found = useLoad(`calendars-period#${String(version)}`, (signal) => getPeriod(signal));
  const { problems, busy, run } = useChange();
  const [kind, setKind] = useState<PeriodKind>("monthly");
  const [weekStart, setWeekStart] = useState("1");
  const [from, setFrom] = useState("");
  const [reason, setReason] = useState("");

  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading the timesheet period…" rows={2} />;
  const period = found.data;
  const label = periodLabel(kind, Number(weekStart));
  return (
    <section aria-labelledby="period-title" className={cardClass}>
      <CardHeading id="period-title" title="Timesheet period">
        <OpenPanel
          label="Change the period"
          onOpen={() => {
            setPanel("period");
          }}
        />
      </CardHeading>
      <p className="mt-2">
        <strong>{periodLabel(period.kind, period.week_starts_on)}</strong>
        {period.effective_from ? ` since ${period.effective_from}` : " (the default)"}, for every
        workspace. The current period runs {period.current.start} to {period.current.end}; the next
        starts {period.next.start}.
      </p>
      {period.history.length > 0 && (
        <ul className="list-unstyled stack-1 text-secondary">
          {period.history.map((row) => (
            <li key={row.id}>
              From {row.effective_from}: {periodLabel(row.kind, row.week_starts_on)}
              {row.reason ? `, ${row.reason}` : ""} (set by {personName(row.set_by)})
            </li>
          ))}
        </ul>
      )}
      <Offcanvas
        open={panel === "period"}
        title="Change the timesheet period"
        onClose={() => {
          setPanel(null);
        }}
      >
        <p className="text-secondary">
          A change takes effect from the first day of a later period, so no period already begun
          changes. The period before a change ends the day before it.
        </p>
        <Problems messages={problems} />
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() => setPeriod(kind, Number(weekStart), from, reason, csrf)).then((ok) => {
              if (ok) {
                setReason("");
                setPanel(null);
                onChanged(`Timesheets are ${label.toLowerCase()} from ${from}.`);
              }
            });
          }}
        >
          <label className="fw-medium">
            Period
            <select
              value={kind}
              onChange={(event) => {
                setKind(event.currentTarget.value as PeriodKind);
              }}
              className="form-select mt-1"
            >
              <option value="weekly">Weekly</option>
              <option value="monthly">Monthly</option>
            </select>
          </label>
          {kind === "weekly" && (
            <label className="fw-medium">
              Weeks start on
              <select
                value={weekStart}
                onChange={(event) => {
                  setWeekStart(event.currentTarget.value);
                }}
                className="form-select mt-1"
              >
                {weekdays.map((day, index) => (
                  <option key={day} value={String(index + 1)}>
                    {day}
                  </option>
                ))}
              </select>
            </label>
          )}
          <label className="fw-medium">
            From
            <input
              type="date"
              required
              value={from}
              min={period.next.start}
              onChange={(event) => {
                setFrom(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            Reason
            <input
              value={reason}
              maxLength={1000}
              onChange={(event) => {
                setReason(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <SubmitButton
            busy={busy}
            reason={firstReason([[!from, `Choose a start on or after ${period.next.start}.`]])}
          >
            Make timesheets {label.toLowerCase()}
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
}

function SchedulesSection({ csrf, version, onChanged, panel, setPanel }: Section) {
  const [archived, setArchived] = useState(false);
  const found = useLoad(`calendars-schedules-${String(archived)}#${String(version)}`, (signal) =>
    listSchedules(archived, signal),
  );
  const { problems, busy, run } = useChange();
  const [name, setName] = useState("");
  const [hours, setHours] = useState(["8", "8", "8", "8", "8", "0", "0"]);

  async function change(action: () => Promise<unknown>, message: string) {
    if (await run(action)) onChanged(message);
  }

  return (
    <section aria-labelledby="schedules-title" className={cardClass}>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
        <h2 id="schedules-title" className="card-title mb-0">
          Work schedules
        </h2>
        <label className="form-check mb-0">
          <input
            type="checkbox"
            className="form-check-input"
            checked={archived}
            onChange={(event) => {
              setArchived(event.currentTarget.checked);
            }}
          />
          <span className="form-check-label">Show archived schedules</span>
        </label>
      </div>
      <p className="text-secondary">
        A schedule never changes once made: add a new one and assign it to people from a date on the
        People page.
      </p>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading schedules…" rows={2} />
      ) : found.data.length === 0 ? (
        <EmptyState
          title={archived ? "No schedules" : "No schedules yet"}
          action={
            <OpenPanel
              label="Add the first schedule"
              onOpen={() => {
                setPanel("schedule");
              }}
            />
          }
        >
          Without one, no time is expected.
        </EmptyState>
      ) : (
        <ul className="list-unstyled stack-2">
          {found.data.map((item) => (
            <li key={item.id} className="d-flex flex-wrap align-items-center gap-2">
              <strong>{item.name}</strong>
              {item.archived_at && <Badge tone="secondary">Archived</Badge>}
              <span className="text-secondary">
                {hoursOf(item.weekly_minutes)} a week:{" "}
                {item.minutes
                  .map(
                    (minutes, index) =>
                      `${(weekdays[index] ?? "").slice(0, 3)} ${hoursOf(minutes)}`,
                  )
                  .join(", ")}
              </span>
              {!item.archived_at && (
                <button
                  type="button"
                  className="btn btn-sm ms-auto"
                  disabled={busy}
                  onClick={() =>
                    void change(
                      () => archiveSchedule(item.id, csrf),
                      `${item.name} was archived. People following it keep it.`,
                    )
                  }
                >
                  Archive
                </button>
              )}
            </li>
          ))}
        </ul>
      )}
      <Offcanvas
        open={panel === "schedule"}
        title="Add a schedule"
        onClose={() => {
          setPanel(null);
        }}
      >
        <Problems messages={problems} />
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            const minutes = hours.map((value) => Math.round(Number(value) * 60));
            void run(() => createSchedule(name.trim(), minutes, csrf)).then((ok) => {
              if (!ok) return;
              onChanged(`${name.trim()} was added.`);
              setName("");
              setPanel(null);
            });
          }}
        >
          <label className="d-block fw-medium">
            Name
            <input
              required
              value={name}
              maxLength={100}
              onChange={(event) => {
                setName(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <div className="d-flex flex-wrap gap-2">
            {weekdays.map((day, index) => (
              <label key={day} className="fw-medium">
                {day} hours
                <input
                  type="number"
                  min={0}
                  max={24}
                  step={0.25}
                  required
                  value={hours[index]}
                  onChange={(event) => {
                    const value = event.currentTarget.value;
                    setHours(hours.map((old, at) => (at === index ? value : old)));
                  }}
                  className="form-control mt-1"
                  style={{ width: "7rem" }}
                />
              </label>
            ))}
          </div>
          <SubmitButton busy={busy} reason={firstReason([[!name.trim(), "Name the schedule."]])}>
            Add the schedule
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
}

function CalendarItem({
  calendar,
  csrf,
  onChanged,
}: {
  calendar: HolidayCalendar;
  csrf: string;
  onChanged: (message: string) => void;
}) {
  const { problems, busy, run } = useChange();
  const [open, setOpen] = useState(false);
  const [day, setDay] = useState("");
  const [name, setName] = useState("");

  async function change(action: () => Promise<unknown>, message: string) {
    if (await run(action)) onChanged(message);
  }

  return (
    <li className="rounded border p-3">
      <div className="d-flex flex-wrap align-items-center gap-2">
        <strong>{calendar.name}</strong>
        {calendar.archived_at && <Badge tone="secondary">Archived</Badge>}
        <span className="text-secondary">
          {calendar.holidays.length === 1
            ? "1 holiday"
            : `${String(calendar.holidays.length)} holidays`}
        </span>
        <button
          type="button"
          className="btn btn-sm ms-auto"
          aria-expanded={open}
          onClick={() => {
            setOpen(!open);
          }}
        >
          {open ? "Close" : "Manage"}
        </button>
      </div>
      {open && (
        <div className="stack-2 pt-2">
          <Problems messages={problems} />
          {calendar.holidays.length > 0 && (
            <ul className="list-unstyled stack-1">
              {calendar.holidays.map((holiday) => (
                <li key={holiday.id} className="d-flex flex-wrap align-items-center gap-2">
                  <span>
                    {holiday.day}: {holiday.name}
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={busy}
                    onClick={() =>
                      void change(
                        () => removeHoliday(calendar.id, holiday.id, csrf),
                        `${holiday.name} was removed from ${calendar.name}.`,
                      )
                    }
                  >
                    <Icon icon={ACTION_ICONS.remove} size="sm" inButton />
                    Remove {holiday.name}
                  </button>
                </li>
              ))}
            </ul>
          )}
          <form
            className="d-flex flex-wrap align-items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void change(
                () => addHoliday(calendar.id, day, name.trim(), csrf),
                `${name.trim()} on ${day} was added to ${calendar.name}.`,
              ).then(() => {
                setName("");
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
              Holiday
              <input
                required
                value={name}
                maxLength={100}
                onChange={(event) => {
                  setName(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <button type="submit" className="btn" disabled={busy || !day || !name.trim()}>
              <Icon icon={ACTION_ICONS.add} size="md" inButton />
              Add holiday
            </button>
            <button
              type="button"
              className="btn"
              disabled={busy}
              onClick={() =>
                void change(
                  () =>
                    updateHolidayCalendar(
                      calendar.id,
                      { archived: calendar.archived_at === null },
                      csrf,
                    ),
                  calendar.archived_at
                    ? `${calendar.name} was restored.`
                    : `${calendar.name} was archived. People following it keep it.`,
                )
              }
            >
              {calendar.archived_at ? "Restore calendar" : "Archive calendar"}
            </button>
          </form>
        </div>
      )}
    </li>
  );
}

function HolidaysSection({ csrf, version, onChanged, panel, setPanel }: Section) {
  const [archived, setArchived] = useState(false);
  const found = useLoad(`calendars-holidays-${String(archived)}#${String(version)}`, (signal) =>
    listHolidayCalendars(archived, signal),
  );
  const { problems, busy, run } = useChange();
  const [name, setName] = useState("");

  return (
    <section aria-labelledby="holidays-title" className={cardClass}>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
        <h2 id="holidays-title" className="card-title mb-0">
          Holiday calendars
        </h2>
        <div className="d-flex flex-wrap align-items-center gap-3">
          <label className="form-check mb-0">
            <input
              type="checkbox"
              className="form-check-input"
              checked={archived}
              onChange={(event) => {
                setArchived(event.currentTarget.checked);
              }}
            />
            <span className="form-check-label">Show archived calendars</span>
          </label>
          <OpenPanel
            label="Add a calendar"
            onOpen={() => {
              setPanel("calendar");
            }}
          />
        </div>
      </div>
      <p className="text-secondary">
        No time is expected on a holiday in the calendar a person follows. Removed holidays are kept
        in the audit log.
      </p>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading holiday calendars…" rows={2} />
      ) : found.data.length === 0 ? (
        <EmptyState
          title={archived ? "No holiday calendars" : "No holiday calendars yet"}
          action={
            <OpenPanel
              label="Add the first calendar"
              onOpen={() => {
                setPanel("calendar");
              }}
            />
          }
        >
          Without one, every weekday in a schedule expects time.
        </EmptyState>
      ) : (
        <ul className="list-unstyled stack-2">
          {found.data.map((calendar) => (
            <CalendarItem key={calendar.id} calendar={calendar} csrf={csrf} onChanged={onChanged} />
          ))}
        </ul>
      )}
      <Offcanvas
        open={panel === "calendar"}
        title="Add a holiday calendar"
        onClose={() => {
          setPanel(null);
        }}
      >
        <Problems messages={problems} />
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() => createHolidayCalendar(name.trim(), csrf)).then((ok) => {
              if (ok) {
                onChanged(`${name.trim()} was added. Add its holidays under Manage.`);
                setName("");
                setPanel(null);
              }
            });
          }}
        >
          <label className="d-block fw-medium">
            Name
            <input
              required
              value={name}
              maxLength={100}
              onChange={(event) => {
                setName(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <SubmitButton busy={busy} reason={firstReason([[!name.trim(), "Name the calendar."]])}>
            Add the calendar
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
}

function LeaveSection({ csrf, version, onChanged, panel, setPanel }: Section) {
  const found = useLoad(`calendars-leave#${String(version)}`, (signal) =>
    listLeaveTypes(true, signal),
  );
  const { problems, busy, run } = useChange();
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [paid, setPaid] = useState(true);

  async function change(action: () => Promise<unknown>, message: string) {
    if (await run(action)) onChanged(message);
  }

  return (
    <section aria-labelledby="leave-title" className={cardClass}>
      <CardHeading id="leave-title" title="Leave types">
        <OpenPanel
          label="Add a leave type"
          onOpen={() => {
            setPanel("leave");
          }}
        />
      </CardHeading>
      <p className="text-secondary mt-2">
        The kinds of leave people record. A key never changes; archived types can no longer be
        chosen.
      </p>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading leave types…" rows={2} />
      ) : (
        <ul className="list-unstyled stack-2">
          {found.data.map((item) => (
            <li key={item.key} className="d-flex flex-wrap align-items-center gap-2">
              <strong>{item.name}</strong>
              <code>{item.key}</code>
              <Badge tone={item.paid ? "success" : "secondary"}>
                {item.paid ? "Paid" : "Unpaid"}
              </Badge>
              {item.archived_at && <Badge tone="secondary">Archived</Badge>}
              <button
                type="button"
                className="btn btn-sm ms-auto"
                disabled={busy}
                onClick={() =>
                  void change(
                    () => updateLeaveType(item.key, { archived: item.archived_at === null }, csrf),
                    item.archived_at ? `${item.name} was restored.` : `${item.name} was archived.`,
                  )
                }
              >
                {item.archived_at ? `Restore ${item.name}` : `Archive ${item.name}`}
              </button>
            </li>
          ))}
        </ul>
      )}
      <Offcanvas
        open={panel === "leave"}
        title="Add a leave type"
        onClose={() => {
          setPanel(null);
        }}
      >
        <Problems messages={problems} />
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() => createLeaveType(key.trim(), name.trim(), paid, csrf)).then((ok) => {
              if (!ok) return;
              onChanged(`${name.trim()} was added.`);
              setKey("");
              setName("");
              setPanel(null);
            });
          }}
        >
          <label className="fw-medium">
            Key
            <input
              required
              value={key}
              maxLength={40}
              pattern="[a-z][a-z0-9_]*"
              title="Lower-case letters, digits and underscores"
              onChange={(event) => {
                setKey(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            Name
            <input
              required
              value={name}
              maxLength={100}
              onChange={(event) => {
                setName(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="form-check mb-2">
            <input
              type="checkbox"
              className="form-check-input"
              checked={paid}
              onChange={(event) => {
                setPaid(event.currentTarget.checked);
              }}
            />
            <span className="form-check-label">Paid</span>
          </label>
          <SubmitButton
            busy={busy}
            reason={firstReason([
              [!name.trim(), "Name the leave type."],
              [!key.trim(), "Give it a key."],
            ])}
          >
            Add the leave type
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
}

function CategoriesSection({ csrf, version, onChanged, panel, setPanel }: Section) {
  const found = useLoad(`calendars-categories#${String(version)}`, (signal) =>
    listCategories(signal, true),
  );
  const { problems, busy, run } = useChange();
  const [key, setKey] = useState("");
  const [name, setName] = useState("");
  const [needsItem, setNeedsItem] = useState(false);

  async function change(action: () => Promise<unknown>, message: string) {
    if (await run(action)) onChanged(message);
  }

  function patch(item: WorkCategory, body: Record<string, unknown>) {
    return sendJson(
      "PATCH",
      `/api/v1/time-capture/categories/${encodeURIComponent(item.key)}`,
      body,
      csrf,
    );
  }

  return (
    <section aria-labelledby="categories-title" className={cardClass}>
      <CardHeading id="categories-title" title="Work categories">
        <OpenPanel
          label="Add a category"
          onOpen={() => {
            setPanel("category");
          }}
        />
      </CardHeading>
      <p className="text-secondary mt-2">
        The kinds of work people record. A category can require a work item; leave never has one.
      </p>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading work categories…" rows={2} />
      ) : (
        <ul className="list-unstyled stack-2">
          {found.data.map((item) => (
            <li key={item.key} className="d-flex flex-wrap align-items-center gap-2">
              <strong>{item.name}</strong>
              <code>{item.key}</code>
              {item.needs_work_item && <Badge tone="info">Needs a work item</Badge>}
              {item.is_leave && <Badge tone="secondary">Leave</Badge>}
              {item.archived_at && <Badge tone="secondary">Archived</Badge>}
              <button
                type="button"
                className="btn btn-sm ms-auto"
                disabled={busy}
                onClick={() =>
                  void change(
                    () => patch(item, { archived: item.archived_at === null }),
                    item.archived_at ? `${item.name} was restored.` : `${item.name} was archived.`,
                  )
                }
              >
                {item.archived_at ? `Restore ${item.name}` : `Archive ${item.name}`}
              </button>
            </li>
          ))}
        </ul>
      )}
      <Offcanvas
        open={panel === "category"}
        title="Add a work category"
        onClose={() => {
          setPanel(null);
        }}
      >
        <Problems messages={problems} />
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() =>
              sendJson(
                "POST",
                "/api/v1/time-capture/categories",
                { key: key.trim(), name: name.trim(), needs_work_item: needsItem },
                csrf,
              ),
            ).then((ok) => {
              if (!ok) return;
              onChanged(`${name.trim()} was added.`);
              setKey("");
              setName("");
              setPanel(null);
            });
          }}
        >
          <label className="fw-medium">
            Category key
            <input
              required
              value={key}
              maxLength={40}
              pattern="[a-z][a-z0-9_]*"
              title="Lower-case letters, digits and underscores"
              onChange={(event) => {
                setKey(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            Category name
            <input
              required
              value={name}
              maxLength={100}
              onChange={(event) => {
                setName(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="form-check mb-2">
            <input
              type="checkbox"
              className="form-check-input"
              checked={needsItem}
              onChange={(event) => {
                setNeedsItem(event.currentTarget.checked);
              }}
            />
            <span className="form-check-label">Needs a work item</span>
          </label>
          <SubmitButton
            busy={busy}
            reason={firstReason([
              [!name.trim(), "Name the category."],
              [!key.trim(), "Give it a key."],
            ])}
          >
            Add the category
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
}

/** The timesheet period, work schedules, holiday calendars and leave types. */
export function CalendarsPage() {
  const csrf = useCsrf();
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [panel, setPanel] = useState<Panel | null>(null);

  function changed(text: string) {
    setMessage(text);
    setVersion((value) => value + 1);
  }

  const section = { csrf, version, onChanged: changed, panel, setPanel };
  return (
    <div className="stack-3">
      <PageHeader
        title="Calendars"
        subtitle="The timesheet period for every workspace, work schedules, holidays and leave types."
        actions={
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              setPanel("schedule");
            }}
          >
            <Icon icon={ACTION_ICONS.add} size="md" inButton />
            Add a schedule
          </button>
        }
      />
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
      <PeriodSection {...section} />
      <SchedulesSection {...section} />
      <HolidaysSection {...section} />
      <LeaveSection {...section} />
      <CategoriesSection {...section} />
    </div>
  );
}
