import { Link } from "react-router";

import { providerLabels } from "../api/connections";
import { currentProvider } from "../api/workspace";
import { useFreshness, type FreshnessSignal } from "./context";
import { freshnessColor, needsAttention, statusLabel } from "./status";

/** The provider of the connection in use, as the header names its data. */
export function providerName(): string {
  return providerLabels[currentProvider()] ?? "GitLab";
}

function announcement({ source }: FreshnessSignal): string {
  return source === "evaluation"
    ? "Policy evaluation status could not be checked."
    : `${providerName()} collection status could not be checked.`;
}

/** Details for the signal that sets the badge: the inventory for collection, else the dashboard. */
const detailsPage: Record<FreshnessSignal["source"], string> = {
  collection: "/inventory",
  evaluation: "/",
};

/**
 * The header's freshness badge: the worst of collection and evaluation. The live region only
 * changes when the status does, and only announces that the status could not be checked.
 */
export function FreshnessIndicator() {
  const freshness = useFreshness();
  if (!freshness) return null;
  const { overall, worstSignal } = freshness;
  const label = `${providerName()} data: ${statusLabel(worstSignal.source, overall)}`;
  return (
    <>
      <Link
        to={detailsPage[worstSignal.source]}
        aria-label={label}
        className={`status status-${freshnessColor[overall]} status-lite text-decoration-none hit-target`}
      >
        <span className="status-dot" aria-hidden="true" />
        <span className="d-none d-md-inline">{label}</span>
      </Link>
      <p aria-live="polite" className="visually-hidden">
        {needsAttention(overall) ? announcement(worstSignal) : ""}
      </p>
    </>
  );
}
