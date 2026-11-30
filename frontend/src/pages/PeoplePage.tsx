import { useState, type FormEvent } from "react";

import {
  hoursOf,
  listHolidayCalendars,
  listSchedules,
  type HolidayCalendar,
  type Schedule,
} from "../api/calendars";
import { connectionName, listConnections, type Connection } from "../api/connections";
import { listUsers, personName, userName, type AppUser } from "../api/manager";
import {
  assignApprover,
  assignCalendar,
  assignSchedule,
  createPerson,
  endApprover,
  endIdentity,
  getSuggestions,
  linkIdentity,
  listPeople,
  roleLabels,
  setSource,
  sourceLabels,
  timeZones,
  updatePerson,
  userRefName,
  type ApproverRole,
  type PersonRecord,
  type TimeSource,
} from "../api/people";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { formatTime } from "../time";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";

function useCsrf(): string {
  const { session } = useAuth();
  return session.status === "signed_in" ? session.user.csrf_token : "";
}

function today(): string {
  const now = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${String(now.getFullYear())}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

function hours(seconds: number): string {
  return `${(seconds / 3600).toFixed(1)} h`;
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

function UserSelect({
  label,
  users,
  value,
  onChange,
  none,
}: {
  label: string;
  users: AppUser[];
  value: string;
  onChange: (value: string) => void;
  none: string;
}) {
  return (
    <label className="d-block fw-medium">
      {label}
      <select
        value={value}
        onChange={(event) => {
          onChange(event.currentTarget.value);
        }}
        className="form-select mt-1"
      >
        <option value="">{none}</option>
        {users.map((user) => (
          <option key={user.id} value={String(user.id)}>
            {userName(user)}
          </option>
        ))}
      </select>
    </label>
  );
}

function ZoneSelect({ value, onChange }: { value: string; onChange: (value: string) => void }) {
  return (
    <label className="d-block fw-medium">
      Time zone
      <select
        value={value}
        onChange={(event) => {
          onChange(event.currentTarget.value);
        }}
        className="form-select mt-1"
      >
        {timeZones().map((zone) => (
          <option key={zone} value={zone}>
            {zone}
          </option>
        ))}
      </select>
    </label>
  );
}

function Suggestions({
  csrf,
  version,
  onChanged,
}: {
  csrf: string;
  version: number;
  onChanged: (message: string) => void;
}) {
  const found = useLoad(`people-suggestions#${String(version)}`, (signal) =>
    getSuggestions(signal),
  );
  const { problems, busy, run } = useChange();

  async function add(name: string, userId: number | null, connectionId: number, username: string) {
    const ok = await run(async () => {
      const person = await createPerson(
        { display_name: name, time_zone: "UTC", user_id: userId },
        csrf,
      );
      await linkIdentity(person.id, connectionId, username, csrf);
    });
    if (ok) onChanged(`${name} was added, linked to ${username}.`);
  }

  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading suggestions…" rows={2} />;
  const { sign_ins: signIns, unattributed } = found.data;
  return (
    <section aria-labelledby="suggestions-title" className={cardClass}>
      <h2 id="suggestions-title" className="card-title">
        Suggested links
      </h2>
      <p className="text-secondary">
        Nothing is linked until you add it here. Time logged in GitLab counts for nobody until its
        username is linked to a person.
      </p>
      <Problems messages={problems} />
      {signIns.length === 0 && unattributed.length === 0 ? (
        <p className="text-secondary">No suggestions: every username with time is linked.</p>
      ) : (
        <ul className="list-unstyled stack-2">
          {signIns.map((item) => (
            <li
              key={`s-${String(item.user.user_id)}-${String(item.connection_id)}`}
              className="d-flex flex-wrap align-items-center gap-2"
            >
              <span>
                <strong>{userRefName(item.user)}</strong> signed in as <code>{item.username}</code>{" "}
                through {item.connection}
                {item.time_entries > 0 ? ` (${String(item.time_entries)} time logs)` : ""}.
              </span>
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy}
                onClick={() =>
                  void add(
                    userRefName(item.user),
                    item.user.user_id,
                    item.connection_id,
                    item.username,
                  )
                }
              >
                Add as a person
              </button>
            </li>
          ))}
          {unattributed.map((item) => (
            <li
              key={`u-${String(item.connection_id)}-${item.username}`}
              className="d-flex flex-wrap align-items-center gap-2"
            >
              <span>
                <code>{item.username}</code>
                {item.user_name ? ` (${item.user_name})` : ""} on {item.connection}:{" "}
                {String(item.time_entries)} time logs, {hours(item.seconds)}, not linked to anyone.
              </span>
              <button
                type="button"
                className="btn btn-sm"
                disabled={busy}
                onClick={() =>
                  void add(item.user_name ?? item.username, null, item.connection_id, item.username)
                }
              >
                Add as a person
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function AddPerson({
  csrf,
  users,
  onChanged,
}: {
  csrf: string;
  users: AppUser[];
  onChanged: (message: string) => void;
}) {
  const [name, setName] = useState("");
  const [zone, setZone] = useState("UTC");
  const [userId, setUserId] = useState("");
  const { problems, busy, run } = useChange();

  async function submit(event: FormEvent) {
    event.preventDefault();
    const ok = await run(() =>
      createPerson(
        { display_name: name.trim(), time_zone: zone, user_id: userId ? Number(userId) : null },
        csrf,
      ),
    );
    if (ok) {
      onChanged(`${name.trim()} was added.`);
      setName("");
      setUserId("");
    }
  }

  return (
    <form onSubmit={(event) => void submit(event)} className="rounded border p-3 stack-3">
      <h3 className="fw-medium">Add a person</h3>
      <Problems messages={problems} />
      <label className="d-block fw-medium">
        Name
        <input
          required
          maxLength={200}
          value={name}
          onChange={(event) => {
            setName(event.currentTarget.value);
          }}
          className="form-control mt-1"
        />
      </label>
      <ZoneSelect value={zone} onChange={setZone} />
      <UserSelect
        label="Baluarte user"
        users={users}
        value={userId}
        onChange={setUserId}
        none="None: this person does not sign in"
      />
      <button type="submit" disabled={busy || !name.trim()} className="btn btn-primary">
        {busy ? "Adding…" : "Add person"}
      </button>
    </form>
  );
}

interface Calendars {
  schedules: Schedule[];
  holidays: HolidayCalendar[];
}

/** The work schedule and holiday calendar a person follows, each from a date. */
function WorkPattern({
  person,
  csrf,
  calendars,
  onChanged,
}: {
  person: PersonRecord;
  csrf: string;
  calendars: Calendars;
  onChanged: (message: string) => void;
}) {
  const { problems, busy, run } = useChange();
  const [scheduleId, setScheduleId] = useState("");
  const [scheduleFrom, setScheduleFrom] = useState(today());
  const [calendarId, setCalendarId] = useState("");
  const [calendarFrom, setCalendarFrom] = useState(today());
  const name = person.display_name;
  const weekly = calendars.schedules.find((item) => item.id === person.schedule?.target_id);

  async function change(action: () => Promise<unknown>, message: string) {
    if (await run(action)) onChanged(message);
  }

  return (
    <div className="col-md-6 stack-2">
      <h4 className="fw-medium">Schedule and holidays</h4>
      <Problems messages={problems} />
      <p>
        Schedule today:{" "}
        <strong>
          {person.schedule
            ? `${person.schedule.name ?? "Archived schedule"}${weekly ? ` (${hoursOf(weekly.weekly_minutes)} a week)` : ""}`
            : "none, so no time is expected"}
        </strong>
        . Holidays today: <strong>{person.calendar?.name ?? "none"}</strong>.
      </p>
      {(person.schedules.length > 0 || person.calendars.length > 0) && (
        <ul className="list-unstyled stack-1 text-secondary">
          {person.schedules.map((item) => (
            <li key={`s-${String(item.id)}`}>
              Schedule from {item.effective_from}: {item.name ?? "unknown"} (set by{" "}
              {personName(item.set_by)})
            </li>
          ))}
          {person.calendars.map((item) => (
            <li key={`c-${String(item.id)}`}>
              Holidays from {item.effective_from}: {item.name ?? "none"} (set by{" "}
              {personName(item.set_by)})
            </li>
          ))}
        </ul>
      )}
      <form
        className="d-flex flex-wrap align-items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          const chosen = calendars.schedules.find((item) => String(item.id) === scheduleId);
          void change(
            () => assignSchedule(person.id, Number(scheduleId), scheduleFrom, csrf),
            `${name} follows ${chosen?.name ?? "the schedule"} from ${scheduleFrom}.`,
          );
        }}
      >
        <label className="fw-medium">
          Work schedule
          <select
            value={scheduleId}
            onChange={(event) => {
              setScheduleId(event.currentTarget.value);
            }}
            className="form-select mt-1"
          >
            <option value="">Choose a schedule</option>
            {calendars.schedules.map((item) => (
              <option key={item.id} value={String(item.id)}>
                {item.name} ({hoursOf(item.weekly_minutes)} a week)
              </option>
            ))}
          </select>
        </label>
        <label className="fw-medium">
          From
          <input
            type="date"
            required
            value={scheduleFrom}
            onChange={(event) => {
              setScheduleFrom(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <button type="submit" className="btn" disabled={busy || !scheduleId || !scheduleFrom}>
          Set schedule
        </button>
      </form>
      <form
        className="d-flex flex-wrap align-items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          const chosen = calendars.holidays.find((item) => String(item.id) === calendarId);
          void change(
            () =>
              assignCalendar(person.id, calendarId ? Number(calendarId) : null, calendarFrom, csrf),
            chosen
              ? `${name} follows the ${chosen.name} holidays from ${calendarFrom}.`
              : `${name} follows no holiday calendar from ${calendarFrom}.`,
          );
        }}
      >
        <label className="fw-medium">
          Holiday calendar
          <select
            value={calendarId}
            onChange={(event) => {
              setCalendarId(event.currentTarget.value);
            }}
            className="form-select mt-1"
          >
            <option value="">None</option>
            {calendars.holidays.map((item) => (
              <option key={item.id} value={String(item.id)}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
        <label className="fw-medium">
          From
          <input
            type="date"
            required
            value={calendarFrom}
            onChange={(event) => {
              setCalendarFrom(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <button type="submit" className="btn" disabled={busy || !calendarFrom}>
          Set holidays
        </button>
      </form>
    </div>
  );
}

function PersonPanel({
  person,
  csrf,
  users,
  connections,
  calendars,
  onChanged,
}: {
  person: PersonRecord;
  csrf: string;
  users: AppUser[];
  connections: Connection[];
  calendars: Calendars;
  onChanged: (message: string) => void;
}) {
  const { problems, busy, run } = useChange();
  const [connectionId, setConnectionId] = useState(connections[0] ? String(connections[0].id) : "");
  const [username, setUsername] = useState("");
  const [source, setSourceValue] = useState<TimeSource>(
    person.source === "provider" ? "baluarte" : "provider",
  );
  const [from, setFrom] = useState(today());
  const [reason, setReason] = useState("");
  const [approverId, setApproverId] = useState("");
  const [role, setRole] = useState<ApproverRole>("primary");
  const [zone, setZone] = useState(person.time_zone);
  const [userId, setUserId] = useState(person.user ? String(person.user.user_id) : "");
  const name = person.display_name;

  async function change(action: () => Promise<unknown>, message: string) {
    if (await run(action)) onChanged(message);
  }

  const openLinks = person.identities.filter((item) => item.ended_at === null);
  const openApprovers = person.approvers.filter((item) => item.ended_at === null);
  const candidates = users.filter((user) => user.id !== person.user?.user_id);

  return (
    <div className="stack-3 pt-2">
      <Problems messages={problems} />
      <div className="row g-3">
        <div className="col-md-6 stack-2">
          <h4 className="fw-medium">Provider links</h4>
          {openLinks.length === 0 ? (
            <p className="text-secondary">No links: imported time counts for nobody.</p>
          ) : (
            <ul className="list-unstyled stack-1">
              {openLinks.map((item) => (
                <li key={item.id} className="d-flex flex-wrap align-items-center gap-2">
                  <span>
                    <code>{item.username}</code> on {item.connection}, confirmed{" "}
                    {formatTime(item.confirmed_at)} by {personName(item.confirmed_by)}
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={busy}
                    aria-label={`End the link ${item.username} for ${name}`}
                    onClick={() =>
                      void change(
                        () => endIdentity(person.id, item.id, csrf),
                        `${item.username} is no longer linked to ${name}.`,
                      )
                    }
                  >
                    End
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
                () => linkIdentity(person.id, Number(connectionId), username.trim(), csrf),
                `${username.trim()} is now linked to ${name}.`,
              ).then(() => {
                setUsername("");
              });
            }}
          >
            <label className="fw-medium">
              Connection
              <select
                value={connectionId}
                onChange={(event) => {
                  setConnectionId(event.currentTarget.value);
                }}
                className="form-select mt-1"
              >
                {connections.map((item) => (
                  <option key={item.id} value={String(item.id)}>
                    {connectionName(item)}
                  </option>
                ))}
              </select>
            </label>
            <label className="fw-medium">
              Username
              <input
                value={username}
                maxLength={255}
                onChange={(event) => {
                  setUsername(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <button
              type="submit"
              className="btn"
              disabled={busy || !username.trim() || !connectionId}
            >
              Link
            </button>
          </form>
        </div>

        <div className="col-md-6 stack-2">
          <h4 className="fw-medium">Approvers</h4>
          {openApprovers.length === 0 ? (
            <p className="text-secondary">No approver: this person cannot submit time yet.</p>
          ) : (
            <ul className="list-unstyled stack-1">
              {openApprovers.map((item) => (
                <li key={item.id} className="d-flex flex-wrap align-items-center gap-2">
                  <span>
                    {roleLabels[item.role]}: {userRefName(item.approver)}
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={busy}
                    aria-label={`End ${userRefName(item.approver)} as ${roleLabels[item.role].toLowerCase()} for ${name}`}
                    onClick={() =>
                      void change(
                        () => endApprover(person.id, item.id, csrf),
                        `${userRefName(item.approver)} no longer approves ${name}'s time.`,
                      )
                    }
                  >
                    End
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
                () => assignApprover(person.id, Number(approverId), role, csrf),
                `The ${roleLabels[role].toLowerCase()} for ${name} was set.`,
              );
            }}
          >
            <UserSelect
              label="User"
              users={candidates}
              value={approverId}
              onChange={setApproverId}
              none="Choose a user"
            />
            <label className="fw-medium">
              As
              <select
                value={role}
                onChange={(event) => {
                  setRole(event.currentTarget.value as ApproverRole);
                }}
                className="form-select mt-1"
              >
                <option value="primary">Approver</option>
                <option value="backup">Backup</option>
              </select>
            </label>
            <button type="submit" className="btn" disabled={busy || !approverId}>
              Assign
            </button>
          </form>
        </div>

        <div className="col-md-6 stack-2">
          <h4 className="fw-medium">Source of record for issue time</h4>
          <p>
            Today: <strong>{sourceLabels[person.source]}</strong>. Work outside issues is always
            recorded in Baluarte.
          </p>
          {person.sources.length > 0 && (
            <ul className="list-unstyled stack-1 text-secondary">
              {person.sources.map((item) => (
                <li key={item.id}>
                  From {item.effective_from}: {sourceLabels[item.source]}
                  {item.reason ? `, ${item.reason}` : ""} (set by {personName(item.set_by)})
                </li>
              ))}
            </ul>
          )}
          <form
            className="d-flex flex-wrap align-items-end gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              void change(
                () => setSource(person.id, source, from, reason, csrf),
                `${name}'s issue time comes from ${source === "provider" ? "the provider" : "Baluarte"} from ${from}.`,
              ).then(() => {
                setReason("");
              });
            }}
          >
            <label className="fw-medium">
              Source
              <select
                value={source}
                onChange={(event) => {
                  setSourceValue(event.currentTarget.value as TimeSource);
                }}
                className="form-select mt-1"
              >
                <option value="provider">{sourceLabels.provider}</option>
                <option value="baluarte">{sourceLabels.baluarte}</option>
              </select>
            </label>
            <label className="fw-medium">
              From
              <input
                type="date"
                required
                value={from}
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
            <button type="submit" className="btn" disabled={busy || !from}>
              Set source
            </button>
          </form>
        </div>

        <WorkPattern person={person} csrf={csrf} calendars={calendars} onChanged={onChanged} />

        <div className="col-md-6 stack-2">
          <h4 className="fw-medium">Details</h4>
          <form
            className="stack-2"
            onSubmit={(event) => {
              event.preventDefault();
              void change(
                () =>
                  updatePerson(
                    person.id,
                    { time_zone: zone, user_id: userId ? Number(userId) : null },
                    csrf,
                  ),
                `${name} was updated.`,
              );
            }}
          >
            <ZoneSelect value={zone} onChange={setZone} />
            <UserSelect
              label="Baluarte user"
              users={users}
              value={userId}
              onChange={setUserId}
              none="None: this person does not sign in"
            />
            <div className="d-flex flex-wrap gap-2">
              <button type="submit" className="btn" disabled={busy}>
                Save details
              </button>
              <button
                type="button"
                className="btn"
                disabled={busy}
                onClick={() =>
                  void change(
                    () => updatePerson(person.id, { active: !person.active }, csrf),
                    person.active ? `${name} was deactivated.` : `${name} was reactivated.`,
                  )
                }
              >
                {person.active ? "Deactivate" : "Reactivate"}
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}

function PeopleList({
  csrf,
  version,
  users,
  connections,
  calendars,
  onChanged,
}: {
  csrf: string;
  version: number;
  users: AppUser[];
  connections: Connection[];
  calendars: Calendars;
  onChanged: (message: string) => void;
}) {
  const [state, setState] = useState<"active" | "all">("active");
  const [open, setOpen] = useState<number | null>(null);
  const found = useLoad(`people-${state}#${String(version)}`, (signal) =>
    listPeople(state, signal),
  );

  return (
    <section aria-labelledby="people-title" className={cardClass}>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
        <h2 id="people-title" className="card-title mb-0">
          People
        </h2>
        <label className="form-check">
          <input
            type="checkbox"
            className="form-check-input"
            checked={state === "all"}
            onChange={(event) => {
              setState(event.currentTarget.checked ? "all" : "active");
            }}
          />
          <span className="form-check-label">Show deactivated people</span>
        </label>
      </div>
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading people…" />
      ) : found.data.items.length === 0 ? (
        <p className="text-secondary">No people yet. Add one below, or from a suggestion.</p>
      ) : (
        <ul className="list-unstyled stack-2 mt-3">
          {found.data.items.map((person) => {
            const approver = person.approvers.find(
              (item) => item.role === "primary" && item.ended_at === null,
            );
            const links = person.identities.filter((item) => item.ended_at === null);
            return (
              <li key={person.id} className="rounded border p-3">
                <div className="d-flex flex-wrap align-items-center gap-2">
                  <strong>{person.display_name}</strong>
                  {!person.active && <Badge tone="secondary">Deactivated</Badge>}
                  {person.user === null && <Badge tone="info">Does not sign in</Badge>}
                  <span className="text-secondary">
                    {person.time_zone} ·{" "}
                    {links.map((item) => item.username).join(", ") || "no links"} · issue time from{" "}
                    {person.source === "provider" ? "the provider" : "Baluarte"} ·{" "}
                    {approver ? `approved by ${userRefName(approver.approver)}` : "no approver"}
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm ms-auto"
                    aria-expanded={open === person.id}
                    onClick={() => {
                      setOpen(open === person.id ? null : person.id);
                    }}
                  >
                    {open === person.id ? "Close" : "Manage"}
                  </button>
                </div>
                {open === person.id && (
                  <PersonPanel
                    person={person}
                    csrf={csrf}
                    users={users}
                    connections={connections}
                    calendars={calendars}
                    onChanged={onChanged}
                  />
                )}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

/** People whose time is recorded: links to provider usernames, source of record, approvers. */
export function PeoplePage() {
  const csrf = useCsrf();
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const users = useLoad("people-users", (signal) => listUsers(signal));
  const connections = useLoad("people-connections", (signal) => listConnections(signal));
  const schedules = useLoad("people-schedules", (signal) => listSchedules(false, signal));
  const holidays = useLoad("people-holidays", (signal) => listHolidayCalendars(false, signal));

  function changed(text: string) {
    setMessage(text);
    setVersion((value) => value + 1);
  }

  return (
    <div className="stack-3">
      <PageHeader
        title="People"
        subtitle="Whose time is recorded: their provider usernames, where their issue time comes from, and who approves it."
      />
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
      <Suggestions csrf={csrf} version={version} onChanged={changed} />
      {users.error ? (
        <ErrorMessage error={users.error} retry={users.retry} />
      ) : connections.error ? (
        <ErrorMessage error={connections.error} retry={connections.retry} />
      ) : (
        <>
          <PeopleList
            csrf={csrf}
            version={version}
            users={users.data?.items ?? []}
            connections={connections.data?.connections ?? []}
            calendars={{ schedules: schedules.data ?? [], holidays: holidays.data ?? [] }}
            onChanged={changed}
          />
          <section aria-labelledby="add-person-title" className={cardClass}>
            <h2 id="add-person-title" className="visually-hidden">
              Add a person
            </h2>
            <AddPerson csrf={csrf} users={users.data?.items ?? []} onChanged={changed} />
          </section>
        </>
      )}
    </div>
  );
}
