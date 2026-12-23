import { useEffect, useRef, useState } from "react";

import {
  getFixes,
  markDone,
  requestCorrection,
  withdrawCorrection,
  type Fix,
  type Fixes,
} from "../api/gitlabFixes";
import { errorReasons } from "../api/send";
import { duration, durationProblem, parseDuration } from "../api/timecapture";
import { useLoad } from "../api/useLoad";
import { cardClass, Problems } from "../settings/parts";
import { Badge } from "../ui/Badge";
import { SubmitButton } from "../ui/FormParts";
import { WorkItemField } from "../ui/WorkItemField";
import { ErrorMessage } from "./ErrorMessage";

/** Why a label item is listed, by its label source. */
const reasons: Record<string, string> = {
  conflict: "Its labels mean different things to finance.",
  epic_conflict: "Its epic's labels mean different things to finance.",
  epic_unclassified: "Neither it nor its epic has a finance label.",
  epic_unknown: "It has no finance label, and its epic cannot be read.",
  no_epic: "It has no finance label and no epic.",
};

function detail(fix: Fix): string {
  switch (fix.kind) {
    case "missing_time":
      return `${duration(fix.minutes)} short of the schedule, on ${fix.short_days.join(", ")}.`;
    case "correction":
      return `GitLab shows ${duration(fix.shown_minutes ?? 0)}; it should show ${
        fix.minutes === 0 ? "none" : duration(fix.minutes)
      }.`;
    case "label":
      return `${reasons[fix.reason ?? ""] ?? ""} ${duration(fix.minutes)} logged on it${
        fix.labels.length > 0 ? `; labels: ${fix.labels.join(", ")}` : ""
      }.`;
  }
}

function StateBadge({ fix }: { fix: Fix }) {
  if (fix.state === "checking") return <Badge tone="info">Checking</Badge>;
  if (fix.state === "reopened") return <Badge tone="warning">Not confirmed</Badge>;
  return null;
}

function FixItem({
  fix,
  own,
  busy,
  onDone,
  onWithdraw,
}: {
  fix: Fix;
  own: boolean;
  busy: boolean;
  onDone: () => void;
  onWithdraw: () => void;
}) {
  return (
    <li className="rounded border p-2">
      <div className="d-flex flex-wrap align-items-center gap-2">
        <strong>{fix.title}</strong>
        <StateBadge fix={fix} />
      </div>
      <p className="mb-1 text-secondary">{detail(fix)}</p>
      {fix.note && (
        <p className="mb-1">
          {fix.requested_by ? `${fix.requested_by}: ` : ""}
          {fix.note}
        </p>
      )}
      {fix.state === "checking" && (
        <p className="mb-1 small text-secondary">
          Collecting from GitLab again to confirm the change.
        </p>
      )}
      {fix.state === "reopened" && (
        <p className="mb-1 small text-secondary">
          The last collection from GitLab did not show the change yet.
        </p>
      )}
      <div className="d-flex flex-wrap gap-2">
        {fix.url && (
          <a href={fix.url} target="_blank" rel="noreferrer" className="btn btn-sm">
            Open in GitLab ↗
          </a>
        )}
        {own && fix.state !== "checking" && (
          <button
            type="button"
            className="btn btn-sm btn-primary"
            disabled={busy}
            aria-label={`Done in GitLab: ${fix.title}`}
            onClick={onDone}
          >
            Done in GitLab
          </button>
        )}
        {!own && fix.correction_id !== null && (
          <button
            type="button"
            className="btn btn-sm"
            disabled={busy}
            aria-label={`Withdraw: ${fix.title}`}
            onClick={onWithdraw}
          >
            Withdraw
          </button>
        )}
      </div>
    </li>
  );
}

function correctionProblem(
  reference: string,
  day: string,
  lengthProblem: string | null,
  note: string,
): string | null {
  if (!reference.trim()) return "Choose the issue or merge request.";
  if (!day) return "Choose the day.";
  if (lengthProblem) return lengthProblem;
  return note.trim() ? null : "Say why.";
}

