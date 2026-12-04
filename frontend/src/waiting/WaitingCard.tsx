import { IconInbox } from "@tabler/icons-react";
import { Link } from "react-router";

import { WAITING_PATH } from "./path";
import { useWaitingCounts } from "./WaitingProvider";

/** The dashboard's first card: what waits for the person, before posture. */
export function WaitingCard() {
  const counts = useWaitingCounts();
  if (!counts) return null;
  if (counts.total === 0) {
    return <p className="text-secondary mb-3">Nothing is waiting for you.</p>;
  }
  const late = counts.overdue > 0;
  const things = counts.total === 1 ? "1 thing is" : `${String(counts.total)} things are`;
  return (
    <section
      aria-labelledby="waiting-card"
      className={`card mb-3 ${late ? "border-danger" : "border-primary"}`}
    >
      <div className="card-body d-flex flex-wrap align-items-center gap-3">
        <IconInbox size={28} className={late ? "text-danger" : "text-primary"} aria-hidden="true" />
        <div className="flex-grow-1">
          <h2 id="waiting-card" className="card-title mb-0">
            {`${things} waiting for you`}
          </h2>
          {late && <p className="text-danger mb-0">{`${String(counts.overdue)} overdue`}</p>}
        </div>
        <Link to={WAITING_PATH} className={`btn ${late ? "btn-danger" : "btn-primary"}`}>
          See what is waiting
        </Link>
      </div>
    </section>
  );
}
