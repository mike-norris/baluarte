import { Link } from "react-router";

import {
  freshnessLabels,
  listEvidenceItems,
  stateLabels,
  type EvidenceItem,
} from "../api/evidenceItems";
import type { OwnControlVersion } from "../api/ownControls";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { CapabilityGate } from "../ui/CapabilityGate";
import { Loading } from "../ui/Loading";
import { frameworkControlLabel } from "./format";

/** How an item reaches the control: linked to it, or to a framework control it maps to. */
export function reachedBy(item: EvidenceItem, key: string, version: OwnControlVersion): string {
  const direct = item.own_controls.find((link) => link.key === key);
  if (direct) return `Linked directly, under version ${String(direct.version)}`;
  const via = item.controls.filter((link) =>
    version.framework_controls.some(
      (ref) => ref.framework === link.framework && ref.control_id === link.control_id,
    ),
  );
  return `Via ${via.map((link) => frameworkControlLabel(link.framework, link.control_id)).join(", ")}`;
}

/** Evidence items for an own control, directly or through the framework controls it maps to. */
export function OwnControlEvidence({ id, version }: { id: string; version: OwnControlVersion }) {
  const { session } = useAuth();
  const permissions = session.status === "signed_in" ? session.user.permissions : [];
  const canRead = permissions.includes("evidence:read");
  const loaded = useLoad(`own-control-evidence:${id}`, (signal) =>
    canRead ? listEvidenceItems({ ownControl: id }, signal) : Promise.resolve(null),
  );
  if (!canRead) return null;

  let body;
  if (loaded.error) body = <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  else if (!loaded.data) body = <Loading label="Loading evidence…" />;
  else if (loaded.data.items.length === 0) {
    body = (
      <p className="text-secondary mb-0">
        No evidence yet, for this control or the framework controls it maps to.
      </p>
    );
  } else {
    body = (
      <ul className="list-unstyled mb-0">
        {loaded.data.items.map((item) => (
          <li key={item.id} className="mb-2">
            <span className="fw-medium">{item.title}</span>
            <span className="d-block small text-secondary">
              {`${stateLabels[item.state]} · ${freshnessLabels[item.freshness]} · ${reachedBy(item, id, version)}`}
            </span>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <div className="card mb-3">
      <div className="card-body">
        <div className="d-flex flex-wrap gap-2 align-items-center mb-2">
          <h2 className="card-title mb-0 me-auto">Evidence</h2>
          {!version.retired && (
            <CapabilityGate capability="write" permission="evidence:manage" fallback={<></>}>
              <Link
                className="btn btn-sm"
                to={`/evidence-items?own_control=${encodeURIComponent(id)}`}
              >
                Add evidence
              </Link>
            </CapabilityGate>
          )}
        </div>
        {body}
      </div>
    </div>
  );
}
