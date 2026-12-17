import { useState } from "react";

import { personName } from "../api/manager";
import {
  RISK_STATES,
  STATUSES,
  addAssumption,
  addDependency,
  addRisk,
  changeAssumption,
  changeRisk,
  endDependency,
  getStanding,
  listAssumptions,
  listDependencies,
  listItems,
  listRisks,
  reportStatus,
  type DependencyKind,
  type RiskLevel,
  type RiskState,
  type Status,
} from "../api/portfolio";
import { useLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { Problems } from "../settings/parts";
import { Badge, type Tone } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { usePlanChange } from "./usePlanChange";
import { stateLabel } from "../ui/stateLabel";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const STATUS_TONES: Record<Status, Tone> = {
  on_track: "success",
  at_risk: "warning",
  off_track: "danger",
};
const RISK_LEVELS: RiskLevel[] = ["low", "medium", "high"];

interface Props {
  id: number;
  level: "initiative" | "milestone";
  version: number;
  canManage: boolean;
  csrf: string;
  onChanged: () => void;
}

/** An initiative's status reports beside the providers' view and its milestones' dates. */
function Reports({ id, version, canManage, csrf, onChanged }: Omit<Props, "level">) {
  const found = useLoad(`plan-standing-${String(id)}#${String(version)}`, (signal) =>
    getStanding(id, signal),
  );
  const { problems, busy, run } = usePlanChange();
  const [status, setStatus] = useState<Status>("on_track");
  const [note, setNote] = useState("");
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading status…" rows={2} />;
  const standing = found.data;
  const latest = standing.statuses[0];
  return (
    <div className="mb-3">
      <h3 className="h4">Status</h3>
      <Problems messages={problems} />
      <p className="mb-1">
        Reported:{" "}
        {latest ? (
          <>
            <Badge tone={STATUS_TONES[latest.status]}>{STATUSES[latest.status]}</Badge>{" "}
            {latest.reported_at.slice(0, 10)} by {personName(latest.reported_by)}
            {latest.note ? ` (${latest.note})` : ""}
          </>
        ) : (
          "no report yet"
        )}
        . Open risks: {String(standing.open_risks)}. Broken assumptions:{" "}
        {String(standing.broken_assumptions)}.
      </p>
      {standing.milestones.length > 0 && (
        <ul className="mb-1">
          {standing.milestones.map((m) => (
            <li key={m.id}>
              {m.name}: target {m.target_on ?? "not set"}
              {m.late && (
                <>
                  {" "}
                  <Badge tone="danger">Past target</Badge>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {standing.statuses.length > 1 && (
        <details className="mb-1">
          <summary>Earlier reports</summary>
          <ul className="mb-0">
            {standing.statuses.slice(1).map((s) => (
              <li key={s.id}>
                {s.reported_at.slice(0, 10)}: {STATUSES[s.status]}
                {s.note ? ` (${s.note})` : ""}
              </li>
            ))}
          </ul>
        </details>
      )}
      {canManage && (
        <form
          className="row g-2 align-items-end"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await reportStatus(id, { status, note: note.trim() || null }, csrf);
              setNote("");
              onChanged();
            });
          }}
        >
          <label className="col-sm-3 fw-medium">
            Report status
            <select
              value={status}
              onChange={(event) => {
                setStatus(event.currentTarget.value as Status);
              }}
              className="form-select mt-1"
            >
              {Object.entries(STATUSES).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="col-sm-6 fw-medium">
            Note
            <input
              maxLength={2000}
              value={note}
              onChange={(event) => {
                setNote(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <div className="col-sm-2">
            <button type="submit" className="btn" disabled={busy}>
              Report
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

function Dependencies({ id, version, canManage, csrf, onChanged }: Omit<Props, "level">) {
  const found = useLoad(`plan-deps-${String(id)}#${String(version)}`, (signal) =>
    listDependencies(id, signal),
  );
  const items = useLoad(`plan-items#${String(version)}`, (signal) => listItems(signal));
  const { problems, busy, run } = usePlanChange();
  const [on, setOn] = useState("");
  const [kind, setKind] = useState<DependencyKind>("blocks");
  const [ending, setEnding] = useState<number | null>(null);
  const [reason, setReason] = useState("");
  const choices = (items.data ?? []).filter(
    (i) => i.id !== id && (i.level === "initiative" || i.level === "milestone"),
  );
  return (
    <div className="mb-3">
      <h3 className="h4">Dependencies</h3>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading dependencies…" rows={1} />
      ) : found.data.length === 0 ? (
        <p>None recorded.</p>
      ) : (
        <ul>
          {found.data.map((d) => (
            <li key={d.id}>
              {d.item_id === id ? (
                <>
                  {d.kind === "blocks" ? "Needs" : "Relates to"} {d.depends_on_name}
                </>
              ) : (
                <>
                  {d.kind === "blocks" ? "Needed by" : "Related to"} {d.item_name}
                </>
              )}
              {d.late && (
                <>
                  {" "}
                  <Badge tone="danger">Late</Badge>
                </>
              )}
              {d.reason ? ` (${d.reason})` : ""}
              {canManage && ending !== d.id && (
                <>
                  {" "}
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setEnding(d.id);
                    }}
                  >
                    End
                  </button>
                </>
              )}
              {ending === d.id && (
                <form
                  className="d-flex gap-1 mt-1"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void run(async () => {
                      await endDependency(d.id, reason.trim(), csrf);
                      setEnding(null);
                      setReason("");
                      onChanged();
                    });
                  }}
                >
                  <input
                    required
                    aria-label="Why end this dependency"
                    placeholder="Reason"
                    maxLength={2000}
                    value={reason}
                    onChange={(event) => {
                      setReason(event.currentTarget.value);
                    }}
                    className="form-control form-control-sm"
                  />
                  <button type="submit" className="btn btn-sm" disabled={busy || !reason.trim()}>
                    End dependency
                  </button>
                </form>
              )}
            </li>
          ))}
        </ul>
      )}
      {canManage && (
        <form
          className="row g-2 align-items-end"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await addDependency(id, { depends_on_id: Number(on), kind, reason: null }, csrf);
              setOn("");
              onChanged();
            });
          }}
        >
          <label className="col-sm-5 fw-medium">
            Depends on
            <select
              required
              value={on}
              onChange={(event) => {
                setOn(event.currentTarget.value);
              }}
              className="form-select mt-1"
            >
              <option value="">Choose…</option>
              {choices.map((i) => (
                <option key={i.id} value={i.id}>
                  {i.name}
                </option>
              ))}
            </select>
          </label>
          <label className="col-sm-3 fw-medium">
            Kind
            <select
              value={kind}
              onChange={(event) => {
                setKind(event.currentTarget.value as DependencyKind);
              }}
              className="form-select mt-1"
            >
              <option value="blocks">Blocks</option>
              <option value="relates">Relates</option>
            </select>
          </label>
          <div className="col-sm-2">
            <button type="submit" className="btn" disabled={busy || !on}>
              <Icon icon={ACTION_ICONS.add} size="md" inButton />
              Add
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

function Risks({ id, version, canManage, csrf, onChanged }: Omit<Props, "level">) {
  const found = useLoad(`plan-risks-${String(id)}#${String(version)}`, (signal) =>
    listRisks(id, signal),
  );
  const { problems, busy, run } = usePlanChange();
  const [title, setTitle] = useState("");
  const [likelihood, setLikelihood] = useState<RiskLevel>("medium");
  const [impact, setImpact] = useState<RiskLevel>("medium");
  const [changing, setChanging] = useState<number | null>(null);
  const [state, setState] = useState<RiskState>("mitigated");
  const [why, setWhy] = useState("");
  return (
    <div className="mb-3">
      <h3 className="h4">Risks</h3>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading risks…" rows={1} />
      ) : found.data.length === 0 ? (
        <p>None recorded.</p>
      ) : (
        <ul>
          {found.data.map((r) => (
            <li key={r.id}>
              {r.title}: likelihood {r.likelihood}, impact {r.impact}, {RISK_STATES[r.state]}
              {r.state_reason ? ` (${r.state_reason})` : ""}
              {r.owner ? `, owner ${personName(r.owner)}` : ""}
              {r.review_due && (
                <>
                  {" "}
                  <Badge tone="warning">Review due</Badge>
                </>
              )}
              {canManage && changing !== r.id && (
                <>
                  {" "}
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setChanging(r.id);
                    }}
                  >
                    Change state
                  </button>
                </>
              )}
              {changing === r.id && (
                <form
                  className="d-flex gap-1 mt-1"
                  onSubmit={(event) => {
                    event.preventDefault();
                    void run(async () => {
                      await changeRisk(
                        r.id,
                        state === "accepted"
                          ? { state, state_reason: why.trim() }
                          : { state, reason: why.trim() || null },
                        csrf,
                      );
                      setChanging(null);
                      setWhy("");
                      onChanged();
                    });
                  }}
                >
                  <select
                    aria-label={`New state for ${r.title}`}
                    value={state}
                    onChange={(event) => {
                      setState(event.currentTarget.value as RiskState);
                    }}
                    className="form-select form-select-sm"
                  >
                    {Object.entries(RISK_STATES).map(([value, label]) => (
                      <option key={value} value={value}>
                        {label}
                      </option>
                    ))}
                  </select>
                  <input
                    required={state === "accepted"}
                    aria-label={`Why, for ${r.title}`}
                    placeholder={state === "accepted" ? "Why accept it" : "Reason"}
                    maxLength={2000}
                    value={why}
                    onChange={(event) => {
                      setWhy(event.currentTarget.value);
                    }}
                    className="form-control form-control-sm"
                  />
                  <button type="submit" className="btn btn-sm" disabled={busy}>
                    <Icon icon={ACTION_ICONS.save} size="sm" inButton />
                    Save
                  </button>
                </form>
              )}
            </li>
          ))}
        </ul>
      )}
      {canManage && (
        <form
          className="row g-2 align-items-end"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await addRisk(
                id,
                { title: title.trim(), likelihood, impact, mitigation: null },
                csrf,
              );
              setTitle("");
              onChanged();
            });
          }}
        >
          <label className="col-sm-5 fw-medium">
            New risk
            <input
              required
              maxLength={200}
              value={title}
              onChange={(event) => {
                setTitle(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="col-sm-2 fw-medium">
            Likelihood
            <select
              value={likelihood}
              onChange={(event) => {
                setLikelihood(event.currentTarget.value as RiskLevel);
              }}
              className="form-select mt-1"
            >
              {RISK_LEVELS.map((l) => (
                <option key={l}>{l}</option>
              ))}
            </select>
          </label>
          <label className="col-sm-2 fw-medium">
            Impact
            <select
              value={impact}
              onChange={(event) => {
                setImpact(event.currentTarget.value as RiskLevel);
              }}
              className="form-select mt-1"
            >
              {RISK_LEVELS.map((l) => (
                <option key={l}>{l}</option>
              ))}
            </select>
          </label>
          <div className="col-sm-2">
            <button type="submit" className="btn" disabled={busy || !title.trim()}>
              <Icon icon={ACTION_ICONS.add} size="md" inButton />
              Add
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

function Assumptions({ id, version, canManage, csrf, onChanged }: Omit<Props, "level">) {
  const found = useLoad(`plan-assumptions-${String(id)}#${String(version)}`, (signal) =>
    listAssumptions(id, signal),
  );
  const { problems, busy, run } = usePlanChange();
  const [statement, setStatement] = useState("");
  const [checkBy, setCheckBy] = useState("");
  return (
    <div className="mb-3">
      <h3 className="h4">Assumptions</h3>
      <Problems messages={problems} />
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading assumptions…" rows={1} />
      ) : found.data.length === 0 ? (
        <p>None stated.</p>
      ) : (
        <ul>
          {found.data.map((a) => (
            <li key={a.id}>
              {a.statement}: {stateLabel(a.state).toLowerCase()}
              {a.check_by ? `, check by ${a.check_by}` : ""}
              {a.check_due && (
                <>
                  {" "}
                  <Badge tone="warning">Check due</Badge>
                </>
              )}
              {canManage &&
                (["held", "broken"] as const)
                  .filter((s) => s !== a.state)
                  .map((s) => (
                    <button
                      key={s}
                      type="button"
                      className="btn btn-sm ms-1"
                      disabled={busy}
                      onClick={() => {
                        void run(async () => {
                          await changeAssumption(a.id, { state: s, reason: null }, csrf);
                          onChanged();
                        });
                      }}
                    >
                      Mark {s}
                    </button>
                  ))}
            </li>
          ))}
        </ul>
      )}
      {canManage && (
        <form
          className="row g-2 align-items-end"
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => {
              await addAssumption(
                id,
                { statement: statement.trim(), check_by: checkBy || null },
                csrf,
              );
              setStatement("");
              onChanged();
            });
          }}
        >
          <label className="col-sm-6 fw-medium">
            New assumption
            <input
              required
              maxLength={2000}
              value={statement}
              onChange={(event) => {
                setStatement(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <label className="col-sm-3 fw-medium">
            Check by
            <input
              type="date"
              value={checkBy}
              onChange={(event) => {
                setCheckBy(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <div className="col-sm-2">
            <button type="submit" className="btn" disabled={busy || !statement.trim()}>
              <Icon icon={ACTION_ICONS.add} size="md" inButton />
              Add
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

/** Status, dependencies, risks and assumptions of an initiative or milestone. */
export function Standing({ level, ...props }: Props) {
  return (
    <>
      {level === "initiative" && <Reports {...props} />}
      <Dependencies {...props} />
      <Risks {...props} />
      {level === "initiative" && <Assumptions {...props} />}
    </>
  );
}
