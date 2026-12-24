import { useState } from "react";

import {
  getCheckIn,
  putCheckInLevel,
  type CheckInBody,
  type CheckInInfo,
  type CheckInLevel,
} from "../api/checkIn";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { formatTime } from "../time";
import { asApiError, cardClass, Problems } from "./parts";

const LEVELS: readonly { level: CheckInLevel; title: string; sends: string }[] = [
  {
    level: "limited",
    title: "Limited",
    sends: "The token, the level, Baluarte's version and the host name of Baluarte's address.",
  },
  {
    level: "extended",
    title: "Extended",
    sends:
      "What Limited sends, plus how many repositories are monitored, which git systems are " +
      "connected and which compliance frameworks are chosen.",
  },
];

const OUTCOMES: Record<NonNullable<CheckInInfo["last_outcome"]>, string> = {
  registered: "Registered",
  checked_in: "Checked in",
  reactivated: "Checked in again after a long silence",
  failed: "Failed",
};

function Body({ body, label }: { body: CheckInBody; label: string }) {
  return (
    <pre
      aria-label={label}
      className="small bg-body-tertiary p-2 rounded text-break"
      style={{ whiteSpace: "pre-wrap" }}
    >
      {JSON.stringify(body, null, 2)}
    </pre>
  );
}

function LastAttempt({ info }: { info: CheckInInfo }) {
  if (info.not_sent) {
    return (
      <p className="text-secondary">
        {info.not_sent === "sandbox"
          ? "The sandbox never checks in: its data is fictional."
          : "This deployment runs in development mode, which never checks in."}
      </p>
    );
  }
  return (
    <dl className="row mb-0">
      <dt className="col-sm-4">System license token</dt>
      <dd className="col-sm-8 text-break">
        {info.token ? <code>{info.token}</code> : "Not issued yet"}
      </dd>
      <dt className="col-sm-4">Registered</dt>
      <dd className="col-sm-8">{formatTime(info.registered_at)}</dd>
      <dt className="col-sm-4">Last attempt</dt>
      <dd className="col-sm-8">
        {formatTime(info.last_attempt_at)}
        {info.last_outcome && (
          <>
            {" — "}
            {OUTCOMES[info.last_outcome]}
            {info.last_error && ` (${info.last_error})`}
          </>
        )}
      </dd>
      <dt className="col-sm-4">Last success</dt>
      <dd className="col-sm-8">{formatTime(info.last_success_at)}</dd>
    </dl>
  );
}

function CheckInForm({
  csrf,
  info,
  onSaved,
}: {
  csrf: string;
  info: CheckInInfo;
  onSaved: (info: CheckInInfo) => void;
}) {
  const { refresh } = useAuth();
  const [level, setLevel] = useState<CheckInLevel>(info.level);
  const [problems, setProblems] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  async function choose(next: CheckInLevel) {
    setLevel(next);
    setProblems([]);
    setSaving(true);
    try {
      onSaved(await putCheckInLevel(next, csrf));
    } catch (error) {
      const apiError = asApiError(error);
      setLevel(info.level);
      setProblems([apiError.message]);
      if (apiError.status === 401) void refresh();
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="stack-4">
      <Problems messages={problems} />
      <fieldset disabled={saving}>
        <legend className="fw-medium fs-6">Level</legend>
        {LEVELS.map((option) => (
          <div key={option.level} className="form-check mb-2">
            <input
              id={`check-in-${option.level}`}
              type="radio"
              name="check-in-level"
              className="form-check-input"
              checked={level === option.level}
              onChange={() => void choose(option.level)}
              aria-describedby={`check-in-${option.level}-help`}
            />
            <label htmlFor={`check-in-${option.level}`} className="form-check-label fw-medium">
              {option.title}
            </label>
            <p id={`check-in-${option.level}-help`} className="small text-secondary mb-0">
              {option.sends}
            </p>
          </div>
        ))}
      </fieldset>
      <div>
        <h4 className="h5">What the next check-in sends</h4>
        <Body body={info.next_body} label="The next check-in's body" />
        <p className="small text-secondary">
          {info.not_sent ? "Would be sent" : "Sent"} once a day to{" "}
          <code className="text-break">{info.registry_url}</code>, which also sees the public IP
          address the request comes from.
        </p>
      </div>
      <details>
        <summary>An example of each level</summary>
        {LEVELS.map((option) => (
          <div key={option.level} className="mt-2">
            <p className="fw-medium mb-1">{option.title}</p>
            <Body body={info.examples[option.level]} label={`An example ${option.title} body`} />
          </div>
        ))}
      </details>
      <LastAttempt info={info} />
    </div>
  );
}

/** The instance check-in: the level, what is sent, the token and the last attempt. */
export function CheckInCard({ csrf }: { csrf: string }) {
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const loaded = useLoad(`settings-check-in#${String(version)}`, (signal) => getCheckIn(signal));

  let content;
  if (loaded.error) {
    content = <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  } else if (loaded.data) {
    content = (
      <CheckInForm
        key={String(version)}
        csrf={csrf}
        info={loaded.data}
        onSaved={(saved) => {
          const title = saved.level === "extended" ? "Extended" : "Limited";
          setMessage(`${title} chosen. The next check-in sends the body shown.`);
          setVersion((value) => value + 1);
        }}
      />
    );
  } else {
    content = (
      <p role="status" className="text-secondary">
        Loading the check-in…
      </p>
    );
  }

  return (
    <section aria-labelledby="check-in-title" className={cardClass} data-help="settings-check-in">
      <h3 id="check-in-title" className="card-title">
        Check-in
      </h3>
      <p className="text-secondary">
        Once a day Baluarte tells the project&apos;s registry that this deployment is running. The
        token it receives identifies this deployment and limits nothing; if the registry cannot be
        reached, everything works as before. Choose how much the check-in says. Changes are recorded
        in the audit log.
      </p>
      {content}
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
    </section>
  );
}
