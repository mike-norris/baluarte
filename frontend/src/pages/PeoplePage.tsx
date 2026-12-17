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
  assignOrganization,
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
import {
  archiveUnit,
  createUnit,
  kindLabels,
  listUnits,
  renameUnit,
  unitLabel,
  type OrgKind,
  type OrgUnit,
} from "../api/organization";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { formatTime } from "../time";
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
                <Icon icon={ACTION_ICONS.add} size="sm" inButton />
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
                <Icon icon={ACTION_ICONS.add} size="sm" inButton />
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
    <form onSubmit={(event) => void submit(event)} className="stack-3">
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
      <SubmitButton busy={busy} reason={firstReason([[!name.trim(), "Enter the person's name."]])}>
        {busy ? "Adding…" : "Add the person"}
      </SubmitButton>
    </form>
  );
}

interface Calendars {
  schedules: Schedule[];
  holidays: HolidayCalendar[];
  /** Departments and cost centers not archived. */
  units: OrgUnit[];
}

/** The department and cost center a person is in, each from a date. */
function Organization({
  person,
  csrf,
  units,
  onChanged,
}: {
  person: PersonRecord;
  csrf: string;
  units: OrgUnit[];
  onChanged: (message: string) => void;
}) {
  const { problems, busy, run } = useChange();
  const [kind, setKind] = useState<OrgKind>("department");
  const [unitId, setUnitId] = useState("");
  const [from, setFrom] = useState(today());
  const [reason, setReason] = useState("");
  const name = person.display_name;
  const choices = units.filter((unit) => unit.kind === kind);

  return (
    <div className="col-md-6 stack-2">
      <h4 className="fw-medium">Department and cost center</h4>
      <Problems messages={problems} />
      <p>
        Department today:{" "}
        <strong>{person.department ? unitLabel(person.department) : "none"}</strong>. Cost center
        today: <strong>{person.cost_center ? unitLabel(person.cost_center) : "none"}</strong>.
      </p>
      {person.organization.length > 0 && (
        <ul className="list-unstyled stack-1 text-secondary">
          {person.organization.map((item) => (
            <li key={item.id}>
              {kindLabels[item.kind]} from {item.effective_from}:{" "}
              {item.unit ? unitLabel(item.unit) : "none"}
              {item.reason ? `, ${item.reason}` : ""} (set by {personName(item.set_by)})
            </li>
          ))}
        </ul>
      )}
      <form
        className="d-flex flex-wrap align-items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          const chosen = units.find((unit) => String(unit.id) === unitId);
          void run(() =>
            assignOrganization(person.id, kind, unitId ? Number(unitId) : null, from, reason, csrf),
          ).then((ok) => {
            if (!ok) return;
            setReason("");
            onChanged(
              chosen
                ? `${name} is in ${unitLabel(chosen)} from ${from}.`
                : `${name} has no ${kindLabels[kind].toLowerCase()} from ${from}.`,
            );
          });
        }}
      >
        <label className="fw-medium">
          Set
          <select
            value={kind}
            onChange={(event) => {
              setKind(event.currentTarget.value === "cost_center" ? "cost_center" : "department");
              setUnitId("");
            }}
            className="form-select mt-1"
          >
            <option value="department">Department</option>
            <option value="cost_center">Cost center</option>
          </select>
        </label>
        <label className="fw-medium">
          To
          <select
            value={unitId}
            onChange={(event) => {
              setUnitId(event.currentTarget.value);
            }}
            className="form-select mt-1"
          >
            <option value="">None</option>
            {choices.map((unit) => (
              <option key={unit.id} value={String(unit.id)}>
                {unitLabel(unit)}
              </option>
            ))}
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
          Set {kindLabels[kind].toLowerCase()}
        </button>
      </form>
    </div>
  );
}