function CorrectionForm({
  personId,
  csrf,
  busy,
  run,
}: {
  personId: number;
  csrf: string;
  busy: boolean;
  run: (change: () => Promise<Fixes>, message: string) => Promise<boolean>;
}) {
  const [reference, setReference] = useState("");
  const [day, setDay] = useState("");
  const [length, setLength] = useState("");
  const [remove, setRemove] = useState(false);
  const [note, setNote] = useState("");
  const reason = correctionProblem(reference, day, remove ? null : durationProblem(length), note);
  return (
    <form
      aria-labelledby="correction-title"
      className="rounded border p-3 mt-3 stack-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (reason) return;
        const minutes = remove ? 0 : (parseDuration(length) ?? 0);
        void run(
          () =>
            requestCorrection(
              personId,
              { reference: reference.trim(), work_date: day, minutes, note: note.trim() },
              csrf,
            ),
          "The correction was sent to their Fix in GitLab list.",
        ).then((ok) => {
          if (ok) {
            setReference("");
            setLength("");
            setRemove(false);
            setNote("");
          }
        });
      }}
    >
      <h3 id="correction-title" className="h4 mb-0">
        Ask for a correction in GitLab
      </h3>
      <p className="text-secondary mb-0">
        For days their issue time comes from GitLab: say what GitLab should show on an issue or
        merge request that day. They make the change there.
      </p>
      <div className="d-flex flex-wrap align-items-end gap-2">
        <WorkItemField
          value={reference}
          onChange={setReference}
          kinds={["issue", "merge_request"]}
          label="Issue or merge request"
        />
        <label className="fw-medium">
          Day
          <input
            type="date"
            value={day}
            onChange={(event) => {
              setDay(event.currentTarget.value);
            }}
            className="form-control mt-1"
          />
        </label>
        <label className="fw-medium">
          Should show
          <input
            value={length}
            disabled={remove}
            placeholder="2h"
            onChange={(event) => {
              setLength(event.currentTarget.value);
            }}
            className="form-control mt-1"
            style={{ width: "7rem" }}
          />
        </label>
        <label className="form-check mb-2">
          <input
            type="checkbox"
            className="form-check-input"
            checked={remove}
            onChange={(event) => {
              setRemove(event.currentTarget.checked);
            }}
          />
          <span className="form-check-label">Remove the time</span>
        </label>
      </div>
      <label className="fw-medium d-block">
        Why
        <textarea
          value={note}
          maxLength={1000}
          rows={2}
          onChange={(event) => {
            setNote(event.currentTarget.value);
          }}
          className="form-control mt-1"
        />
      </label>
      <SubmitButton busy={busy} reason={reason}>
        Ask for the correction
      </SubmitButton>
    </form>
  );
}

/**
 * What to change in GitLab: the signed-in person's own list, with *Done in GitLab*, or, for
 * their approver, the same list with corrections to ask for and withdraw. A person with nothing
 * to fix sees nothing.
 */
export function GitLabFixes({
  csrf,
  personId = null,
  version,
  onChanged,
}: {
  csrf: string;
  personId?: number | null;
  version: number;
  onChanged: (message: string) => void;
}) {
  const [problems, setProblems] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const section = useRef<HTMLElement>(null);
  const loaded = useLoad(`gitlab-fixes-${String(personId ?? "me")}-${String(version)}`, (signal) =>
    getFixes(signal, personId),
  );

  async function run(change: () => Promise<Fixes>, message: string): Promise<boolean> {
    setBusy(true);
    setProblems([]);
    try {
      await change();
      // The page's version changes, which reads the list again.
      onChanged(message);
      return true;
    } catch (error) {
      setProblems(errorReasons(error));
      return false;
    } finally {
      setBusy(false);
    }
  }

  const ready = loaded.data != null;
  // Links to #fix-in-gitlab (Timesheets, the Inbox) scroll here once the list shows.
  useEffect(() => {
    if (ready && window.location.hash === "#fix-in-gitlab") {
      section.current?.scrollIntoView?.({ block: "start" });
    }
  }, [ready]);

  if (loaded.error) return <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  const data = loaded.data;
  if (!data) return null;
  if (data.own && data.items.length === 0) return null;
  return (
    <section ref={section} id="fix-in-gitlab" aria-labelledby="fix-title" className={cardClass}>
      <h2 id="fix-title" className="card-title">
        Fix in GitLab
      </h2>
      <p className="text-secondary">
        {data.own
          ? "Your issue time comes from GitLab, so these changes are made there. Make each one in GitLab, then choose Done in GitLab: Baluarte reads GitLab again to confirm it."
          : `What ${data.person} still has to change in GitLab. Only they can mark an item done.`}
      </p>
      <Problems messages={problems} />
      {data.items.length === 0 ? (
        <p className="mb-0">Nothing to fix in GitLab.</p>
      ) : (
        <ul className="list-unstyled stack-2 mb-0">
          {data.items.map((fix) => (
            <FixItem
              key={fix.key}
              fix={fix}
              own={data.own}
              busy={busy}
              onDone={() =>
                void run(
                  () => markDone(fix.key, csrf),
                  "Checking: Baluarte is reading GitLab again.",
                )
              }
              onWithdraw={() => {
                const id = fix.correction_id;
                if (id === null) return;
                void run(
                  () => withdrawCorrection(id, data.person_id, csrf),
                  "The correction was withdrawn.",
                );
              }}
            />
          ))}
        </ul>
      )}
      {!data.own && <CorrectionForm personId={data.person_id} csrf={csrf} busy={busy} run={run} />}
    </section>
  );
}
