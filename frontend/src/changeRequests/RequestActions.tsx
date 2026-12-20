import { createContext, useContext, useState, type FormEvent } from "react";

import {
  channelLabels,
  getMessage,
  issueProvider,
  markSentAsText,
  openIssue,
  requestExceptions,
  saveRequest,
  withdrawRequest,
  type Channel,
  type ExceptionsResult,
  type IssueWrites,
  type SavedState,
} from "../api/changeRequests";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { plural } from "../plural";
import { searchProjects } from "../inventory/pickers";
import { formatTime } from "../time";
import { CapabilityGate } from "../ui/CapabilityGate";
import { Dialog } from "../ui/Dialog";
import { ExternalLink } from "../ui/ExternalLink";
import { SubmitButton } from "../ui/FormParts";
import { Icon } from "../ui/Icon";
import { ACTION_ICONS } from "../ui/icons";
import { Picker, type PickerOption } from "../ui/Picker";

export const CAN_SEND = "remediation:plan";
const CAN_REQUEST_EXCEPTIONS = "exception:request";

export function useCsrf(): string {
  const { session } = useAuth();
  return session.status === "signed_in" ? session.user.csrf_token : "";
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}

/** Where a saved request stands, in words. */
export function savedText(state: SavedState, via: Channel | null, at: string | null): string {
  if (state === "sent" && via) return `Sent ${channelLabels[via]} ${formatTime(at)}`;
  return { open: "Saved, not sent yet", sent: "Sent", done: "Done", withdrawn: "Withdrawn" }[state];
}

function MessageDialog({
  id,
  onClose,
  onSent,
}: {
  id: number;
  onClose: () => void;
  onSent: () => void;
}) {
  const csrf = useCsrf();
  const loaded = useLoad(`change-request-message-${String(id)}`, (signal) =>
    getMessage(id, signal),
  );
  const message = loaded.data;
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function copyAndMark() {
    if (!message) return;
    setBusy(true);
    let copied = true;
    try {
      await navigator.clipboard.writeText(message.body);
    } catch {
      copied = false;
    }
    try {
      await markSentAsText(id, csrf);
      setStatus(
        copied
          ? "Copied and recorded as sent."
          : "Recorded as sent. Copying was refused: select the text and copy it.",
      );
      onSent();
    } catch (error) {
      setStatus(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      open
      title="Request as text"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Close
          </button>
          <button
            type="button"
            className="btn btn-primary"
            disabled={!message || busy}
            onClick={() => void copyAndMark()}
          >
            <Icon icon={ACTION_ICONS.copy} size="md" inButton />
            Copy and mark sent
          </button>
        </>
      }
    >
      <p className="text-secondary">
        Paste it into an email or chat to the person named. Baluarte records that it was sent.
      </p>
      {message && (
        <>
          <label className="form-label" htmlFor={`message-subject-${String(id)}`}>
            Subject
          </label>
          <input
            id={`message-subject-${String(id)}`}
            className="form-control mb-3"
            readOnly
            value={message.subject}
          />
          <label className="form-label" htmlFor={`message-body-${String(id)}`}>
            Message
          </label>
          <textarea
            id={`message-body-${String(id)}`}
            className="form-control font-monospace small"
            readOnly
            rows={12}
            value={message.body}
          />
        </>
      )}
      {loaded.error && <p role="alert">{loaded.error.message}</p>}
      {status && (
        <p role="status" className="mt-3 mb-0">
          {status}
        </p>
      )}
    </Dialog>
  );
}

function NoteDialog({
  title,
  label,
  intro,
  submit,
  minimum,
  onClose,
  onSubmit,
}: {
  title: string;
  label: string;
  intro: string;
  submit: string;
  minimum: number;
  onClose: () => void;
  onSubmit: (note: string) => Promise<string | null>;
}) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(null);
  async function send(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      setStatus(await onSubmit(note.trim()));
    } catch (error) {
      setStatus(errorText(error));
    } finally {
      setBusy(false);
    }
  }
  const length = note.trim().length;
  return (
    <Dialog open title={title} onClose={onClose}>
      <form onSubmit={(event) => void send(event)}>
        <p className="text-secondary">{intro}</p>
        <label className="form-label" htmlFor="request-note">
          {label}
        </label>
        <textarea
          id="request-note"
          className="form-control mb-3"
          rows={3}
          maxLength={2000}
          value={note}
          onChange={(event) => {
            setNote(event.target.value);
          }}
        />
        <SubmitButton
          busy={busy}
          reason={length < minimum ? `At least ${String(minimum)} characters.` : null}
        >
          {submit}
        </SubmitButton>
        {status && (
          <p role="status" className="mt-3 mb-0">
            {status}
          </p>
        )}
      </form>
    </Dialog>
  );
}

/** Whether requests can be opened as issues here; provided once by the page. */
export const IssueWritesContext = createContext<IssueWrites | null>(null);

