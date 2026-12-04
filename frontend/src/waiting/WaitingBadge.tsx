import { IconAlertTriangle } from "@tabler/icons-react";
import { Link, useLocation } from "react-router";

import { WAITING_PATH } from "./path";
import { useWaitingCounts } from "./WaitingProvider";

/** The count beside the "Waiting for you" entry: red while anything is overdue. */
export function WaitingBadge({ path }: { path: string }) {
  const counts = useWaitingCounts();
  if (path !== WAITING_PATH || !counts || counts.total === 0) return null;
  const late = counts.overdue > 0;
  const label = late
    ? `${String(counts.total)} waiting, ${String(counts.overdue)} overdue`
    : `${String(counts.total)} waiting`;
  return (
    <span
      className={`badge ${late ? "bg-red text-red-fg" : "bg-blue text-blue-fg"} ms-auto`}
      title={label}
    >
      <span aria-hidden="true">{counts.total}</span>
      <span className="visually-hidden">{label}</span>
    </span>
  );
}

/** Shown on every other page while something is overdue, until it is dealt with. */
export function OverdueBanner() {
  const counts = useWaitingCounts();
  const { pathname } = useLocation();
  if (!counts || counts.overdue === 0 || pathname === WAITING_PATH) return null;
  const text =
    counts.overdue === 1
      ? "1 thing waiting for you is overdue."
      : `${String(counts.overdue)} things waiting for you are overdue.`;
  return (
    <div role="status" className="bg-red text-red-fg small py-1">
      <div className="container-xl d-flex align-items-center gap-2">
        <IconAlertTriangle size={16} className="flex-shrink-0" aria-hidden="true" />
        <p className="mb-0">
          <strong>{text}</strong>{" "}
          <Link to={WAITING_PATH} className="text-reset text-decoration-underline">
            See what is waiting
          </Link>
        </p>
      </div>
    </div>
  );
}
