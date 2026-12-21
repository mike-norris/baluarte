import { useState } from "react";

import { errorReasons } from "../api/send";
import {
  decideTimesheet,
  duration,
  getTimesheet,
  stateLabels,
  submitTimesheet,
  type DecidedAs,
  type SheetDifference,
  type SheetLine,
  type TimesheetView,
} from "../api/timecapture";
import { useLoad } from "../api/useLoad";
import { asApiError, Problems } from "../settings/parts";
import { formatTime } from "../time";
import { Badge } from "../ui/Badge";
import { Loading } from "../ui/Loading";
import { ErrorMessage } from "./ErrorMessage";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const actionLabels = {
  submitted: "Submitted",
  approved: "Approved",
  rejected: "Rejected",
  correction_opened: "Correction opened",
} as const;

const asLabels: Record<DecidedAs, string> = {
  primary: "approver",
  backup: "backup",
  administrator: "administrator",
  self: "person themselves",
};

function describe(line: SheetLine): string {
  const what = line.kind === "imported" ? "Logged in GitLab" : (line.category ?? "");
  const parts = [`${line.work_date}: ${duration(Math.abs(line.minutes))}`, what];
  if (line.minutes < 0) parts[0] = `${line.work_date}: minus ${duration(-line.minutes)}`;
  if (line.leave_type) parts.push(line.leave_type);
  if (line.reference) parts.push(line.reference);
  if (line.description) parts.push(line.description);
  return parts.join(", ");
}

function DifferenceItem({ item }: { item: SheetDifference }) {
  if (item.change === "added" && item.after) return <li>Added: {describe(item.after)}</li>;
  if (item.change === "removed" && item.before) return <li>Removed: {describe(item.before)}</li>;
  return (
    <li>
      Changed: {item.before ? describe(item.before) : ""} → {item.after ? describe(item.after) : ""}
    </li>
  );
}

