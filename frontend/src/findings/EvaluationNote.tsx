import { useFreshness } from "../freshness/context";
import { providerName } from "../freshness/FreshnessIndicator";
import { statusLabel } from "../freshness/status";
import { formatTime } from "../time";
import { DataAge } from "../ui/DataAge";

/** When policy evaluation last ran; results are judged on the last values read. */
export function EvaluationNote() {
  const freshness = useFreshness();
  const signal = freshness?.signals.find((entry) => entry.source === "evaluation");
  if (!signal) return null;
  const report = freshness?.evaluation;
  return (
    <DataAge
      id="evaluation-note"
      title={`Policy evaluation: ${statusLabel("evaluation", signal.status)}`}
      status={signal.status}
      verb="evaluated"
      at={signal.lastSuccessAt}
    >
      <p className="mb-0">{`Last successful evaluation: ${formatTime(signal.lastSuccessAt)}.`}</p>
      {report?.behind_collection && (
        <p className="mb-0 mt-1">
          {providerName()} data was collected after the last evaluation started; results may lag it.
        </p>
      )}
    </DataAge>
  );
}
