import { useId, useState } from "react";
import { Link, useParams } from "react-router";

import {
  accountableName,
  decideOwnControl,
  fieldsOf,
  frequencyLabels,
  getOwnControl,
  versionStateLabels,
  type OwnControlVersion,
} from "../api/ownControls";
import { useKeptLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { changePerson, decidedBy, frameworkText, ruleTypeLabel } from "../controls/format";
import { CompensateButton, CompensatesCard, CompensationNote } from "../controls/Compensation";
import { ControlReviews } from "../controls/ControlReviews";
import { OwnControlAssessments } from "../controls/OwnControlAssessments";
import { OwnControlEvidence } from "../controls/OwnControlEvidence";
import { OwnControlForm } from "../controls/OwnControlForm";
import { StatusBadge } from "../controls/StatusBadge";
import { canWritePolicies } from "../policies/format";
import { formatTime } from "../time";
import { Badge } from "../ui/Badge";
import { CapabilityGate } from "../ui/CapabilityGate";
import { Icon } from "../ui/Icon";
import { ACTION_ICONS } from "../ui/icons";
import { KeyValue } from "../ui/KeyValue";
import { Loading } from "../ui/Loading";
import { PageHeader } from "../ui/PageHeader";

function Facts({ version }: { version: OwnControlVersion }) {
  return (
    <KeyValue
      items={[
        { term: "Accountable person", value: accountableName(version.accountable) },
        { term: "Owner's title or team", value: version.owner ?? "Not set" },
        {
          term: "Checked",
          value: version.frequency ? frequencyLabels[version.frequency] : "Not set",
        },
        { term: "Decided by", value: decidedBy(version) },
        { term: "Framework controls", value: frameworkText(version) || "None" },
        ...(version.evidence_ref
          ? [{ term: "Where the evidence is", value: version.evidence_ref }]
          : []),
        ...(version.review_by ? [{ term: "Review by", value: version.review_by }] : []),
      ]}
    />
  );
}

/** A version waiting for review, decided by someone other than its proposer. */
function Pending({ version, onDecided }: { version: OwnControlVersion; onDecided: () => void }) {
  const { session } = useAuth();
  const user = session.status === "signed_in" ? session.user : null;
  const id = useId();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const own = version.proposed_by.user_id === user?.user_id && user.development_mode !== true;

  async function decide(decision: "approve" | "reject") {
    if (!user) return;
    if (decision === "reject" && !note.trim()) {
      setFailure("Explain why in the note before rejecting.");
      return;
    }
    setBusy(true);
    setFailure(null);
    try {
      await decideOwnControl(version.id, decision, note.trim() || null, user.csrf_token);
      onDecided();
    } catch (error) {
      setFailure(error instanceof Error ? error.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="card mb-3 border-info">
      <div className="card-body stack-3">
        <h2 className="card-title">{`Version ${String(version.version)} is waiting for review`}</h2>
        <p className="text-secondary mb-0">
          {`Proposed by ${changePerson(version.proposed_by)} on ${formatTime(version.proposed_at)}. It counts once someone else approves it.`}
        </p>
        <Facts version={version} />
        {version.justification && <p className="text-prewrap mb-0">{version.justification}</p>}
        {canWritePolicies(user) &&
          (own ? (
            <p className="text-secondary mb-0">
              You proposed this change, so someone else must approve or reject it.
            </p>
          ) : (
            <CapabilityGate capability="decide">
              <label htmlFor={`${id}-note`} className="form-label">
                Note (required to reject)
              </label>
              <textarea
                id={`${id}-note`}
                className="form-control mb-2"
                rows={2}
                maxLength={2000}
                value={note}
                onChange={(event) => {
                  setNote(event.target.value);
                }}
              />
              <div className="btn-list">
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={() => void decide("approve")}
                >
                  <Icon icon={ACTION_ICONS.approve} size="md" inButton />
                  Approve
                </button>
                <button
                  type="button"
                  className="btn"
                  disabled={busy}
                  onClick={() => void decide("reject")}
                >
                  <Icon icon={ACTION_ICONS.reject} size="md" inButton />
                  Reject
                </button>
              </div>
            </CapabilityGate>
          ))}
        {failure && (
          <p role="alert" className="text-danger mb-0">
            {failure}
          </p>
        )}
      </div>
    </div>
  );
}

export function OwnControlPage() {
  const params = useParams();
  const controlId = Number(params.controlId);
  const [version, setVersion] = useState(0);
  const [editing, setEditing] = useState(false);
  const loaded = useKeptLoad(`own-control:${String(controlId)}`, version, (signal) =>
    getOwnControl(controlId, signal),
  );
  if (loaded.error) return <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  if (!loaded.data) return <Loading label="Loading the control…" />;
  const control = loaded.data;
  const reload = () => {
    setVersion((n) => n + 1);
  };

  return (
    <section aria-labelledby="page-title">
      <PageHeader
        pretitle={<Link to="/own-controls">Our controls</Link>}
        title={`${control.key} ${control.version.name}`}
        status={<StatusBadge status={control.status} />}
        actions={
          control.pending ? undefined : (
            <CapabilityGate capability="write" permission="policy:write" fallback={<></>}>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setEditing(true);
                }}
              >
                <Icon icon={ACTION_ICONS.edit} size="md" inButton />
                Change
              </button>
            </CapabilityGate>
          )
        }
      />
      {control.pending && <Pending version={control.pending} onDecided={reload} />}
      <div className="card mb-3">
        <div className="card-body stack-3">
          {control.version.retired && <Badge tone="secondary">Retired</Badge>}
          {control.version.description && (
            <p className="text-prewrap mb-0">{control.version.description}</p>
          )}
          <Facts version={control.version} />
        </div>
      </div>
      {control.rules.length > 0 && (
        <div className="card mb-3">
          <div className="card-body">
            <h2 className="card-title">Results of its rules</h2>
            <ul className="list-unstyled mb-0">
              {control.rules.map((rule) => (
                <li key={`${rule.policy.name}:${rule.rule_id}`} className="mb-2">
                  {`${ruleTypeLabel(rule.rule_type)} in ${rule.policy.name}: ${String(rule.counts.pass)} pass, ${String(rule.counts.fail)} fail, ${String(rule.counts.unknown)} unknown`}
                  {rule.counts.compensated
                    ? `, ${String(rule.counts.compensated)} compensated`
                    : ""}
                  <CompensationNote rule={rule} />
                  <CompensateButton rule={rule} onDone={reload} />
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
      <CompensatesCard links={control.compensates ?? []} onChange={reload} />
      <ControlReviews controlId={control.id} controlKey={control.key} />
      <OwnControlEvidence id={control.key} version={control.version} />
      <OwnControlAssessments id={control.key} retired={control.version.retired} />
      <div className="card">
        <div className="card-body">
          <h2 className="card-title">Versions</h2>
          <ol reversed className="mb-0">
            {control.versions.map((item) => (
              <li key={item.id} className="mb-2">
                <span className="fw-medium">{`Version ${String(item.version)}: ${item.name}`}</span>{" "}
                <Badge tone="secondary">{versionStateLabels[item.state]}</Badge>
                <span className="d-block small text-secondary">
                  {`${decidedBy(item)}. Proposed by ${changePerson(item.proposed_by)} on ${formatTime(item.proposed_at)}`}
                  {item.decided_by && item.decided_by.actor !== item.proposed_by.actor
                    ? `; decided by ${changePerson(item.decided_by)}`
                    : ""}
                  .
                </span>
                {item.justification && (
                  <span className="d-block small text-prewrap">{item.justification}</span>
                )}
              </li>
            ))}
          </ol>
        </div>
      </div>
      {editing && (
        <OwnControlForm
          controlId={control.id}
          current={fieldsOf(control.version)}
          accountableName={control.version.accountable?.display_name}
          onClose={() => {
            setEditing(false);
          }}
          onDone={() => {
            setEditing(false);
            reload();
          }}
        />
      )}
    </section>
  );
}