/** An earlier version's lines as submitted, and what it changed if it was a correction. */
function EarlierVersion({ view, version }: { view: TimesheetView; version: number }) {
  const found = useLoad(
    `timesheet-${String(view.person_id)}-${view.period_start}-v${String(version)}`,
    (signal) => getTimesheet(view.period_start, view.person_id, signal, version),
  );
  if (found.error) return <ErrorMessage error={found.error} retry={found.retry} />;
  if (!found.data) return <Loading label="Loading the version…" rows={2} />;
  const shown = found.data.shown;
  return (
    <div className="stack-1">
      {shown?.digest && (
        <p className="text-secondary small mb-0">
          {`Digest ${shown.digest.slice(0, 12)}…, ${duration(shown.minutes ?? 0)}`}
        </p>
      )}
      <ul className="list-unstyled stack-1 mb-0">
        {found.data.lines.map((line) => (
          <li key={`${line.kind}-${String(line.source_id)}`}>{describe(line)}</li>
        ))}
      </ul>
      {found.data.corrections.length > 0 && (
        <>
          <p className="fw-medium mb-0">What it changed:</p>
          <ul className="stack-1 mb-0">
            {found.data.corrections.map((item, index) => (
              <DifferenceItem key={index} item={item} />
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

/**
 * A timesheet for one period: its state, totals, lines, differences and history, with the
 * actions the viewer may take. ``review`` shows every line, for approvers.
 */
export function TimesheetPanel({
  view,
  csrf,
  review,
  onChanged,
  onBehalf = false,
}: {
  view: TimesheetView;
  csrf: string;
  review: boolean;
  onChanged: (message: string) => void;
  /** Shown to the person's approver or an administrator, who submits it for them. */
  onBehalf?: boolean;
}) {
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState("");
  const [viewing, setViewing] = useState<number | null>(null);
  const current = view.current;
  const earlier = view.versions.filter((item) => item.id !== current?.id && item.state !== "open");
  const rejected = [...view.versions].reverse().find((item) => item.state === "rejected");
  const corrected = current?.corrects_id
    ? view.versions.find((item) => item.id === current.corrects_id)
    : undefined;
  const imported = view.lines.filter((line) => line.kind === "imported");
  const approval = [...view.decisions]
    .reverse()
    .find((item) => item.action === "approved" && item.timesheet_id === current?.id);

  async function act(action: () => Promise<unknown>, message: string) {
    setBusy(true);
    setProblems([]);
    try {
      await action();
      setReason("");
      onChanged(message);
    } catch (error) {
      const apiError = asApiError(error);
      setProblems([apiError.message, ...errorReasons(apiError)]);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack-2">
      <div className="d-flex flex-wrap align-items-center gap-2">
        <h3 className="fw-medium mb-0">Timesheet</h3>
        {current ? (
          <Badge tone={current.state === "approved" ? "success" : "info"}>
            {`${stateLabels[current.state]}, version ${String(current.version)}`}
          </Badge>
        ) : (
          <Badge tone="secondary">Not submitted</Badge>
        )}
        <span className="text-secondary">
          {duration(view.minutes)} recorded
          {view.rounded_minutes !== view.minutes
            ? `, ${duration(view.rounded_minutes)} after rounding`
            : ""}
          , {duration(view.expected_minutes)} expected
        </span>
      </div>
      {current?.state === "approved" && current.decided_at && (
        <p className="mb-0">
          Approved {formatTime(current.decided_at)} by the{" "}
          {current.decided_as ? asLabels[current.decided_as] : "approver"}
          {approval?.changed_by_decider ? ", who also changed entries" : ""}
          {current.decision_reason ? `: ${current.decision_reason}` : ""}.
        </p>
      )}
      {view.changed_by.length > 0 && (
        <p className="text-warning-emphasis mb-0">
          Entries in this period were entered, changed or removed by {view.changed_by.join(", ")}.
        </p>
      )}
      {view.can_decide_as === "self" && (
        <p className="text-secondary mb-0">
          This is your own timesheet. You may decide it; the decision is recorded as your own.
        </p>
      )}
      {current?.state === "open" && rejected && (
        <p className="text-warning-emphasis mb-0">
          Version {String(rejected.version)} was rejected: {rejected.decision_reason}. Fix{" "}
          {onBehalf ? "the" : "your"} entries and submit again.
        </p>
      )}
      {current?.corrects_id && corrected && (
        <p className="mb-0">
          Correction of version {String(corrected.version)}: {current.correction_reason}
        </p>
      )}
      {!review && imported.length > 0 && (
        <p className="text-secondary mb-0">
          Includes {String(imported.length)} time {imported.length === 1 ? "log" : "logs"} from
          GitLab on days your issue time comes from there.
        </p>
      )}
      {review && (
        <ul className="list-unstyled stack-1 mb-0">
          {view.lines.length === 0 ? (
            <li className="text-secondary">No time recorded.</li>
          ) : (
            view.lines.map((line) => (
              <li key={`${line.kind}-${String(line.source_id)}`}>
                {describe(line)}
                {line.rounded_minutes !== line.minutes
                  ? ` (rounded to ${duration(line.rounded_minutes)})`
                  : ""}
              </li>
            ))
          )}
        </ul>
      )}
      {view.differences.length > 0 && (
        <div>
          <p className="fw-medium mb-1">
            {current?.state === "approved"
              ? "Changed since approval, not applied until corrected:"
              : "What this correction changes:"}
          </p>
          <ul className="stack-1">
            {view.differences.map((item, index) => (
              <DifferenceItem key={index} item={item} />
            ))}
          </ul>
        </div>
      )}
      {current?.state === "approved" && view.corrections.length > 0 && (
        <div>
          <p className="fw-medium mb-1">What this correction changed:</p>
          <ul className="stack-1">
            {view.corrections.map((item, index) => (
              <DifferenceItem key={index} item={item} />
            ))}
          </ul>
        </div>
      )}
      <Problems messages={problems} />
      {view.can_submit && (
        <div>
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={() =>
              void act(
                () => submitTimesheet(view.period_start, csrf, onBehalf ? view.person_id : null),
                `The timesheet for ${view.period_start} to ${view.period_end} was submitted.`,
              )
            }
          >
            <Icon icon={ACTION_ICONS.submit} size="md" inButton />
            Submit timesheet
          </button>
        </div>
      )}
      {(view.can_correct || view.can_decide_as) && (
        <div className="d-flex flex-wrap align-items-end gap-2">
          <label className="fw-medium">
            {view.can_correct ? "Why it needs correcting" : "Reason"}
            <input
              value={reason}
              maxLength={2000}
              onChange={(event) => {
                setReason(event.currentTarget.value);
              }}
              className="form-control mt-1"
            />
          </label>
          {view.can_correct && current && (
            <button
              type="button"
              className="btn"
              disabled={busy || !reason.trim()}
              onClick={() =>
                void act(
                  () => decideTimesheet(current.id, "correct", reason, csrf),
                  "A correction was opened; change your entries and submit it.",
                )
              }
            >
              Open a correction
            </button>
          )}
          {view.can_decide_as && current && (
            <>
              <button
                type="button"
                className="btn btn-primary"
                disabled={busy}
                onClick={() =>
                  void act(
                    () => decideTimesheet(current.id, "approve", reason, csrf),
                    `${view.person}'s timesheet was approved.`,
                  )
                }
              >
                <Icon icon={ACTION_ICONS.approve} size="md" inButton />
                Approve
              </button>
              <button
                type="button"
                className="btn"
                disabled={busy || !reason.trim()}
                onClick={() =>
                  void act(
                    () => decideTimesheet(current.id, "reject", reason, csrf),
                    `${view.person}'s timesheet was rejected.`,
                  )
                }
              >
                <Icon icon={ACTION_ICONS.reject} size="md" inButton />
                Reject
              </button>
              {view.can_decide_as === "administrator" && (
                <span className="text-secondary small">
                  You are deciding as an administrator, not their approver; this is audited.
                </span>
              )}
            </>
          )}
        </div>
      )}
      {view.decisions.length > 0 && (
        <details>
          <summary>History</summary>
          <ul className="list-unstyled stack-1 mt-1 text-secondary">
            {view.decisions.map((item, index) => (
              <li key={index}>
                {formatTime(item.decided_at)}: {actionLabels[item.action]} version{" "}
                {String(item.version)} by {item.by.display_name ?? item.by.actor}
                {item.acting_as ? ` as ${item.acting_as}` : ""}
                {item.reason ? `: ${item.reason}` : ""}
              </li>
            ))}
          </ul>
        </details>
      )}
      {earlier.length > 0 && (
        <details>
          <summary>Earlier versions</summary>
          <ul className="list-unstyled stack-2 mt-1">
            {earlier.map((item) => (
              <li key={item.id}>
                <div className="d-flex flex-wrap align-items-center gap-2">
                  <span>
                    {`Version ${String(item.version)}, ${stateLabels[item.state].toLowerCase()}`}
                  </span>
                  <button
                    type="button"
                    className="btn btn-sm"
                    aria-expanded={viewing === item.version}
                    onClick={() => {
                      setViewing(viewing === item.version ? null : item.version);
                    }}
                  >
                    {viewing === item.version ? "Hide" : `View version ${String(item.version)}`}
                  </button>
                </div>
                {viewing === item.version && <EarlierVersion view={view} version={item.version} />}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
