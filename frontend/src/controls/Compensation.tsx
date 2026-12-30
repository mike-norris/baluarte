/**
 * Compensating controls (M32.3): one of the organization's own controls covering a baseline rule
 * the provider cannot report. While the control is met with no overdue review, the rule's
 * unsupported results count as compensated instead of unknown.
 */

import { useId, useState, type FormEvent } from "react";
import { Link } from "react-router";

import type { ControlRule } from "../api/controls";
import {
  compensate,
  endCompensation,
  listOwnControls,
  MAX_COMPENSATING_JUSTIFICATION,
  MIN_COMPENSATING_JUSTIFICATION,
  ownControlPath,
  type CompensatingLink,
} from "../api/ownControls";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { canWritePolicies } from "../policies/format";
import { formatTime } from "../time";
import { Badge } from "../ui/Badge";
import { CapabilityGate } from "../ui/CapabilityGate";
import { Dialog } from "../ui/Dialog";
import { firstReason, SubmitButton } from "../ui/FormParts";
import { Loading } from "../ui/Loading";
import { changePerson } from "./format";

function policyOf(rule: ControlRule): string {
  return typeof rule.policy === "string" ? rule.policy : rule.policy.name;
}

/** Which own control compensates for the rule, and whether it covers it now. */
export function CompensationNote({ rule }: { rule: ControlRule }) {
  const found = rule.compensation;
  if (!found) return null;
  return (
    <span className="d-block small">
      {"Compensated by "}
      <Link to={ownControlPath(found.own_control_id)}>{`${found.key} ${found.name}`.trim()}</Link>
      {found.covered ? (
        ` (${String(rule.counts.compensated ?? 0)} results)`
      ) : (
        <span className="text-secondary">{`, which does not cover it now: ${found.reason ?? "unknown"}`}</span>
      )}
    </span>
  );
}

function CompensateDialog({
  rule,
  onClose,
  onDone,
}: {
  rule: ControlRule;
  onClose: () => void;
  onDone: () => void;
}) {
  const id = useId();
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const choices = useLoad("own-controls:compensating", (signal) => listOwnControls(signal));
  const [controlId, setControlId] = useState("");
  const [justification, setJustification] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const policy = policyOf(rule);
  const reason = firstReason([
    [controlId === "", "Choose a control."],
    [
      justification.trim().length < MIN_COMPENSATING_JUSTIFICATION,
      `Explain how it covers the rule in at least ${String(MIN_COMPENSATING_JUSTIFICATION)} characters.`,
    ],
  ]);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (reason) return;
    setBusy(true);
    setError(null);
    try {
      await compensate(
        Number(controlId),
        { policy_name: policy, rule_id: rule.rule_id, justification: justification.trim() },
        csrf,
      );
      onDone();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  const controls = choices.data?.controls.filter((c) => !c.version.retired) ?? [];

  function controlField() {
    if (choices.error) {
      return (
        <p role="alert" className="text-danger">
          {choices.error.message}
        </p>
      );
    }
    if (!choices.data) return <Loading label="Loading your controls…" />;
    if (controls.length === 0) {
      return (
        <p className="text-secondary">
          You have no controls yet. <Link to="/own-controls">Add one</Link> first.
        </p>
      );
    }
    return (
      <div className="mb-3">
        <label htmlFor={`${id}-control`} className="form-label">
          Control
        </label>
        <select
          id={`${id}-control`}
          className="form-select"
          value={controlId}
          onChange={(event) => {
            setControlId(event.target.value);
          }}
        >
          <option value="">Choose…</option>
          {controls.map((c) => (
            <option key={c.id} value={String(c.id)}>
              {`${c.key} ${c.version.name}`}
            </option>
          ))}
        </select>
      </div>
    );
  }

  return (
    <Dialog open title="Add a compensating control" onClose={onClose}>
      <form onSubmit={(event) => void send(event)} noValidate>
        <p className="text-secondary">
          {`${policy} / ${rule.rule_id} has results the provider cannot report. Choose one of your own controls that covers it instead. While that control is met and its reviews are up to date, those results count as compensated rather than unknown.`}
        </p>
        {controlField()}
        <div className="mb-3">
          <label htmlFor={`${id}-why`} className="form-label">
            How it covers the rule
          </label>
          <textarea
            id={`${id}-why`}
            className="form-control"
            rows={3}
            maxLength={MAX_COMPENSATING_JUSTIFICATION}
            value={justification}
            onChange={(event) => {
              setJustification(event.target.value);
            }}
          />
        </div>
        <SubmitButton busy={busy} reason={reason}>
          Add compensating control
        </SubmitButton>
        {error && (
          <p role="alert" className="text-danger mt-3 mb-0">
            {error}
          </p>
        )}
      </form>
    </Dialog>
  );
}

/** Offers a compensating control for a rule with unsupported results and none yet. */
export function CompensateButton({ rule, onDone }: { rule: ControlRule; onDone: () => void }) {
  const [open, setOpen] = useState(false);
  if (rule.compensation || (rule.counts.unsupported ?? 0) === 0) return null;
  return (
    <CapabilityGate capability="write" permission="policy:write" fallback={<></>}>
      <button
        type="button"
        className="btn btn-sm mt-1"
        onClick={() => {
          setOpen(true);
        }}
      >
        Add compensating control
      </button>
      {open && (
        <CompensateDialog
          rule={rule}
          onClose={() => {
            setOpen(false);
          }}
          onDone={() => {
            setOpen(false);
            onDone();
          }}
        />
      )}
    </CapabilityGate>
  );
}

/** The baseline rules an own control compensates for, with a way to end each open link. */
export function CompensatesCard({
  links,
  onChange,
}: {
  links: CompensatingLink[];
  onChange: () => void;
}) {
  const { session } = useAuth();
  const user = session.status === "signed_in" ? session.user : null;
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (links.length === 0) return null;

  async function end(link: CompensatingLink) {
    if (!user) return;
    setBusy(link.id);
    setError(null);
    try {
      await endCompensation(link.id, user.csrf_token);
      onChange();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Something went wrong.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="card mb-3">
      <div className="card-body">
        <h2 className="card-title">Compensates for</h2>
        <p className="text-secondary">
          While this control is met and its reviews are up to date, these rules&apos; unsupported
          results count as compensated.
        </p>
        <ul className="list-unstyled mb-0 stack-3">
          {links.map((link) => (
            <li key={link.id}>
              <span className="fw-medium">{`${link.policy_name} / ${link.rule_id}`}</span>{" "}
              {link.ended_at && <Badge tone="secondary">Ended</Badge>}
              <span className="d-block small text-secondary">
                {`Linked by ${changePerson(link.created_by)} on ${formatTime(link.created_at)}`}
                {link.ended_at && link.ended_by
                  ? `; ended by ${changePerson(link.ended_by)} on ${formatTime(link.ended_at)}`
                  : ""}
                .
              </span>
              <span className="d-block small text-prewrap">{link.justification}</span>
              {!link.ended_at && canWritePolicies(user) && (
                <CapabilityGate capability="write" fallback={<></>}>
                  <button
                    type="button"
                    className="btn btn-sm mt-1"
                    disabled={busy !== null}
                    onClick={() => void end(link)}
                  >
                    End link
                  </button>
                </CapabilityGate>
              )}
            </li>
          ))}
        </ul>
        {error && (
          <p role="alert" className="text-danger mt-3 mb-0">
            {error}
          </p>
        )}
      </div>
    </div>
  );
}
