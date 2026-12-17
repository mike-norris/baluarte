import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router";

import { ApiError } from "../api/client";
import {
  MAX_JUSTIFICATION,
  MIN_JUSTIFICATION,
  reassessException,
  type PolicyException,
} from "../api/exceptions";
import { useAuth } from "../auth/context";
import type { CurrentUser } from "../auth/session";
import { CAN_REQUEST, endOfUtcDay, expiryRange, hasPermission } from "./format";
import { requestProblems } from "./RequestException";

/** Whether this user may ask for this exception to be reassessed now. */
export function canReassess(exception: PolicyException, user: CurrentUser): boolean {
  return (
    hasPermission(user, CAN_REQUEST) &&
    exception.state === "approved" &&
    exception.reassessment?.state !== "requested"
  );
}

/**
 * Ask for an approved exception to be reassessed: a new request with its own justification and
 * expiry, citing this one, that someone other than the requester must approve. Nothing is
 * extended in place; this one stays in force until the reassessment is approved or it expires.
 */
export function ReassessCard({
  exception,
  user,
  startOpen = false,
}: {
  exception: PolicyException;
  user: CurrentUser;
  /** Open the form straight away, as when arriving from an expiry reminder. */
  startOpen?: boolean;
}) {
  const { refresh } = useAuth();
  const [open, setOpen] = useState(startOpen);
  const [problems, setProblems] = useState<string[]>([]);
  const [sending, setSending] = useState(false);
  const [created, setCreated] = useState<PolicyException | null>(null);
  const alert = useRef<HTMLDivElement>(null);
  const range = expiryRange();

  useEffect(() => {
    if (problems.length > 0) alert.current?.focus();
  }, [problems]);

  if (!created && !canReassess(exception, user)) return null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const justification = String(data.get("justification") ?? "");
    const expiry = String(data.get("expiry") ?? "");
    const found = requestProblems(justification, expiry);
    setProblems(found);
    if (found.length > 0) return;
    setSending(true);
    try {
      setCreated(
        await reassessException(
          exception.id,
          { justification: justification.trim(), expires_at: endOfUtcDay(expiry) },
          user.csrf_token,
        ),
      );
    } catch (error) {
      const apiError =
        error instanceof ApiError ? error : new ApiError(0, "The response could not be read.");
      setProblems([apiError.message]);
      if (apiError.status === 401) void refresh();
    } finally {
      setSending(false);
    }
  }

  return (
    <section aria-labelledby="reassess" className="card mb-3">
      <div className="card-header d-block">
        <h2 id="reassess" className="card-title">
          Reassess
        </h2>
        <p className="text-secondary small mb-0 mt-1">
          To keep this exception past its expiry, ask for it to be reassessed. That is a new request
          with its own justification and expiry, which someone else must approve. This one stays in
          force until then; nothing is extended on its own.
        </p>
      </div>
      <div className="card-body">
        {created ? (
          <p role="status" className="mb-0">
            {"Reassessment requested as "}
            <Link to={`/exceptions/${String(created.id)}`}>
              {`exception ${String(created.id)}`}
            </Link>
            . Someone other than you must approve it.
          </p>
        ) : !open ? (
          <button
            type="button"
            className="btn"
            onClick={() => {
              setOpen(true);
            }}
          >
            Ask for reassessment…
          </button>
        ) : (
          <form
            onSubmit={(event) => void submit(event)}
            aria-label="Ask for reassessment"
            noValidate
          >
            {problems.length > 0 && (
              <div ref={alert} role="alert" tabIndex={-1} className="alert alert-danger text-body">
                <ul className="mb-0">
                  {problems.map((problem) => (
                    <li key={problem}>{problem}</li>
                  ))}
                </ul>
              </div>
            )}
            <label className="form-label w-100 mb-3">
              Justification
              <textarea
                name="justification"
                rows={4}
                maxLength={MAX_JUSTIFICATION}
                defaultValue={exception.justification}
                className="form-control mt-1"
              />
              <span className="form-hint">
                {`Why it is still needed, and what will fix it. ${String(MIN_JUSTIFICATION)} to ${String(MAX_JUSTIFICATION)} characters.`}
              </span>
            </label>
            <label className="form-label mb-3">
              New expiry (UTC)
              <input
                name="expiry"
                type="date"
                min={range.min}
                max={range.max}
                className="form-control mt-1 w-auto"
              />
            </label>
            <div className="btn-list">
              <button type="submit" disabled={sending} className="btn btn-primary">
                {sending ? "Sending…" : "Request reassessment"}
              </button>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setOpen(false);
                  setProblems([]);
                }}
              >
                Cancel
              </button>
            </div>
          </form>
        )}
      </div>
    </section>
  );
}
