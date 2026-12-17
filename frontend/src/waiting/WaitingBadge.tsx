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
