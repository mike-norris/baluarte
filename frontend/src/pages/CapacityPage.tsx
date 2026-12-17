import { useState } from "react";

import {
  addMember,
  allocate,
  archiveTeam,
  createTeam,
  endMember,
  getCapacity,
  listAllocations,
  listItems,
  listPlanPeople,
  listTeams,
  withdrawAllocation,
} from "../api/portfolio";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { CapacityHeatMap } from "../portfolio/HeatMap";
import { cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { usePlanChange } from "./usePlanChange";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

function hours(minutes: number): string {
  return (minutes / 60).toFixed(1);
}

function thisMonth(): string {
  return new Date().toISOString().slice(0, 7);
}

function Teams({
  version,
  csrf,
  onChanged,
}: {
  version: number;
  csrf: string;
  onChanged: () => void;
}) {
  const found = useLoad(`plan-teams#${String(version)}`, (signal) => listTeams(signal));
  const people = useLoad("plan-people", (signal) => listPlanPeople(signal));
  const { problems, busy, run } = usePlanChange();
  const [name, setName] = useState("");
  const [lead, setLead] = useState("");
  const [joining, setJoining] = useState<Record<number, { person: string; from: string }>>({});
  const [ending, setEnding] = useState<number | null>(null);
  const [endOn, setEndOn] = useState("");
  return (
    <section aria-labelledby="teams-title" className={cardClass}>
      <h2 id="teams-title" className="card-title">
        Teams
      </h2>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading teams…" rows={2} />
      ) : found.data.length === 0 ? (
        <p>No teams yet.</p>
      ) : (
        found.data.map((team) => {
          const join = joining[team.id] ?? { person: "", from: "" };
          return (
            <div key={team.id} className="mb-3">
              <h3 className="h4">
                {team.name}
                {team.lead_name ? ` (lead: ${team.lead_name})` : ""}{" "}
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() => {
                    void run(async () => {
                      await archiveTeam(team.id, csrf);
                      onChanged();
                    });
                  }}
                >
                  Archive
                </button>
              </h3>
              <ul>
                {team.members.map((m) => (
                  <li key={m.id}>
                    {m.name} from {m.start_on}
                    {m.end_on ? ` to ${m.end_on}` : ""}
                    {!m.end_on && ending !== m.id && (
                      <>
                        {" "}
                        <button
                          type="button"
                          className="btn btn-sm"
                          onClick={() => {
                            setEnding(m.id);
                          }}
                        >
                          End
                        </button>
                      </>
                    )}
                    {ending === m.id && (
                      <form
                        className="d-inline-flex gap-1 ms-1"
                        onSubmit={(event) => {
                          event.preventDefault();
                          void run(async () => {
                            await endMember(m.id, endOn, csrf);
                            setEnding(null);
                            onChanged();
                          });
                        }}
                      >
                        <input
                          type="date"
                          required
                          aria-label={`Last day ${m.name} is on ${team.name}`}
                          value={endOn}
                          onChange={(event) => {
                            setEndOn(event.currentTarget.value);
                          }}
                          className="form-control form-control-sm"
                        />
                        <button type="submit" className="btn btn-sm" disabled={busy || !endOn}>
                          End membership
                        </button>
                      </form>
                    )}
                  </li>
                ))}
              </ul>
              <form
                className="row g-2 align-items-end"
                onSubmit={(event) => {
                  event.preventDefault();
                  void run(async () => {
                    await addMember(
                      team.id,
                      { person_id: Number(join.person), start_on: join.from },
                      csrf,
                    );
                    setJoining({ ...joining, [team.id]: { person: "", from: "" } });
                    onChanged();
                  });
                }}
              >
                <label className="col-sm-4 fw-medium">
                  Add a person to {team.name}
                  <select
                    required
                    value={join.person}
                    onChange={(event) => {
                      setJoining({
                        ...joining,
                        [team.id]: { ...join, person: event.currentTarget.value },
                      });
                    }}
                    className="form-select mt-1"
                  >
                    <option value="">Choose…</option>
                    {(people.data ?? []).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="col-sm-3 fw-medium">
                  From
                  <input
                    type="date"
                    required
                    value={join.from}
                    onChange={(event) => {
                      setJoining({
                        ...joining,
                        [team.id]: { ...join, from: event.currentTarget.value },
                      });
                    }}
                    className="form-control mt-1"
                  />
                </label>
                <div className="col-sm-2">
                  <button
                    type="submit"
                    className="btn"
                    disabled={busy || !join.person || !join.from}
                  >
                    <Icon icon={ACTION_ICONS.add} size="md" inButton />
                    Add
                  </button>
                </div>
              </form>
            </div>
          );
        })
      )}
      <form
        className="row g-2 align-items-end"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            await createTeam(
              { name: name.trim(), lead_person_id: lead ? Number(lead) : null },
              csrf,
            );
            setName("");
            setLead("");
            onChanged();
          });
        }}
      >
        <label className="col-sm-4 fw-medium">
          New team
          <input
            required
            maxLength={100}
            value={name}
            onChange={(event) => {
              setName(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="col-sm-4 fw-medium">
          Lead
          <select
            value={lead}
            onChange={(event) => {
              setLead(event.currentTarget.value);
            }}
            className="form-select mt-1"
          >
            <option value="">None</option>
            {(people.data ?? []).map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <div className="col-sm-2">
          <button type="submit" className="btn" disabled={busy || !name.trim()}>
            <Icon icon={ACTION_ICONS.add} size="md" inButton />
            Add team
          </button>
        </div>
      </form>
    </section>
  );
}

function Month({
  month,
  version,
  csrf,
  onChanged,
}: {
  month: string;
  version: number;
  csrf: string;
  onChanged: () => void;
}) {
  const day = `${month}-01`;
  const plan = useLoad(`plan-capacity-${month}#${String(version)}`, (signal) =>
    getCapacity(day, signal),
  );
  const current = useLoad(`plan-allocations-${month}#${String(version)}`, (signal) =>
    listAllocations(day, signal),
  );
  const items = useLoad(`plan-items#${String(version)}`, (signal) => listItems(signal));
  const teams = useLoad(`plan-teams#${String(version)}`, (signal) => listTeams(signal));
  const people = useLoad("plan-people", (signal) => listPlanPeople(signal));
  const { problems, busy, run } = usePlanChange();
  const [item, setItem] = useState("");
  const [whom, setWhom] = useState("");
  const [percent, setPercent] = useState("50");
  const initiatives = (items.data ?? []).filter(
    (i) => i.level === "initiative" && i.state !== "done" && i.state !== "cancelled",
  );
  const itemName = new Map((items.data ?? []).map((i) => [i.id, i.name]));
  const teamName = new Map((teams.data ?? []).map((t) => [t.id, t.name]));
  const personName = new Map((people.data ?? []).map((p) => [p.id, p.name]));
  return (
    <>
      <section aria-labelledby="capacity-title" className={cardClass}>
        <h2 id="capacity-title" className="card-title">
          Capacity in {month}
        </h2>
        <p className="text-secondary">
          Planned hours come from allocations and are estimates. Approved hours are the actuals.
          Capacity is each schedule less holidays and approved leave.
        </p>
        {plan.error ? (
          <ErrorMessage error={plan.error} retry={plan.retry} />
        ) : !plan.data ? (
          <Loading label="Calculating capacity…" rows={3} />
        ) : plan.data.people.length === 0 ? (
          <p className="mb-0">No one is on a team or allocated this month.</p>
        ) : (
          <div className="table-responsive">
            <table className="table table-vcenter">
              <thead>
                <tr>
                  <th>Person</th>
                  <th className="text-end">Capacity (h)</th>
                  <th className="text-end">Planned (h)</th>
                  <th className="text-end">Approved (h)</th>
                  <th>Allocated to</th>
                </tr>
              </thead>
              <tbody>
                {plan.data.people.map((p) => (
                  <tr key={p.person_id}>
                    <td>{p.name}</td>
                    <td className="text-end">{hours(p.capacity_minutes)}</td>
                    <td className="text-end">
                      {hours(p.planned_minutes)}
                      {p.over_allocated && (
                        <>
                          {" "}
                          <Badge tone="danger">Over-allocated</Badge>
                        </>
                      )}
                    </td>
                    <td className="text-end">{hours(p.approved_minutes)}</td>
                    <td>
                      {p.shares
                        .map(
                          (s) =>
                            `${s.item_name} ${String(s.percent)} %${
                              s.team_id ? ` via ${teamName.get(s.team_id) ?? "team"}` : ""
                            }`,
                        )
                        .join("; ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {plan.data && plan.data.teams.length > 0 && (
          <ul className="mb-0">
            {plan.data.teams.map((t) => (
              <li key={t.team_id}>
                {t.name}: {String(t.members)} members, capacity {hours(t.capacity_minutes)} h,
                planned {hours(t.planned_minutes)} h
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-labelledby="allocations-title" className={cardClass}>
        <h2 id="allocations-title" className="card-title">
          Allocations in {month}
        </h2>
        <Problems messages={problems} />
        {current.data && current.data.length > 0 ? (
          <ul>
            {current.data.map((a) => (
              <li key={a.id}>
                {itemName.get(a.item_id) ?? `#${String(a.item_id)}`}:{" "}
                {a.team_id
                  ? `team ${teamName.get(a.team_id) ?? String(a.team_id)}`
                  : (personName.get(a.person_id ?? 0) ?? `person ${String(a.person_id)}`)}{" "}
                {String(a.percent)} %{" "}
                <button
                  type="button"
                  className="btn btn-sm"
                  disabled={busy}
                  onClick={() => {
                    void run(async () => {
                      await withdrawAllocation(a.id, csrf);
                      onChanged();
                    });
                  }}
                >
                  Withdraw
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p>No allocations this month.</p>
        )}
        <form
          className="row g-2 align-items-end"
          onSubmit={(event) => {
            event.preventDefault();
            const [kind, id] = whom.split(":");
            void run(async () => {
              await allocate(
                Number(item),
                {
                  month: day,
                  person_id: kind === "person" ? Number(id) : null,
                  team_id: kind === "team" ? Number(id) : null,
                  percent: Number(percent),
                  reason: null,
                },
                csrf,
              );
              onChanged();
            });
          }}
        >
          <label className="col-sm-4 fw-medium">
            Initiative
            <select
              required
              value={item}
              onChange={(event) => {
                setItem(event.currentTarget.value);
              }}
              className="form-select mt-1"
            >
              <option value="">Choose…</option>
              {initiatives.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                </option>
              ))}
            </select>
          </label>
          <label className="col-sm-4 fw-medium">
            Person or team
            <select
              required
              value={whom}
              onChange={(event) => {
                setWhom(event.currentTarget.value);
              }}
              className="form-select mt-1"
            >
              <option value="">Choose…</option>
              {(teams.data ?? []).map((t) => (
                <option key={`t${String(t.id)}`} value={`team:${String(t.id)}`}>
                  Team {t.name}
                </option>
              ))}
              {(people.data ?? []).map((p) => (
                <option key={`p${String(p.id)}`} value={`person:${String(p.id)}`}>
                  {p.name}
                </option>
              ))}
            </select>
          </label>
          <label className="col-sm-2 fw-medium">
            Percent
            <input
              type="number"
              min={1}
              max={100}
              required
              value={percent}
              onChange={(event) => {
                setPercent(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <div className="col-sm-2">
            <button type="submit" className="btn" disabled={busy || !item || !whom}>
              Allocate
            </button>
          </div>
        </form>
      </section>
    </>
  );
}

/** Teams, capacity and allocations. */
export function CapacityPage() {
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const [version, setVersion] = useState(0);
  const [month, setMonth] = useState(thisMonth());
  const changed = () => {
    setVersion((v) => v + 1);
  };
  return (
    <div className="stack-3">
      <PageHeader
        title="Capacity"
        subtitle="Teams, what people can give in a month, and how it is planned across initiatives."
      />
      <label className="fw-medium" style={{ maxWidth: "12rem" }}>
        Month
        <input
          type="month"
          value={month}
          onChange={(event) => {
            if (event.currentTarget.value) setMonth(event.currentTarget.value);
          }}
          className="form-control mt-1"
        />
      </label>
      <CapacityHeatMap month={month} version={version} />
      <Month month={month} version={version} csrf={csrf} onChanged={changed} />
      <Teams version={version} csrf={csrf} onChanged={changed} />
    </div>
  );
}
