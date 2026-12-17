import { useState, type ChangeEvent, type FormEvent } from "react";

import {
  getFindingDeadlines,
  saveFindingDeadlines,
  type FindingDeadlines,
} from "../api/findingOwners";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { severityLabels } from "../findings/format";
import { asApiError, cardClass, Problems } from "./parts";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

const SEVERITIES = ["critical", "high", "medium", "low"] as const;
type Fields = Record<(typeof SEVERITIES)[number], string>;

function fieldsOf(value: FindingDeadlines): Fields {
  return {
    critical: String(value.critical),
    high: String(value.high),
    medium: String(value.medium),
    low: String(value.low),
  };
}

/** Each field must be a whole number of days from 1 to 730. */
export function deadlineProblems(fields: Fields): string[] {
  return SEVERITIES.filter((severity) => {
    const text = fields[severity].trim();
    const days = Number(text);
    return !/^\d+$/.test(text) || days < 1 || days > 730;
  }).map((severity) => `${severityLabels[severity]}: enter a whole number of days from 1 to 730.`);
}

function DeadlinesForm({
  csrf,
  value,
  onSaved,
}: {
  csrf: string;
  value: FindingDeadlines;
  onSaved: () => void;
}) {
  const { refresh } = useAuth();
  const [fields, setFields] = useState(() => fieldsOf(value));
  const [problems, setProblems] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  function change(event: ChangeEvent<HTMLInputElement>) {
    const { name, value: text } = event.currentTarget;
    setFields((current) => ({ ...current, [name]: text }));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = deadlineProblems(fields);
    setProblems(found);
    if (found.length > 0) return;
    setSaving(true);
    try {
      await saveFindingDeadlines(
        {
          critical: Number(fields.critical),
          high: Number(fields.high),
          medium: Number(fields.medium),
          low: Number(fields.low),
        },
        csrf,
      );
      onSaved();
    } catch (error) {
      const apiError = asApiError(error);
      setProblems([apiError.message, ...errorReasons(apiError)]);
      if (apiError.status === 401) void refresh();
    } finally {
      setSaving(false);
    }
  }

  return (
    <form
      onSubmit={(event) => void submit(event)}
      aria-label="Finding deadlines"
      noValidate
      className="stack-4"
    >
      <Problems messages={problems} />
      <div className="d-grid gap-3 cols-sm-2">
        {SEVERITIES.map((severity) => (
          <label key={severity} className="d-block fw-medium">
            {`${severityLabels[severity]} (days)`}
            <input
              name={severity}
              type="number"
              min={1}
              max={730}
              step={1}
              value={fields[severity]}
              onChange={change}
              className="form-control mt-1"
            />
          </label>
        ))}
      </div>
      <button type="submit" disabled={saving} className="btn btn-primary">
        <Icon icon={ACTION_ICONS.save} size="md" inButton />
        {saving ? "Saving…" : "Save finding deadlines"}
      </button>
    </form>
  );
}

/** Default days from a finding opening to its deadline, per severity. */
export function FindingDeadlinesCard({ csrf }: { csrf: string }) {
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const loaded = useLoad(`settings-finding-deadlines#${String(version)}`, (signal) =>
    getFindingDeadlines(signal),
  );

  return (
    <section aria-labelledby="finding-deadlines-title" className={cardClass}>
      <h3 id="finding-deadlines-title" className="card-title">
        Finding deadlines
      </h3>
      <p className="text-secondary">
        When a finding opens, its deadline is that day plus the days for its severity. Owners and
        managers may change a finding&apos;s deadline with a reason. New values apply to deadlines
        set from now on; every change is recorded in the audit log.
      </p>
      {loaded.error ? (
        <ErrorMessage error={loaded.error} retry={loaded.retry} />
      ) : loaded.data ? (
        <DeadlinesForm
          key={String(version)}
          csrf={csrf}
          value={loaded.data}
          onSaved={() => {
            setMessage("Finding deadlines saved.");
            setVersion((current) => current + 1);
          }}
        />
      ) : (
        <p role="status" className="text-secondary">
          Loading finding deadlines…
        </p>
      )}
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
    </section>
  );
}
