import { IconInbox } from "@tabler/icons-react";
import { Link } from "react-router";

import { useLoad } from "../api/useLoad";
import { kindActions } from "../reviews/queue";
import { plural } from "../plural";
import { loadWaiting, taskActions, taskHref } from "./api";
import { WAITING_PATH } from "./path";
import { useWaitingCounts } from "./WaitingProvider";
import { Icon } from "../ui/Icon";

/** The dashboard's first card: what waits for the person, before posture. */
export function WaitingCard() {
  const counts = useWaitingCounts();
  if (!counts) return null;
  if (counts.total === 0) {
    return <p className="text-secondary mb-3">Nothing is waiting for you.</p>;
  }
  const late = counts.overdue > 0;
  const things = plural(counts.total, "thing is", "things are");
  return (
    <section
      aria-labelledby="waiting-card"
      className={`card mb-3 ${late ? "border-danger" : "border-primary"}`}
    >
      <div className="card-body d-flex flex-wrap align-items-center gap-3">
        <Icon icon={IconInbox} size="lg" className={late ? "text-danger" : "text-primary"} />
        <div className="flex-grow-1">
          <h2 id="waiting-card" className="card-title mb-0">
            {`${things} waiting for you`}
          </h2>
          {late && <p className="text-danger mb-0">{`${String(counts.overdue)} overdue`}</p>}
          {counts.total <= SHORT_LIST && <ShortList />}
        </div>
        <Link to={WAITING_PATH} className={`btn ${late ? "btn-danger" : "btn-primary"}`}>
          See what is waiting
        </Link>
      </div>
    </section>
  );
}

/** Up to this many things are listed on the card, each with its action, a step closer. */
const SHORT_LIST = 3;

interface Entry {
  key: string;
  title: string;
  action: string;
  href: string;
}

/** The few things waiting, each with the button that does it; nothing while it loads. */
function ShortList() {
  const waiting = useLoad("waiting-card", loadWaiting);
  if (!waiting.data) return null;
  const entries: Entry[] = [
    ...waiting.data.tasks.map((task) => ({
      key: `task-${task.kind}-${String(task.key ?? task.id ?? task.period_start ?? task.title)}`,
      title: task.title,
      action: taskActions[task.kind],
      href: taskHref(task),
    })),
    ...waiting.data.decisions.map((item) => ({
      key: `decision-${item.kind}-${String(item.id)}`,
      title: item.title,
      action: kindActions[item.kind],
      href: item.href,
    })),
  ];
  return (
    <ul className="list-unstyled stack-2 mt-2 mb-0">
      {entries.map((entry) => (
        <li key={entry.key} className="d-flex flex-wrap align-items-center gap-2">
          <span>{entry.title}</span>
          <Link
            to={entry.href}
            className="btn btn-sm"
            aria-label={`${entry.action}: ${entry.title}`}
          >
            {entry.action}
          </Link>
        </li>
      ))}
    </ul>
  );
}
