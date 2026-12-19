import { useState } from "react";

import {
  exportRequests,
  getSaved,
  type SavedFilter,
  type SavedRequest,
} from "../api/changeRequests";
import { saveDownload } from "../api/exports";
import { useKeptLoad } from "../api/useLoad";
import { ErrorMessage } from "../components/ErrorMessage";
import { SeverityBadge } from "../findings/badges";
import { plural } from "../plural";
import { formatTime } from "../time";
import { Badge, type Tone } from "../ui/Badge";
import { CapabilityGate } from "../ui/CapabilityGate";
import { ExternalLink } from "../ui/ExternalLink";
import { Icon } from "../ui/Icon";
import { ACTION_ICONS } from "../ui/icons";
import { Loading } from "../ui/Loading";
import { CAN_SEND, RequestActions, savedText, useCsrf } from "./RequestActions";

const tones: Record<SavedRequest["state"], Tone> = {
  open: "secondary",
  sent: "info",
  done: "success",
  withdrawn: "secondary",
};

const filters: { value: SavedFilter; label: string }[] = [
  { value: "active", label: "Saved and sent" },
  { value: "done", label: "Done" },
  { value: "withdrawn", label: "Withdrawn" },
];

function SavedRow({ request, onChanged }: { request: SavedRequest; onChanged: () => void }) {
  const total = request.open_findings + request.resolved_findings;
  return (
    <article className="card mb-3" aria-labelledby={`saved-${String(request.id)}`}>
      <div className="card-body">
        <div className="d-flex flex-wrap align-items-start gap-2 mb-2">
          <Badge tone={tones[request.state]}>{`Request ${String(request.id)}`}</Badge>
          <SeverityBadge severity={request.severity} />
          <h3 id={`saved-${String(request.id)}`} className="card-title mb-0 flex-fill">
            {request.change}
          </h3>
        </div>
        <dl className="row mb-0 small">
          <dt className="col-sm-3">Who</dt>
          <dd className="col-sm-9">{request.who_text}</dd>
          <dt className="col-sm-3">Status</dt>
          <dd className="col-sm-9">
            {savedText(request.state, request.sent_via, request.sent_at)}
            {request.state === "done" && ` ${formatTime(request.done_at)}`}
            {request.state === "withdrawn" &&
              ` ${formatTime(request.withdrawn_at)} by ${request.withdrawn_by ?? "someone"}: ${request.withdraw_note ?? ""}`}
            {request.issue_url && (
              <>
                {" · "}
                <ExternalLink href={request.issue_url}>the issue</ExternalLink>
              </>
            )}
          </dd>
          <dt className="col-sm-3">Findings</dt>
          <dd className="col-sm-9">
            {`${String(request.resolved_findings)} of ${plural(total, "finding")} resolved`}
            {request.places.length > 1 && ` in ${String(request.places.length)} places`}
          </dd>
          <dt className="col-sm-3">Saved</dt>
          <dd className="col-sm-9">
            {`${formatTime(request.created_at)} by ${request.created_by ?? "someone"}`}
          </dd>
        </dl>
        <RequestActions saved={request} onChanged={onChanged} />
      </div>
    </article>
  );
}

/** Requests saved from the changes above: sent, done when their findings pass, or withdrawn. */
export function SavedRequests({ version, onChanged }: { version: number; onChanged: () => void }) {
  const csrf = useCsrf();
  const [filter, setFilter] = useState<SavedFilter>("active");
  const [exportError, setExportError] = useState<string | null>(null);
  const loaded = useKeptLoad(`change-requests-saved-${filter}`, version, (signal) =>
    getSaved(filter, signal),
  );
  const items = loaded.data?.items ?? [];

  async function exportAll() {
    setExportError(null);
    try {
      const blob = await exportRequests(
        items.map((item) => item.id),
        csrf,
      );
      saveDownload({ blob, filename: "change-requests.csv", bytes: blob.size, exportId: null });
      onChanged();
    } catch (error) {
      setExportError(error instanceof Error ? error.message : "The export failed.");
    }
  }

  return (
    <section aria-labelledby="saved-requests" className="mt-5">
      <h2 id="saved-requests" className="h3">
        Saved requests
      </h2>
      <p className="text-secondary">
        A request is done once every finding it lists is resolved, which the next evaluation after
        the change shows.
      </p>
      <div className="d-flex flex-wrap align-items-end gap-3 mb-3">
        <div>
          <label className="form-label" htmlFor="saved-filter">
            Show
          </label>
          <select
            id="saved-filter"
            className="form-select"
            value={filter}
            onChange={(event) => {
              setFilter(event.target.value as SavedFilter);
            }}
          >
            {filters.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        {filter === "active" && items.length > 0 && (
          <CapabilityGate capability="export" permission={CAN_SEND} fallback={<></>}>
            <button type="button" className="btn" onClick={() => void exportAll()}>
              <Icon icon={ACTION_ICONS.export} size="md" inButton />
              Export as CSV
            </button>
          </CapabilityGate>
        )}
      </div>
      {exportError && (
        <p role="alert" className="text-danger">
          {exportError}
        </p>
      )}
      {loaded.error && <ErrorMessage error={loaded.error} retry={loaded.retry} />}
      {loaded.loading && <Loading />}
      {loaded.data && items.length === 0 && (
        <p className="text-secondary">
          {filter === "active" ? "No saved requests. Save a change above to track it." : "None."}
        </p>
      )}
      {items.map((request) => (
        <SavedRow key={request.id} request={request} onChanged={onChanged} />
      ))}
    </section>
  );
}
