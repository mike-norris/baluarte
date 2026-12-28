import { Link } from "react-router";

import { providerName } from "./FreshnessIndicator";
import { formatTime } from "../time";
import { useFreshness } from "./context";
import { statusLabel } from "./status";

/** Collection and evaluation status for pages whose content is derived from provider data. */
export function CollectionNote() {
  const freshness = useFreshness();
  const collection = freshness?.signals.find((signal) => signal.source === "collection");
  const evaluation = freshness?.signals.find((signal) => signal.source === "evaluation");
  if (!freshness || !collection || !evaluation) return null;
  return (
    <aside aria-label="Data freshness" className="mt-4 text-secondary stack-1">
      <p>
        GitLab collection status:{" "}
        <span className="fw-medium">{statusLabel("collection", collection.status)}</span>
      </p>
      {collection.lastSuccessAt && (
        <p>Oldest successful collection: {formatTime(collection.lastSuccessAt)}</p>
      )}
      <p>
        Policy evaluation status:{" "}
        <span className="fw-medium">{statusLabel("evaluation", evaluation.status)}</span>
      </p>
      {evaluation.lastSuccessAt && (
        <p>Last successful evaluation: {formatTime(evaluation.lastSuccessAt)}</p>
      )}
      {freshness.evaluation?.behind_collection && (
        <p>
          {providerName()} data was collected after the last successful evaluation, so results may
          not reflect it yet.
        </p>
      )}
      <p>
        <Link to="/inventory">Collection details</Link>
        {" · "}
        <Link to="/posture">Compliance overview</Link>
      </p>
    </aside>
  );
}
