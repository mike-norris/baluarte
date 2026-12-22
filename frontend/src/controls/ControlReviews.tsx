import { useId, useState, type FormEvent } from "react";

import {
  getReviewSchedule,
  outcomeLabels,
  periodStateLabels,
  periodText,
  reviewControl,
  unitLabels,
  type ControlReview,
  type Outcome,
  type PeriodState,
  type ReviewPeriod,
  type ReviewSchedule,
} from "../api/controlReviews";
import { listEvidenceItems, type EvidenceItem } from "../api/evidenceItems";
import { accountableName } from "../api/ownControls";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { formatTime } from "../time";
import { Badge, type Tone } from "../ui/Badge";
import { Dialog } from "../ui/Dialog";
import { SubmitButton, firstReason } from "../ui/FormParts";
import { Loading } from "../ui/Loading";
import { Notice } from "../ui/Notice";
import { ControlSection } from "./ControlSection";

const MAX_NOTE = 2000;

const periodTones: Record<PeriodState, Tone> = {
  reviewed: "success",
  overdue: "danger",
  due: "warning",
  upcoming: "secondary",
};

function reviewLine(review: ControlReview): string {
  const by = accountableName(review.reviewed_by);
  const late = review.late ? ", late" : "";
  return `${outcomeLabels[review.outcome]}: ${by}, ${formatTime(review.reviewed_at)}${late}, for ${periodText({ start: review.period_start, end: review.period_end })}`;
}

/** Who reviews the control and how often, or why it is not reviewed. */
function scheduleText(schedule: ReviewSchedule): string {
  if (!schedule.reviewed) {
    return "Not reviewed on a schedule: it is retired, not applicable, or has no frequency.";
  }
  if (!schedule.accountable) {
    return `${unitLabels[schedule.reviewed]}, but no one is accountable for it yet, so there is no one to ask. Change the control to choose someone.`;
  }
  return `${unitLabels[schedule.reviewed]}, by ${accountableName(schedule.accountable)}.`;
}

/**
 * An own control's reviews: who reviews it and how often, its periods with what is due or missed,
 * and every review. The accountable person reviews it from here.
 */
