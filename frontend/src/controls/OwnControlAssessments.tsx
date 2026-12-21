import { assessmentStateLabels, conclusionLabels, listAssessments } from "../api/assessments";
import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import { Loading } from "../ui/Loading";
import { ControlSection } from "./ControlSection";

/** People's conclusions about an own control, each under the version it was assessed at. */
export function OwnControlAssessments({ id, retired }: { id: string; retired: boolean }) {
  const { session } = useAuth();
  const permissions = session.status === "signed_in" ? session.user.permissions : [];
  const canRead = permissions.includes("evidence:read");
  const loaded = useLoad(`own-control-assessments:${id}`, (signal) =>
    canRead ? listAssessments({ ownControl: id }, signal) : Promise.resolve(null),
  );
  if (!canRead) return null;

  let body;
  if (loaded.error) body = <ErrorMessage error={loaded.error} retry={loaded.retry} />;
  else if (!loaded.data) body = <Loading label="Loading assessments…" />;
  else if (loaded.data.items.length === 0) {
    body = <p className="text-secondary mb-0">Nobody has assessed this control yet.</p>;
  } else {
    body = (
      <ul className="list-unstyled mb-0">
        {loaded.data.items.map((a) => (
          <li key={a.id} className="mb-2">
            <span className="fw-medium">
              {`${conclusionLabels[a.conclusion]}, ${a.period_start} to ${a.period_end}`}
            </span>
            <span className="d-block small text-secondary">
              {`${assessmentStateLabels[a.state]} · version ${String(a.own_control?.version ?? "")}`}
            </span>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <ControlSection
      title="Assessments"
      add={
        retired
          ? null
          : {
              to: `/assessments?own_control=${encodeURIComponent(id)}`,
              label: "Assess this control",
              permission: "assessments:write",
            }
      }
    >
      {body}
    </ControlSection>
  );
}
