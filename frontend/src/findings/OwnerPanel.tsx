import { useState, type FormEvent } from "react";

import type { FindingDetail } from "../api/evaluations";
import {
  changeAssignment,
  getAssignments,
  getOwnerCandidates,
  type AssignmentChange,
} from "../api/findingOwners";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAsOf } from "../asof/context";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { formatTime } from "../time";
import { Badge } from "../ui/Badge";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const MAX_REASON = 2000;

type Shown = Pick<FindingDetail, "owner" | "due_on" | "due_source" | "overdue" | "can_assign">;

function ChangeForm({
  finding,
  shown,
  csrf,
  onChanged,
}: {
  finding: FindingDetail;
  shown: Shown;
  csrf: string;
  onChanged: (updated: FindingDetail) => void;
}) {
  const candidates = useLoad("finding-owners", getOwnerCandidates);
  const [owner, setOwner] = useState(shown.owner ? String(shown.owner.id) : "");
  const [due, setDue] = useState(shown.due_on ?? "");
  const [reason, setReason] = useState("");
  const [problems, setProblems] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const change: AssignmentChange = { reason: reason.trim() };
    const ownerId = owner ? Number(owner) : null;
    if (ownerId !== (shown.owner?.id ?? null)) change.owner_user_id = ownerId;
    if (due && due !== shown.due_on) change.due_on = due;
    const found: string[] = [];
    if (!("owner_user_id" in change) && !("due_on" in change)) {
      found.push("Choose a different owner or deadline.");
    }
    if (!change.reason) found.push("Give a reason for the change.");
    setProblems(found);
    if (found.length > 0) return;
    setSaving(true);
    try {
      onChanged(await changeAssignment(finding.id, change, csrf));
      setReason("");
    } catch (error) {
      setProblems([error instanceof Error ? error.message : String(error), ...errorReasons(error)]);
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={(event) => void submit(event)}
      aria-label="Change owner or deadline"
      noValidate
      className="stack-2 mt-3"
    >
      {problems.length > 0 && (
        <div role="alert" className="alert alert-danger text-body">
          {problems.map((problem) => (
            <p key={problem} className="mb-0">
              {problem}
            </p>
          ))}
        </div>
      )}
      <label className="d-block fw-medium">
        Owner
        <select
          value={owner}
          onChange={(event) => {
            setOwner(event.currentTarget.value);
          }}
          className="form-select mt-1"
        >
          <option value="">No owner</option>
          {shown.owner &&
            !candidates.data?.some((candidate) => candidate.id === shown.owner?.id) && (
              <option value={String(shown.owner.id)}>{shown.owner.name}</option>
            )}
          {(candidates.data ?? []).map((candidate) => (
            <option key={candidate.id} value={String(candidate.id)}>
              {candidate.name}
            </option>
          ))}
        </select>
      </label>
      <label className="d-block fw-medium">
        Deadline
        <input
          type="date"
          value={due}
          onChange={(event) => {
            setDue(event.currentTarget.value);
          }}
          className="form-control mt-1"
        />
      </label>
      <label className="d-block fw-medium">
        Reason
        <textarea
          value={reason}
          maxLength={MAX_REASON}
          rows={2}
          onChange={(event) => {
            setReason(event.currentTarget.value);
          }}
          className="form-control mt-1"
        />
      </label>
      <button type="submit" disabled={saving} className="btn btn-primary">
        <Icon icon={ACTION_ICONS.save} size="md" inButton />
        {saving ? "Saving…" : "Save owner and deadline"}
      </button>
    </form>
  );
}

function AssignmentHistory({ findingId, version }: { findingId: number; version: number }) {
  const loaded = useLoad(`finding-assignments:${String(findingId)}#${String(version)}`, (signal) =>
    getAssignments(findingId, signal),
  );
  if (loaded.error) return <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  const items = loaded.data ?? [];
  if (items.length === 0) return null;
  return (
    <details className="mt-3">
      <summary>{`Changes (${String(items.length)})`}</summary>
      <ul className="list-unstyled stack-2 mt-2 mb-0">
        {items.map((item) => (
          <li key={item.id} className="small">
            <span className="d-block">
              {`${formatTime(item.changed_at)}, ${item.changed_by.name}`}
            </span>
            {item.owner?.id !== item.previous_owner?.id && (
              <span className="d-block">
                {`Owner: ${item.previous_owner?.name ?? "none"} → ${item.owner?.name ?? "none"}`}
              </span>
            )}
            {item.due_on !== item.previous_due_on && (
              <span className="d-block">
                {`Deadline: ${item.previous_due_on ?? "none"} → ${item.due_on ?? "none"}`}
              </span>
            )}
            <span className="d-block text-secondary">{item.reason}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Who owns the finding and by when it should be fixed, and changing either with a reason. */
export function OwnerPanel({ finding }: { finding: FindingDetail }) {
  const { session } = useAuth();
  const asOf = useAsOf();
  const [shown, setShown] = useState<Shown>(finding);
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const csrf = session.status === "signed_in" ? session.user.csrf_token : null;

  if (asOf) return null;
  const open = finding.state !== "resolved";
  return (
    <section aria-labelledby="owner-title" className="card card-body mb-3">
      <h2 id="owner-title" className="card-title">
        Owner and deadline
      </h2>
      <dl className="mb-0">
        <dt>Owner</dt>
        <dd>{shown.owner?.name ?? "No owner"}</dd>
        <dt>Deadline</dt>
        <dd>
          {shown.due_on ? (
            <>
              {shown.due_on}
              {shown.due_source === "default" && (
                <span className="text-secondary"> (the default for its severity)</span>
              )}
              {open && shown.overdue && (
                <span className="ms-1">
                  <Badge tone="danger">Overdue</Badge>
                </span>
              )}
            </>
          ) : (
            "None"
          )}
        </dd>
      </dl>
      {open && shown.can_assign && csrf && (
        <ChangeForm
          key={String(version)}
          finding={finding}
          shown={shown}
          csrf={csrf}
          onChanged={(updated) => {
            setShown(updated);
            setVersion((current) => current + 1);
            setMessage("Owner and deadline saved.");
          }}
        />
      )}
      {open && !shown.can_assign && (
        <p className="small text-secondary mt-2 mb-0">
          The owner, an administrator or a manager of the project&apos;s groups may change these.
        </p>
      )}
      <p role="status" className="text-success-emphasis mb-0">
        {message ?? ""}
      </p>
      <AssignmentHistory findingId={finding.id} version={version} />
    </section>
  );
}