export function ControlReviews({
  controlId,
  controlKey,
}: {
  controlId: number;
  controlKey: string;
}) {
  const loaded = useLoad(`control-reviews:${String(controlId)}`, (signal) =>
    getReviewSchedule(controlId, signal),
  );
  const { session } = useAuth();
  const canReadEvidence =
    session.status === "signed_in" && session.user.permissions.includes("evidence:read");
  const evidence = useLoad(`control-review-evidence:${controlKey}`, (signal) =>
    canReadEvidence ? listEvidenceItems({ ownControl: controlKey }, signal) : Promise.resolve(null),
  );
  const titles = new Map((evidence.data?.items ?? []).map((item) => [item.id, item.title]));
  const [fresh, setFresh] = useState<ReviewSchedule | null>(null);
  const [reviewing, setReviewing] = useState(false);
  const schedule = fresh ?? loaded.data;

  let body;
  if (loaded.error) body = <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  else if (!schedule) body = <Loading label="Loading reviews…" />;
  else {
    const open = schedule.periods.filter((p) => p.state === "overdue" || p.state === "due");
    body = (
      <>
        <p className="mb-2">{scheduleText(schedule)}</p>
        {schedule.problem && (
          <Notice tone="danger" title="The owner reports a problem">
            {`${schedule.problem.note ?? ""} (${reviewLine(schedule.problem)})`}
          </Notice>
        )}
        {schedule.overdue > 0 && (
          <Notice tone="warning">
            {schedule.overdue === 1
              ? "One review was missed. Do it as soon as you can; later due dates stay as they are."
              : `${String(schedule.overdue)} reviews were missed. Do them as soon as you can; later due dates stay as they are.`}
          </Notice>
        )}
        {schedule.can_review && open.length > 0 && (
          <button
            type="button"
            className="btn btn-primary mb-3"
            onClick={() => {
              setReviewing(true);
            }}
          >
            Review this control
          </button>
        )}
        {schedule.periods.length > 0 && (
          <ul className="list-unstyled mb-3">
            {schedule.periods.map((period) => (
              <li key={period.start} className="d-flex flex-wrap gap-2 align-items-center mb-1">
                <span>{periodText(period)}</span>
                <Badge tone={periodTones[period.state]}>{periodStateLabels[period.state]}</Badge>
                {period.assessment_ids.length > 0 && (
                  <span className="small text-secondary">by an approved assessment</span>
                )}
              </li>
            ))}
          </ul>
        )}
        {schedule.reviews.length > 0 ? (
          <>
            <h3 className="h4">Reviews</h3>
            <ul className="list-unstyled mb-0">
              {schedule.reviews.map((review) => (
                <li key={review.id} className="mb-2">
                  <span className="fw-medium">{reviewLine(review)}</span>
                  {review.note && <span className="d-block">{review.note}</span>}
                  {review.evidence_item_ids.length > 0 && (
                    <span className="d-block small text-secondary">
                      {`Evidence: ${review.evidence_item_ids
                        .map((item) => titles.get(item) ?? `item ${String(item)}`)
                        .join(", ")}`}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </>
        ) : (
          <p className="text-secondary mb-0">No reviews yet.</p>
        )}
        {reviewing && (
          <ReviewForm
            controlId={controlId}
            controlKey={controlKey}
            evidence={evidence.data?.items ?? []}
            periods={open}
            onClose={() => {
              setReviewing(false);
            }}
            onDone={(updated) => {
              setFresh(updated);
              setReviewing(false);
            }}
          />
        )}
      </>
    );
  }
  return (
    <ControlSection title="Control reviews" add={null}>
      {body}
    </ControlSection>
  );
}

/** Review one open period: whether the control works, a note, and evidence it already has. */
export function ReviewForm({
  controlId,
  controlKey,
  evidence,
  periods,
  onClose,
  onDone,
}: {
  controlId: number;
  controlKey: string;
  /** The control's evidence items; submitted and accepted ones can be cited. */
  evidence: EvidenceItem[];
  /** Periods to review, oldest first. */
  periods: ReviewPeriod[];
  onClose: () => void;
  onDone: (schedule: ReviewSchedule) => void;
}) {
  const id = useId();
  const { session } = useAuth();
  const csrf = session.status === "signed_in" ? session.user.csrf_token : "";
  const [period, setPeriod] = useState(periods[0]?.start ?? "");
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [note, setNote] = useState("");
  const [items, setItems] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const usable = evidence.filter((item) => item.state === "submitted" || item.state === "accepted");
  const reason = firstReason([
    [!period, "Choose the period you are reviewing."],
    [outcome === null, "Say whether the control works."],
    [outcome === "does_not_work" && !note.trim(), "Say what does not work."],
  ]);

  async function send(event: FormEvent) {
    event.preventDefault();
    if (reason || outcome === null) return;
    setBusy(true);
    setError(null);
    try {
      onDone(
        await reviewControl(
          controlId,
          { period_start: period, outcome, note: note.trim() || null, evidence_item_ids: items },
          csrf,
        ),
      );
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Something went wrong.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open title={`Review ${controlKey}`} onClose={onClose}>
      <form onSubmit={(event) => void send(event)} noValidate>
        <div className="mb-3">
          <label htmlFor={`${id}-period`} className="form-label">
            Period
          </label>
          <select
            id={`${id}-period`}
            className="form-select"
            value={period}
            onChange={(event) => {
              setPeriod(event.target.value);
            }}
          >
            {periods.map((p) => (
              <option key={p.start} value={p.start}>
                {`${periodText(p)}${p.state === "overdue" ? " (overdue)" : ""}`}
              </option>
            ))}
          </select>
        </div>
        <fieldset className="mb-3">
          <legend className="form-label">Does the control work?</legend>
          {(["works", "does_not_work"] as const).map((value) => (
            <label key={value} className="form-check">
              <input
                type="radio"
                className="form-check-input"
                name={`${id}-outcome`}
                checked={outcome === value}
                onChange={() => {
                  setOutcome(value);
                }}
              />
              <span className="form-check-label">
                {value === "works" ? "Yes, it works" : "No, it does not work"}
              </span>
            </label>
          ))}
        </fieldset>
        <div className="mb-3">
          <label htmlFor={`${id}-note`} className="form-label">
            {outcome === "does_not_work" ? "What does not work" : "Note (optional)"}
          </label>
          <textarea
            id={`${id}-note`}
            className="form-control"
            rows={3}
            maxLength={MAX_NOTE}
            value={note}
            onChange={(event) => {
              setNote(event.target.value);
            }}
          />
        </div>
        {usable.length > 0 && (
          <fieldset className="mb-3">
            <legend className="form-label">Evidence (optional)</legend>
            {usable.map((item) => (
              <label key={item.id} className="form-check">
                <input
                  type="checkbox"
                  className="form-check-input"
                  checked={items.includes(item.id)}
                  onChange={(event) => {
                    setItems((before) =>
                      event.target.checked
                        ? [...before, item.id]
                        : before.filter((other) => other !== item.id),
                    );
                  }}
                />
                <span className="form-check-label">{item.title}</span>
              </label>
            ))}
          </fieldset>
        )}
        <SubmitButton busy={busy} reason={reason}>
          Record review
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