/** Departments and cost centers: short codes and names, archived once nobody is in them. */
function UnitsSection({
  csrf,
  version,
  onChanged,
}: {
  csrf: string;
  version: number;
  onChanged: (message: string) => void;
}) {
  const found = useLoad(`org-units#${String(version)}`, (signal) => listUnits("all", signal));
  const { problems, busy, run } = useChange();
  const [kind, setKind] = useState<OrgKind>("department");
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [renaming, setRenaming] = useState<number | null>(null);
  const [newName, setNewName] = useState("");
  const [adding, setAdding] = useState(false);

  return (
    <section aria-labelledby="units-title" className={cardClass}>
      <CardHeading id="units-title" title="Departments and cost centers">
        <button
          type="button"
          className="btn"
          onClick={() => {
            setAdding(true);
          }}
        >
          <Icon icon={ACTION_ICONS.add} size="md" inButton />
          Add a department or cost center
        </button>
      </CardHeading>
      <p className="text-secondary mt-2">
        Reports group time and cost by the department and cost center each person was in on the work
        date.
      </p>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading departments and cost centers…" rows={2} />
      ) : found.data.items.length === 0 ? (
        <p className="text-secondary">None yet.</p>
      ) : (
        <ul className="list-unstyled stack-1">
          {found.data.items.map((unit) => (
            <li key={unit.id} className="d-flex flex-wrap align-items-center gap-2">
              <Badge tone="secondary">{kindLabels[unit.kind]}</Badge>
              {renaming === unit.id ? (
                <form
                  className="d-flex flex-wrap align-items-center gap-2"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void run(() => renameUnit(unit.id, newName, csrf)).then((ok) => {
                      if (!ok) return;
                      setRenaming(null);
                      onChanged(`${unit.code} is now named ${newName.trim()}.`);
                    });
                  }}
                >
                  <label className="visually-hidden" htmlFor={`unit-name-${String(unit.id)}`}>
                    New name for {unit.code}
                  </label>
                  <input
                    id={`unit-name-${String(unit.id)}`}
                    required
                    maxLength={200}
                    value={newName}
                    onChange={(event) => {
                      setNewName(event.currentTarget.value);
                    }}
                    className="form-control form-control-sm"
                  />
                  <button type="submit" className="btn btn-sm" disabled={busy || !newName.trim()}>
                    <Icon icon={ACTION_ICONS.save} size="sm" inButton />
                    Save
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost-secondary"
                    onClick={() => {
                      setRenaming(null);
                    }}
                  >
                    Cancel
                  </button>
                </form>
              ) : (
                <span>{unitLabel(unit)}</span>
              )}
              {unit.archived_at ? (
                <Badge tone="secondary">Archived</Badge>
              ) : (
                renaming !== unit.id && (
                  <>
                    <button
                      type="button"
                      className="btn btn-sm"
                      onClick={() => {
                        setRenaming(unit.id);
                        setNewName(unit.name);
                      }}
                    >
                      Rename
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={busy}
                      onClick={() => {
                        void run(() => archiveUnit(unit.id, csrf)).then((ok) => {
                          if (ok) onChanged(`${unit.code} is archived.`);
                        });
                      }}
                    >
                      Archive {unit.code}
                    </button>
                  </>
                )
              )}
            </li>
          ))}
        </ul>
      )}
      <Offcanvas
        open={adding}
        title="Add a department or cost center"
        onClose={() => {
          setAdding(false);
        }}
      >
        <Problems messages={problems} />
        <form
          className="stack-3"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() => createUnit({ kind, code: code.trim(), name: name.trim() }, csrf)).then(
              (ok) => {
                if (!ok) return;
                onChanged(`${kindLabels[kind]} ${code.trim()} added.`);
                setCode("");
                setName("");
                setAdding(false);
              },
            );
          }}
        >
          <label className="fw-medium">
            Kind
            <select
              value={kind}
              onChange={(event) => {
                setKind(event.currentTarget.value === "cost_center" ? "cost_center" : "department");
              }}
              className="form-select mt-1"
            >
              <option value="department">Department</option>
              <option value="cost_center">Cost center</option>
            </select>
          </label>
          <label className="fw-medium">
            Code
            <input
              required
              value={code}
              maxLength={32}
              pattern="[A-Za-z0-9][A-Za-z0-9._\-]*"
              title="Letters, digits, dots, dashes or underscores"
              onChange={(event) => {
                setCode(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="fw-medium">
            Name
            <input
              required
              value={name}
              maxLength={200}
              onChange={(event) => {
                setName(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <SubmitButton
            busy={busy}
            reason={firstReason([
              [!code.trim(), "Enter its code."],
              [!name.trim(), "Enter its name."],
            ])}
          >
            Add the {kind === "cost_center" ? "cost center" : "department"}
          </SubmitButton>
        </form>
      </Offcanvas>
    </section>
  );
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

        <Organization person={person} csrf={csrf} units={calendars.units} onChanged={onChanged} />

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
                <Icon icon={ACTION_ICONS.save} size="md" inButton />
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
  onAdd,
}: {
  csrf: string;
  version: number;
  users: AppUser[];
  connections: Connection[];
  calendars: Calendars;
  onChanged: (message: string) => void;
  onAdd: () => void;
}) {
  const [state, setState] = useState<"active" | "all">("active");
  // The person being managed; kept while the list reloads after a change, so the panel stays.
  const [shown, setShown] = useState<PersonRecord | null>(null);
  // What the last change in the open panel did; the page's own status is behind the panel.
  const [done, setDone] = useState("");
  const found = useLoad(`people-${state}#${String(version)}`, (signal) =>
    listPeople(state, signal),
  );
  const managed = found.data?.items.find((person) => person.id === shown?.id) ?? shown;

  return (
    <section aria-labelledby="people-title" className={cardClass}>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
        <h2 id="people-title" className="card-title mb-0">
          People
        </h2>
        <label className="form-check mb-0">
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
        <EmptyState
          title={state === "all" ? "No people" : "No people yet"}
          action={
            <button type="button" className="btn" onClick={onAdd}>
              <Icon icon={ACTION_ICONS.add} size="md" inButton />
              Add the first person
            </button>
          }
        >
          Add someone whose time is recorded, or accept a suggestion above.
        </EmptyState>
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
                    {person.department ? ` · ${person.department.code}` : ""}
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm ms-auto"
                    aria-label={`Manage ${person.display_name}`}
                    onClick={() => {
                      setDone("");
                      setShown(person);
                    }}
                  >
                    Manage
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {managed && (
        <Offcanvas
          open
          title={`Manage ${managed.display_name}`}
          wide
          onClose={() => {
            setShown(null);
          }}
        >
          <p role="status" className="text-success-emphasis">
            {done}
          </p>
          <PersonPanel
            key={managed.id}
            person={managed}
            csrf={csrf}
            users={users}
            connections={connections}
            calendars={calendars}
            onChanged={(text) => {
              setDone(text);
              onChanged(text);
            }}
          />
        </Offcanvas>
      )}
    </section>
  );
}

/** People whose time is recorded: links to provider usernames, source of record, approvers. */
export function PeoplePage() {
  const csrf = useCsrf();
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const users = useLoad("people-users", (signal) => listUsers(signal));
  const connections = useLoad("people-connections", (signal) => listConnections(signal));
  const schedules = useLoad("people-schedules", (signal) => listSchedules(false, signal));
  const holidays = useLoad("people-holidays", (signal) => listHolidayCalendars(false, signal));
  const units = useLoad(`people-units#${String(version)}`, (signal) => listUnits("active", signal));

  function changed(text: string) {
    setMessage(text);
    setVersion((value) => value + 1);
  }

  return (
    <div className="stack-3">
      <PageHeader
        title="People"
        subtitle="Whose time is recorded, where it comes from, who approves it, and where they sit."
        actions={
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              setAdding(true);
            }}
          >
            <Icon icon={ACTION_ICONS.add} size="md" inButton />
            Add a person
          </button>
        }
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
            calendars={{
              schedules: schedules.data ?? [],
              holidays: holidays.data ?? [],
              units: units.data?.items ?? [],
            }}
            onChanged={changed}
            onAdd={() => {
              setAdding(true);
            }}
          />
          <UnitsSection csrf={csrf} version={version} onChanged={changed} />
          <Offcanvas
            open={adding}
            title="Add a person"
            onClose={() => {
              setAdding(false);
            }}
          >
            <AddPerson
              csrf={csrf}
              users={users.data?.items ?? []}
              onChanged={(text) => {
                setAdding(false);
                changed(text);
              }}
            />
          </Offcanvas>
        </>
      )}
    </div>
  );
}