function IssueDialog({
  id,
  suggested,
  onClose,
}: {
  id: number;
  suggested: string | null;
  onClose: (opened: boolean) => void;
}) {
  const csrf = useCsrf();
  const provider = issueProvider(useContext(IssueWritesContext));
  const place = provider === "GitHub" ? "repository" : "project";
  const [project, setProject] = useState<PickerOption[]>(
    suggested ? [{ value: suggested, label: suggested }] : [],
  );
  const [busy, setBusy] = useState(false);
  const [opened, setOpened] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const chosen = project[0]?.value ?? null;
  async function send(event: FormEvent) {
    event.preventDefault();
    if (!chosen) return;
    setBusy(true);
    setError(null);
    try {
      setOpened((await openIssue(id, chosen, csrf)).issue_url);
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog
      open
      title={`Open as ${provider} issue`}
      onClose={() => {
        onClose(opened !== null);
      }}
    >
      {opened ? (
        <p role="status" className="mb-0">
          Issue opened: <ExternalLink href={opened}>{opened}</ExternalLink>. The request is recorded
          as sent.
        </p>
      ) : (
        <form onSubmit={(event) => void send(event)}>
          <p className="text-secondary">
            Opens one issue whose title is the change and whose description is the request&apos;s
            message, in the {place} where the people who make the change will see it.
          </p>
          <div className="mb-3">
            <Picker
              label={provider === "GitHub" ? "Repository" : "Project"}
              search={searchProjects}
              selected={project}
              onChange={setProject}
            />
          </div>
          <SubmitButton busy={busy} reason={chosen ? null : `Choose a ${place}.`}>
            Open issue
          </SubmitButton>
          {error && (
            <p role="alert" className="text-danger mt-3 mb-0">
              {error}
            </p>
          )}
        </form>
      )}
    </Dialog>
  );
}

function exceptionsText(result: ExceptionsResult): string {
  const asked = result.requested.length
    ? `${plural(result.requested.length, "exception")} requested; each needs someone else's approval.`
    : "No exception requested.";
  const skipped = result.skipped.map((item) => `${item.project} (${item.rule_id}): ${item.reason}`);
  return [asked, ...skipped].join(" ");
}

interface SavedFacts {
  id: number;
  state: SavedState;
  kind: string;
  suggested_project?: string | null;
}

/** Save a change as a request, or act on the request saved for it. */
export function RequestActions({
  changeKey,
  saved,
  newFindings = 0,
  onChanged,
}: {
  changeKey?: string;
  saved: SavedFacts | null;
  newFindings?: number;
  onChanged: () => void;
}) {
  const csrf = useCsrf();
  const issues = useContext(IssueWritesContext);
  const [dialog, setDialog] = useState<"message" | "issue" | "withdraw" | "exceptions" | null>(
    null,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function save() {
    if (!changeKey) return;
    setBusy(true);
    setError(null);
    try {
      await saveRequest(changeKey, csrf);
      onChanged();
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  }
  if (saved !== null && saved.state !== "open" && saved.state !== "sent") return null;
  const close = () => {
    setDialog(null);
  };
  return (
    <CapabilityGate capability="write" permission={CAN_SEND} fallback={<></>}>
      <div className="d-flex flex-wrap gap-2 mt-3">
        {saved === null ? (
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={() => void save()}
          >
            <Icon icon={ACTION_ICONS.save} size="md" inButton />
            Save as request
          </button>
        ) : (
          <>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => {
                setDialog("message");
              }}
            >
              <Icon icon={ACTION_ICONS.copy} size="md" inButton />
              Copy as text
            </button>
            {issues?.available && (
              <button
                type="button"
                className="btn"
                onClick={() => {
                  setDialog("issue");
                }}
              >
                <Icon icon={ACTION_ICONS.send} size="md" inButton />
                {`Open as ${issueProvider(issues)} issue`}
              </button>
            )}
            {newFindings > 0 && changeKey && (
              <button type="button" className="btn" disabled={busy} onClick={() => void save()}>
                <Icon icon={ACTION_ICONS.add} size="md" inButton />
                {`Add ${plural(newFindings, "new finding")}`}
              </button>
            )}
            {saved.kind === "past_activity" && (
              <CapabilityGate
                capability="write"
                permission={CAN_REQUEST_EXCEPTIONS}
                fallback={<></>}
              >
                <button
                  type="button"
                  className="btn"
                  onClick={() => {
                    setDialog("exceptions");
                  }}
                >
                  Request exceptions until it clears
                </button>
              </CapabilityGate>
            )}
            <button
              type="button"
              className="btn"
              onClick={() => {
                setDialog("withdraw");
              }}
            >
              <Icon icon={ACTION_ICONS.withdraw} size="md" inButton />
              Withdraw
            </button>
          </>
        )}
      </div>
      {error && (
        <p role="alert" className="text-danger small mt-2 mb-0">
          {error}
        </p>
      )}
      {saved && dialog === "issue" && (
        <IssueDialog
          id={saved.id}
          suggested={saved.suggested_project ?? null}
          onClose={(opened) => {
            close();
            if (opened) onChanged();
          }}
        />
      )}
      {saved && dialog === "message" && (
        <MessageDialog id={saved.id} onClose={close} onSent={onChanged} />
      )}
      {saved && dialog === "withdraw" && (
        <NoteDialog
          title="Withdraw the request"
          label="Why"
          intro="The request stays in history with your note. Its findings stay open."
          submit="Withdraw"
          minimum={10}
          onClose={close}
          onSubmit={async (note) => {
            await withdrawRequest(saved.id, note, csrf);
            close();
            onChanged();
            return null;
          }}
        />
      )}
      {saved && dialog === "exceptions" && (
        <NoteDialog
          title="Request exceptions until it clears"
          label="Justification"
          intro="Asks for an exception to each rule and project of the open findings, ending the day after they clear by themselves. Someone else approves each one."
          submit="Request exceptions"
          minimum={10}
          onClose={close}
          onSubmit={async (note) => {
            const result = await requestExceptions(saved.id, note, csrf);
            onChanged();
            return exceptionsText(result);
          }}
        />
      )}
    </CapabilityGate>
  );
}
