import { useState, type ChangeEvent, type FormEvent } from "react";

import {
  getChangeEvidenceSettings,
  putChangeEvidenceSettings,
  type ChangeEvidenceSettings,
} from "../api/changes";
import { errorReasons } from "../api/send";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { changeEvidenceProblems, parseGroups, type ChangeEvidenceFields } from "./format";
import { asApiError, cardClass, Problems } from "./parts";
import { ACTION_ICONS } from "../ui/icons";
import { Icon } from "../ui/Icon";

function fieldsOf(settings: ChangeEvidenceSettings): ChangeEvidenceFields {
  return {
    lookback_days: String(settings.lookback_days),
    redeploy_days: String(settings.redeploy_days),
    production_environments: settings.production_environments.join("\n"),
    incident_labels: (settings.incident_labels ?? []).join("\n"),
  };
}

function ChangeEvidenceForm({
  csrf,
  settings,
  onSaved,
}: {
  csrf: string;
  settings: ChangeEvidenceSettings;
  onSaved: (settings: ChangeEvidenceSettings) => void;
}) {
  const { refresh } = useAuth();
  const [fields, setFields] = useState(() => fieldsOf(settings));
  const [problems, setProblems] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);

  function change(event: ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) {
    const { name, value } = event.currentTarget;
    setFields((current) => ({ ...current, [name]: value }));
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const found = changeEvidenceProblems(fields);
    setProblems(found);
    if (found.length > 0) return;
    setSaving(true);
    try {
      onSaved(
        await putChangeEvidenceSettings(
          {
            lookback_days: Number(fields.lookback_days.trim()),
            redeploy_days: Number(fields.redeploy_days.trim()),
            production_environments: parseGroups(fields.production_environments),
            incident_labels: parseGroups(fields.incident_labels),
          },
          csrf,
        ),
      );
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
      aria-label="Change evidence settings"
      noValidate
      className="stack-4"
    >
      <Problems messages={problems} />
      <div className="d-grid gap-3 cols-sm-2">
        <div>
          <label className="d-block fw-medium">
            Lookback (days)
            <input
              name="lookback_days"
              type="number"
              min={1}
              max={730}
              step={1}
              value={fields.lookback_days}
              onChange={change}
              aria-describedby="lookback-help"
              className="form-control mt-1"
            />
          </label>
          <p id="lookback-help" className="mt-1 small text-secondary">
            How far back the first read of a project goes, 1 to 730 days. Changes from before then
            are never recorded.
          </p>
        </div>
        <div>
          <label className="d-block fw-medium">
            Read again for (days)
            <input
              name="redeploy_days"
              type="number"
              min={1}
              max={30}
              step={1}
              value={fields.redeploy_days}
              onChange={change}
              aria-describedby="redeploy-help"
              className="form-control mt-1"
            />
          </label>
          <p id="redeploy-help" className="mt-1 small text-secondary">
            Merged changes are read again for this long, 1 to 30 days, so a later deployment is
            recorded.
          </p>
        </div>
      </div>
      <div>
        <label className="d-block fw-medium">
          Production environments
          <textarea
            name="production_environments"
            rows={3}
            value={fields.production_environments}
            onChange={change}
            aria-describedby="environments-help"
            className="form-control mt-1"
          />
        </label>
        <p id="environments-help" className="mt-1 small text-secondary">
          One per line or separated by commas, at most 20. Only successful deployments to these
          GitLab environments are recorded.
        </p>
      </div>
      <div>
        <label className="d-block fw-medium">
          Incident labels
          <textarea
            name="incident_labels"
            rows={2}
            value={fields.incident_labels}
            onChange={change}
            aria-describedby="incident-labels-help"
            className="form-control mt-1"
          />
        </label>
        <p id="incident-labels-help" className="mt-1 small text-secondary">
          Optional. Issues with any of these labels count as incidents for the delivery
          dashboard&apos;s time to restore, as issues of type incident always do.
        </p>
      </div>
      <button type="submit" disabled={saving} className="btn btn-primary">
        <Icon icon={ACTION_ICONS.save} size="md" inButton />
        {saving ? "Saving…" : "Save change evidence settings"}
      </button>
    </form>
  );
}

/** How Baluarte reads changes: the lookback, the re-read period and production environments. */
export function ChangeEvidenceCard({ csrf }: { csrf: string }) {
  const [version, setVersion] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const loaded = useLoad(`settings-change-evidence#${String(version)}`, (signal) =>
    getChangeEvidenceSettings(signal),
  );

  return (
    <section aria-labelledby="change-evidence-title" className={cardClass}>
      <h3 id="change-evidence-title" className="card-title">
        Change evidence
      </h3>
      <p className="text-secondary">Every change to these settings is recorded in the audit log.</p>
      {loaded.error ? (
        <ErrorMessage error={loaded.error} retry={loaded.retry} />
      ) : loaded.data ? (
        <ChangeEvidenceForm
          key={String(version)}
          csrf={csrf}
          settings={loaded.data}
          onSaved={() => {
            setMessage("Change evidence settings saved. They apply from the next collection.");
            setVersion((value) => value + 1);
          }}
        />
      ) : (
        <p role="status" className="text-secondary">
          Loading change evidence settings…
        </p>
      )}
      <p role="status" className="text-success-emphasis">
        {message ?? ""}
      </p>
    </section>
  );
}
