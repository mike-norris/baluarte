import { useState } from "react";
import { WorkItemField } from "../ui/WorkItemField";

import {
  CLASSIFIED_BY,
  PHASES,
  addPolicyVersion,
  approve,
  createPolicy,
  getQueue,
  listClassifications,
  listPhases,
  listPolicies,
  propose,
  reject,
  setPhase,
  treatmentLabel,
  whatApplies,
  withdraw,
  type Applied,
  type Classification,
  type Phase,
  type Policy,
  type Treatment,
} from "../api/classifications";
import { hoursOf } from "../api/calendars";
import { CLASSIFIED, SOURCES as LABEL_SOURCES } from "../api/labelMaps";
import { personName } from "../api/manager";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { leavesOwnToOthers, type CurrentUser } from "../auth/session";
import { ErrorMessage } from "../components/ErrorMessage";
import { asApiError, cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";
import { stateLabel } from "../ui/stateLabel";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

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

interface Section {
  csrf: string;
  version: number;
  user: CurrentUser | null;
  canApprove: boolean;
  canKeep: boolean;
  onChanged: (message: string) => void;
}

/** Why labels left time unclassified, or which labels classified it. */
function labelNote(result: Applied): string {
  if (!result.label_source) return "";
  const labels = result.labels.length ? ` (${result.labels.join(", ")})` : "";
  if (result.source === "label" || result.source === "epic_label") return labels;
  if (CLASSIFIED.includes(result.label_source)) return "";
  return `; ${LABEL_SOURCES[result.label_source].toLowerCase()}${labels}`;
}

/** Treatment and percentage fields, shared by proposals and decisions. */
function TreatmentFields({
  treatment,
  percent,
  onTreatment,
  onPercent,
}: {
  treatment: Treatment;
  percent: string;
  onTreatment: (value: Treatment) => void;
  onPercent: (value: string) => void;
}) {
  return (
    <>
      <label className="fw-medium">
        Treatment
        <select
          value={treatment}
          onChange={(event) => {
            onTreatment(event.currentTarget.value as Treatment);
          }}
          className="form-select mt-1"
        >
          <option value="capex">CapEx</option>
          <option value="opex">OpEx</option>
          <option value="mixed">Mixed</option>
        </select>
      </label>
      {treatment === "mixed" && (
        <label className="fw-medium">
          CapEx %
          <input
            type="number"
            required
            min={1}
            max={99}
            value={percent}
            onChange={(event) => {
              onPercent(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
      )}
    </>
  );
}

function versionsOf(policies: Policy[]) {
  return policies.flatMap((policy) =>
    policy.versions.map((version) => ({
      id: version.id,
      label: `${policy.name} v${String(version.version)} (from ${version.effective_from})`,
    })),
  );
}

function Decide({
  item,
  policies,
  csrf,
  onChanged,
}: {
  item: Classification;
  policies: Policy[];
  csrf: string;
  onChanged: (message: string) => void;
}) {
  const choices = versionsOf(policies);
  const { problems, busy, run } = useChange();
  const [versionId, setVersionId] = useState(choices[0] ? String(choices[0].id) : "");
  const [treatment, setTreatment] = useState<Treatment>(item.proposed_treatment);
  const [percent, setPercent] = useState(String(item.proposed_capex_percent || 50));
  const [note, setNote] = useState("");
  const changed =
    treatment !== item.proposed_treatment ||
    (treatment === "mixed" && Number(percent) !== item.proposed_capex_percent);
  return (
    <div className="stack-2">
      <Problems messages={problems} />
      {choices.length === 0 ? (
        <p className="text-secondary">Add a capitalization policy before approving.</p>
      ) : (
        <form
          className="d-flex flex-wrap align-items-end gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() =>
              approve(
                item.id,
                {
                  policy_version_id: Number(versionId),
                  ...(changed
                    ? {
                        treatment,
                        capex_percent: treatment === "mixed" ? Number(percent) : null,
                      }
                    : {}),
                  note: note.trim() || null,
                },
                csrf,
              ),
            ).then((ok) => {
              if (ok) onChanged(`${item.target} was approved.`);
            });
          }}
        >
          <label className="fw-medium">
            Under policy
            <select
              value={versionId}
              onChange={(event) => {
                setVersionId(event.currentTarget.value);
              }}
              className="form-select mt-1"
            >
              {choices.map((choice) => (
                <option key={choice.id} value={String(choice.id)}>
                  {choice.label}
                </option>
              ))}
            </select>
          </label>
          <TreatmentFields
            treatment={treatment}
            percent={percent}
            onTreatment={setTreatment}
            onPercent={setPercent}
          />
          <label className="fw-medium">
            Note
            <input
              value={note}
              maxLength={4000}
              required={changed}
              aria-label={`Note on ${item.target}`}
              onChange={(event) => {
                setNote(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          <button type="submit" className="btn btn-primary" disabled={busy || !versionId}>
            <Icon icon={ACTION_ICONS.approve} size="md" inButton />
            Approve
          </button>
          <button
            type="button"
            className="btn"
            disabled={busy || !note.trim()}
            title="Give a note to reject"
            onClick={() => {
              void run(() => reject(item.id, note.trim(), csrf)).then((ok) => {
                if (ok) onChanged(`${item.target} was rejected.`);
              });
            }}
          >
            Reject
          </button>
        </form>
      )}
    </div>
  );
}

function ProposalRow({
  item,
  policies,
  section,
}: {
  item: Classification;
  policies: Policy[];
  section: Section;
}) {
  const { busy, run } = useChange();
  const own = item.proposed_by.user_id === section.user?.user_id;
  const mayDecide =
    section.canApprove && !leavesOwnToOthers(section.user, item.proposed_by.user_id);
  return (
    <li className="border rounded p-2 stack-2">
      <div>
        <strong>{item.target}</strong>: {treatmentLabel(item.treatment, item.capex_percent)}
        {item.always_opex ? ", always" : ""} from {item.effective_from}, proposed by{" "}
        {personName(item.proposed_by)}
      </div>
      <p className="mb-0 text-secondary">{item.rationale}</p>
      {own && (
        <div>
          <button
            type="button"
            className="btn btn-sm"
            disabled={busy}
            onClick={() => {
              void run(() => withdraw(item.id, section.csrf)).then((ok) => {
                if (ok) section.onChanged(`Your proposal for ${item.target} was withdrawn.`);
              });
            }}
          >
            Withdraw
          </button>
        </div>
      )}
      {mayDecide && (
        <Decide item={item} policies={policies} csrf={section.csrf} onChanged={section.onChanged} />
      )}
    </li>
  );
}

function QueueSection(section: Section) {
  const found = useLoad(`classify-queue#${String(section.version)}`, (signal) =>
    Promise.all([getQueue(signal), listPolicies(signal)]),
  );
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading the review queue…" rows={3} />;
  const [queue, policies] = found.data;
  return (
    <section aria-labelledby="queue-title" className={cardClass}>
      <h2 id="queue-title" className="card-title">
        To review
      </h2>
      <h3>Unclassified approved time</h3>
      <p className="text-secondary">
        Approved time from {queue.since} to {queue.until} with no approved classification. It is
        reported as pending, never as CapEx.
      </p>
      {queue.pending.length === 0 ? (
        <p>None.</p>
      ) : (
        <ul className="list-unstyled stack-1">
          {queue.pending.map((item) => (
            <li key={item.target_key}>
              <strong>{item.label}</strong>: {hoursOf(item.minutes)}
              {item.proposed_id !== null && (
                <>
                  {" "}
                  <Badge tone="info">Proposal waiting</Badge>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      <h3 className="mt-3">Proposals</h3>
      {queue.proposals.length === 0 ? (
        <p>No proposals are waiting.</p>
      ) : (
        <ul className="list-unstyled stack-2">
          {queue.proposals.map((item) => (
            <ProposalRow key={item.id} item={item} policies={policies} section={section} />
          ))}
        </ul>
      )}
      {queue.stale.length > 0 && (
        <>
          <h3 className="mt-3">Approved under a replaced policy version</h3>
          <ul className="list-unstyled stack-1">
            {queue.stale.map((item) => (
              <li key={item.id}>
                <strong>{item.target}</strong>: {treatmentLabel(item.treatment, item.capex_percent)}{" "}
                from {item.effective_from}. Propose it again to review it under the current version.
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function ProposeSection({ csrf, onChanged }: Section) {
  const { problems, busy, run } = useChange();
  const [on, setOn] = useState<"item" | "category">("item");
  const [target, setTarget] = useState("");
  const [treatment, setTreatment] = useState<Treatment>("capex");
  const [percent, setPercent] = useState("50");
  const [from, setFrom] = useState("");
  const [rationale, setRationale] = useState("");
  const [always, setAlways] = useState(false);
  return (
    <section aria-labelledby="propose-title" className={cardClass}>
      <h2 id="propose-title" className="card-title">
        Propose a classification
      </h2>
      <p className="text-secondary">
        Finance approves or rejects each proposal. The most specific approved classification
        applies: the issue, then its epic, then the project, then the work category.
      </p>
      <Problems messages={problems} />
      <form
        className="d-flex flex-wrap align-items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void run(() =>
            propose(
              {
                reference: on === "item" ? target.trim() : null,
                category: on === "category" ? target.trim() : null,
                treatment,
                capex_percent: treatment === "mixed" ? Number(percent) : null,
                effective_from: from,
                rationale: rationale.trim(),
                always_opex: on === "category" && treatment === "opex" && always,
              },
              csrf,
            ),
          ).then((ok) => {
            if (ok) {
              setRationale("");
              onChanged(`Your proposal for ${target.trim()} is waiting for finance.`);
            }
          });
        }}
      >
        <label className="fw-medium">
          Classify
          <select
            value={on}
            onChange={(event) => {
              setOn(event.currentTarget.value as "item" | "category");
            }}
            className="form-select mt-1"
          >
            <option value="item">A project, epic or issue</option>
            <option value="category">A work category</option>
          </select>
        </label>
        {on === "item" ? (
          <WorkItemField
            value={target}
            onChange={setTarget}
            kinds={["project", "epic", "issue"]}
            required
          />
        ) : (
          <label className="fw-medium">
            Category key
            <input
              required
              value={target}
              placeholder="meeting"
              maxLength={500}
              onChange={(event) => {
                setTarget(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
        )}
        <TreatmentFields
          treatment={treatment}
          percent={percent}
          onTreatment={setTreatment}
          onPercent={setPercent}
        />
        {on === "category" && treatment === "opex" && (
          <label className="form-check mb-2">
            <input
              type="checkbox"
              className="form-check-input"
              checked={always}
              onChange={(event) => {
                setAlways(event.currentTarget.checked);
              }}
            />
            <span className="form-check-label">Always OpEx, whatever the work item</span>
          </label>
        )}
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
        <label className="fw-medium flex-grow-1">
          Rationale
          <input
            required
            value={rationale}
            maxLength={4000}
            onChange={(event) => {
              setRationale(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <button
          type="submit"
          className="btn"
          disabled={busy || !target.trim() || !from || !rationale.trim()}
        >
          Propose
        </button>
      </form>
    </section>
  );
}

function AppliesSection() {
  const [reference, setReference] = useState("");
  const [category, setCategory] = useState("");
  const [on, setOn] = useState("");
  const [result, setResult] = useState<Applied | null>(null);
  const { problems, busy, run } = useChange();
  return (
    <section aria-labelledby="applies-title" className={cardClass}>
      <h2 id="applies-title" className="card-title">
        What applies
      </h2>
      <Problems messages={problems} />
      <form
        className="d-flex flex-wrap align-items-end gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            setResult(await whatApplies(reference, category, on));
          });
        }}
      >
        <WorkItemField
          value={reference}
          onChange={setReference}
          kinds={["project", "epic", "issue"]}
        />
        <label className="fw-medium">
          Category
          <input
            value={category}
            maxLength={40}
            onChange={(event) => {
              setCategory(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          On
          <input
            type="date"
            value={on}
            onChange={(event) => {
              setOn(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <button
          type="submit"
          className="btn"
          disabled={busy || (!reference.trim() && !category.trim())}
        >
          Check
        </button>
      </form>
      {result && (
        <p className="mt-2" role="status">
          {result.state === "pending" || !result.treatment || !result.source
            ? `Pending on ${result.on}: no approved classification applies${labelNote(result)}${result.proposed_id !== null ? "; a proposal is waiting" : ""}.`
            : `${treatmentLabel(result.treatment, result.capex_percent)} on ${result.on}, from ${CLASSIFIED_BY[result.source]}${labelNote(result)}${result.phase ? ` (phase: ${PHASES[result.phase]})` : ""}.`}
        </p>
      )}
    </section>
  );
}

function ApprovedSection({ version }: Section) {
  const [all, setAll] = useState(false);
  const found = useLoad(`classify-approved-${String(all)}#${String(version)}`, (signal) =>
    listClassifications(all ? [] : ["approved"], signal),
  );
  return (
    <section aria-labelledby="approved-title" className={cardClass}>
      <div className="d-flex flex-wrap justify-content-between align-items-center gap-2">
        <h2 id="approved-title" className="card-title mb-0">
          Classifications
        </h2>
        <label className="form-check mb-0">
          <input
            type="checkbox"
            className="form-check-input"
            checked={all}
            onChange={(event) => {
              setAll(event.currentTarget.checked);
            }}
          />
          <span className="form-check-label">Show every decision</span>
        </label>
      </div>
      {found.error ? (
        <ErrorMessage error={found.error} retry={found.retry} />
      ) : !found.data ? (
        <Loading label="Loading classifications…" rows={3} />
      ) : found.data.length === 0 ? (
        <p className="mt-2">None yet.</p>
      ) : (
        <div className="table-responsive mt-2">
          <table className="table table-vcenter">
            <thead>
              <tr>
                <th>Target</th>
                <th>From</th>
                <th>Treatment</th>
                <th>State</th>
                <th>Decided by</th>
              </tr>
            </thead>
            <tbody>
              {found.data.map((item) => (
                <tr key={item.id}>
                  <td>{item.target}</td>
                  <td>{item.effective_from}</td>
                  <td>
                    {treatmentLabel(item.treatment, item.capex_percent)}
                    {item.always_opex ? ", always" : ""}
                    {item.treatment !== item.proposed_treatment ||
                    item.capex_percent !== item.proposed_capex_percent
                      ? ` (proposed ${treatmentLabel(item.proposed_treatment, item.proposed_capex_percent)})`
                      : ""}
                  </td>
                  <td>{stateLabel(item.state)}</td>
                  <td>
                    {item.decided_by ? personName(item.decided_by) : "Waiting"}
                    {item.decision_note ? `: ${item.decision_note}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function PoliciesSection({ csrf, version, canKeep, onChanged }: Section) {
  const found = useLoad(`classify-policies#${String(version)}`, (signal) =>
    Promise.all([listPolicies(signal), listPhases(signal)]),
  );
  const { problems, busy, run } = useChange();
  const [name, setName] = useState("");
  const [body, setBody] = useState("");
  const [from, setFrom] = useState("");
  const [policyId, setPolicyId] = useState("");
  const [project, setProject] = useState("");
  const [phase, setPhaseValue] = useState<Phase>("development");
  const [phaseFrom, setPhaseFrom] = useState("");

  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading policies…" rows={2} />;
  const [policies, phases] = found.data;
  const existing = policies.find((policy) => String(policy.id) === policyId);
  return (
    <section aria-labelledby="policies-title" className={cardClass}>
      <h2 id="policies-title" className="card-title">
        Policies and phases
      </h2>
      {policies.length === 0 ? (
        <p>No capitalization policy yet.</p>
      ) : (
        <ul className="list-unstyled stack-2">
          {policies.map((policy) => (
            <li key={policy.id}>
              <strong>{policy.name}</strong>
              <ul>
                {policy.versions.map((v) => (
                  <li key={v.id}>
                    Version {v.version} from {v.effective_from}: {v.body}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
      <h3 className="mt-2">Project phases</h3>
      {phases.length === 0 ? (
        <p>No phases set. A preliminary or post-implementation phase makes a project OpEx.</p>
      ) : (
        <ul className="list-unstyled stack-1">
          {phases.map((row) => (
            <li key={row.id}>
              {row.project}: {PHASES[row.phase]} from {row.effective_from}
              {row.reason ? `, ${row.reason}` : ""}
            </li>
          ))}
        </ul>
      )}
      {canKeep && (
        <>
          <Problems messages={problems} />
          <form
            className="stack-2 mt-2"
            onSubmit={(event) => {
              event.preventDefault();
              void run(() =>
                existing
                  ? addPolicyVersion(existing.id, { body: body.trim(), effective_from: from }, csrf)
                  : createPolicy(
                      { name: name.trim(), body: body.trim(), effective_from: from },
                      csrf,
                    ),
              ).then((ok) => {
                if (ok) {
                  setBody("");
                  setName("");
                  onChanged(
                    existing ? `${existing.name} has a new version.` : `${name.trim()} was added.`,
                  );
                }
              });
            }}
          >
            <div className="d-flex flex-wrap align-items-end gap-2">
              <label className="fw-medium">
                Policy
                <select
                  value={policyId}
                  onChange={(event) => {
                    setPolicyId(event.currentTarget.value);
                  }}
                  className="form-select mt-1"
                >
                  <option value="">A new policy</option>
                  {policies.map((policy) => (
                    <option key={policy.id} value={String(policy.id)}>
                      New version of {policy.name}
                    </option>
                  ))}
                </select>
              </label>
              {!existing && (
                <label className="fw-medium">
                  Policy name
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
              )}
              <label className="fw-medium">
                Effective from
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
            </div>
            <label className="d-block fw-medium">
              Policy text
              <textarea
                required
                rows={3}
                value={body}
                maxLength={20000}
                onChange={(event) => {
                  setBody(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <button type="submit" className="btn" disabled={busy || !body.trim() || !from}>
              <Icon icon={ACTION_ICONS.add} size="md" inButton />
              {existing ? "Add version" : "Add policy"}
            </button>
          </form>
          <form
            className="d-flex flex-wrap align-items-end gap-2 mt-3"
            onSubmit={(event) => {
              event.preventDefault();
              void run(() =>
                setPhase(
                  { project: project.trim(), phase, effective_from: phaseFrom, reason: null },
                  csrf,
                ),
              ).then((ok) => {
                if (ok)
                  onChanged(
                    `${project.trim()} is ${PHASES[phase].toLowerCase()} from ${phaseFrom}.`,
                  );
              });
            }}
          >
            <WorkItemField
              label="Project"
              value={project}
              onChange={setProject}
              kinds={["project"]}
              required
            />
            <label className="fw-medium">
              Phase
              <select
                value={phase}
                onChange={(event) => {
                  setPhaseValue(event.currentTarget.value as Phase);
                }}
                className="form-select mt-1"
              >
                {Object.entries(PHASES).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <label className="fw-medium">
              Phase from
              <input
                type="date"
                required
                value={phaseFrom}
                onChange={(event) => {
                  setPhaseFrom(event.currentTarget.value);
                }}
                className="form-control mt-1"
              />
            </label>
            <button type="submit" className="btn" disabled={busy || !project.trim() || !phaseFrom}>
              Set phase
            </button>
          </form>
        </>
      )}
    </section>
  );
}

/** CapEx/OpEx classification: engineering proposes, finance approves. */
export function ClassificationsPage() {
  const { session } = useAuth();
  const user = session.status === "signed_in" ? session.user : null;
  const permissions = user?.permissions ?? [];
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);

  function changed(text: string) {
    setMessage(text);
    setVersion((value) => value + 1);
  }

  const section: Section = {
    csrf: user?.csrf_token ?? "",
    version,
    user,
    canApprove: permissions.includes("classifications:approve"),
    canKeep: permissions.includes("capitalization:manage"),
    onChanged: changed,
  };
  return (
    <div className="stack-3">
      <PageHeader
        title="CapEx/OpEx"
        subtitle="Whether approved time is CapEx or OpEx: engineering proposes, finance approves."
      />
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
      <QueueSection {...section} />
      <ProposeSection {...section} />
      <AppliesSection />
      <ApprovedSection {...section} />
      <PoliciesSection {...section} />
    </div>
  );
}
