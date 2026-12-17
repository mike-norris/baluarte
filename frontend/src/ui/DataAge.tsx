import type { ReactNode } from "react";

import { freshnessColor, type SignalStatus } from "../freshness/status";
import { formatAge, formatTime } from "../time";

interface DataAgeProps {
  id: string;
  /** "Evaluation status: Stale" and the like; the section's heading. */
  title: string;
  status: SignalStatus;
  /** What happened at ``at``, such as "evaluated" or "collected". */
  verb: string;
  at: string | null;
  /** The full explanation, shown when opened. */
  children: ReactNode;
}

/**
 * How old the data on a page is, in one quiet line (docs/UX_REVIEW.md): a coloured dot, the
 * status and the age, with the explanation one click away. It opens by itself only when the
 * data cannot be trusted at all.
 */
export function DataAge({ id, title, status, verb, at, children }: DataAgeProps) {
  const broken = status === "failed" || status === "unknown";
  return (
    <details className="data-age mb-3" open={broken} aria-labelledby={id}>
      <summary className="d-flex flex-wrap align-items-center gap-2 text-secondary small">
        <span className={`status-dot status-${freshnessColor[status]}`} aria-hidden="true" />
        <h2 id={id} className="h5 mb-0 text-body">
          {title}
        </h2>
        <span title={formatTime(at)}>{at ? `· ${verb} ${formatAge(at)}` : `· never ${verb}`}</span>
        <span className="text-decoration-underline">Details</span>
      </summary>
      <div className={`mt-2 border-start border-3 border-${freshnessColor[status]} ps-3 small`}>
        {children}
      </div>
    </details>
  );
}
