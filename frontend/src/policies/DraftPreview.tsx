import { useId, useState } from "react";
import { Link } from "react-router";

import { ApiError } from "../api/client";
import { previewPolicy, type DraftPreview } from "../api/policies";
import { plural } from "../plural";
import { formatTime } from "../time";
import { readableRules, type ReadableRule } from "./yaml";

function sentenceOf(rules: ReadableRule[], id: string): string {
  return rules.find((rule) => rule.id === id)?.sentence ?? id;
}

/**
 * Which projects the draft would fail, judged now against the collected data and stored
 * nowhere, as if it were applied everywhere its scope covers.
 */
export function DraftPreviewPanel({
  source,
  document,
  csrfToken,
}: {
  source: string;
  /** The draft as a document, for the rules' sentences; null when it can't be read. */
  document: unknown;
  csrfToken: string;
}) {
  const id = useId();
  const [result, setResult] = useState<{ source: string; found: DraftPreview } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const rules = readableRules(document);

  async function run() {
    setBusy(true);
    setError(null);
    try {
      setResult({ source, found: await previewPolicy(source, csrfToken) });
    } catch (caught) {
      setResult(null);
      setError(
        caught instanceof ApiError ? caught.message : "The preview could not be read. Try again.",
      );
    } finally {
      setBusy(false);
    }
  }

  const found = result?.found;
  let buttonLabel = "Preview on current data";
  if (busy) buttonLabel = "Checking projects…";
  else if (found) buttonLabel = "Preview again";

  return (
    <section aria-labelledby={`${id}-preview`} className="card card-body">
      <h2 id={`${id}-preview`} className="fw-semibold">
        Which projects would fail
      </h2>
      <p className="text-secondary">
        Judges these rules now against the latest collected data, as if the baseline applied to
        every monitored project its scope covers. Nothing is saved and no findings change;
        exceptions don&apos;t apply.
      </p>
      <div>
        <button type="button" className="btn" disabled={busy} onClick={() => void run()}>
          {buttonLabel}
        </button>
      </div>
      {error && (
        <p role="alert" className="text-danger-emphasis mt-2 mb-0">
          {error}
        </p>
      )}
      {found && result && (
        <div className="mt-3 stack-2" aria-live="polite">
          {result.source !== source && (
            <p className="text-warning-emphasis mb-0">
              The baseline changed since this preview. Preview again to see the effect.
            </p>
          )}
          <p className="mb-0">
            {found.judged === 0
              ? "No monitored project is in this baseline's scope."
              : `Of ${plural(found.judged, "project")} judged ${formatTime(found.evaluated_at)}: ${String(found.by_verdict.fail)} would fail, ${String(found.by_verdict.unknown)} can't be judged yet, ${String(found.by_verdict.pass)} would pass.`}
            {found.in_scope > found.judged &&
              ` Only the first ${String(found.judged)} of ${String(found.in_scope)} by path were judged.`}
          </p>
          {found.rules.some((rule) => rule.fail + rule.unknown + rule.passed > 0) && (
            <div className="table-responsive">
              <table className="table card-table" aria-label="Results by rule">
                <thead>
                  <tr>
                    <th>Rule</th>
                    <th>Fail</th>
                    <th>Unknown</th>
                    <th>Pass</th>
                  </tr>
                </thead>
                <tbody>
                  {found.rules.map((rule) => (
                    <tr key={rule.rule_id}>
                      <td>{sentenceOf(rules, rule.rule_id)}</td>
                      <td>{rule.fail}</td>
                      <td>{rule.unknown}</td>
                      <td>{rule.passed}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {found.failing.length > 0 && (
            <>
              <h3 className="h4 mb-0">Projects that would fail</h3>
              <ul aria-label="Projects that would fail" className="mb-0">
                {found.failing.map((project) => (
                  <li key={project.gitlab_id}>
                    <Link to={`/inventory/projects/${String(project.gitlab_id)}`}>
                      {project.path}
                    </Link>
                    <div className="text-secondary small">
                      {project.rule_ids.map((rule) => sentenceOf(rules, rule)).join("; ")}
                    </div>
                  </li>
                ))}
              </ul>
              {found.by_verdict.fail > found.failing.length && (
                <p className="text-secondary small mb-0">
                  And {found.by_verdict.fail - found.failing.length} more.
                </p>
              )}
            </>
          )}
        </div>
      )}
    </section>
  );
}
