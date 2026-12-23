import { IconInbox } from "@tabler/icons-react";
import { useEffect } from "react";
import { Link, useSearchParams } from "react-router";

import { useLoad } from "../api/useLoad";
import { useAuth } from "../auth/context";
import { ErrorMessage } from "../components/ErrorMessage";
import {
  isMine,
  kindActions,
  kindLabels,
  loadReviewQueue,
  type ReviewItem,
} from "../reviews/queue";
import { plural } from "../plural";
import { formatTime } from "../time";
import { Badge } from "../ui/Badge";
import { EmptyState } from "../ui/EmptyState";
import { Loading } from "../ui/Loading";
import { Notice } from "../ui/Notice";
import { PageHeader } from "../ui/PageHeader";
import { ResponsiveTable, type Column } from "../ui/ResponsiveTable";
import { loadWaiting, taskActions, taskHref, taskLabels, type Task } from "../waiting/api";
import { rememberOrder } from "../waiting/order";
import { WAITING_PATH } from "../waiting/path";

type View = "waiting" | "mine";

const DAY_MS = 24 * 60 * 60 * 1000;

function expiry(item: ReviewItem) {
  if (!item.expiresAt) return <span className="text-secondary">No expiry</span>;
  const soon = new Date(item.expiresAt).getTime() - Date.now() < DAY_MS;
  return soon ? (
    <Badge tone="warning">{`Expires ${formatTime(item.expiresAt)}`}</Badge>
  ) : (
    <>{formatTime(item.expiresAt)}</>
  );
}

function itemCell(item: ReviewItem) {
  return (
    <div>
      <Link to={item.href} className="fw-medium">
        {item.title}
      </Link>
      <div className="small text-secondary">{kindLabels[item.kind]}</div>
    </div>
  );
}

const decisionColumns: readonly Column<ReviewItem>[] = [
  { key: "item", header: "Decision", render: itemCell },
  { key: "by", header: "Asked by", render: (item) => item.proposedBy },
  {
    key: "at",
    header: "Waiting since",
    render: (item) => formatTime(item.proposedAt),
    priority: 2,
  },
  { key: "expires", header: "Expires", render: expiry, priority: 2 },
  {
    key: "action",
    header: "Action",
    render: (item) => (
      <Link
        to={item.href}
        className="btn btn-primary btn-sm"
        aria-label={`${kindActions[item.kind]}: ${item.title}`}
      >
        {kindActions[item.kind]}
      </Link>
    ),
  },
];

const mineColumns: readonly Column<ReviewItem>[] = [
  { key: "item", header: "Item", render: itemCell },
  {
    key: "at",
    header: "Proposed",
    render: (item) => formatTime(item.proposedAt),
    priority: 2,
  },
  { key: "expires", header: "Expires", render: expiry, priority: 2 },
];

function due(task: Task) {
  if (task.overdue && task.due_on)
    return <Badge tone="danger">{`Overdue since ${task.due_on}`}</Badge>;
  if (task.due_on) return <>{`By ${task.due_on}`}</>;
  return <span className="text-secondary">No deadline</span>;
}

const taskColumns: readonly Column<Task>[] = [
  {
    key: "task",
    header: "Task",
    render: (task) => (
      <div>
        <Link to={taskHref(task)} className="fw-medium">
          {task.title}
        </Link>
        <div className="small text-secondary">{taskLabels[task.kind]}</div>
      </div>
    ),
  },
  { key: "due", header: "Due", render: due },
  {
    key: "action",
    header: "Action",
    render: (task) => (
      <Link
        to={taskHref(task)}
        className={`btn btn-sm ${task.overdue ? "btn-danger" : "btn-primary"}`}
        aria-label={`${taskActions[task.kind]}: ${task.title}`}
      >
        {taskActions[task.kind]}
      </Link>
    ),
  },
];

type When = "Overdue" | "This week" | "Later" | "No deadline";

/** Tasks grouped by when they are due, soonest group first, empty groups left out. */
export function byWhen(tasks: readonly Task[], today = new Date()): [When, Task[]][] {
  const week = new Date(today);
  week.setDate(week.getDate() + 7);
  const inWeek = week.toISOString().slice(0, 10);
  const groups: Record<When, Task[]> = {
    Overdue: [],
    "This week": [],
    Later: [],
    "No deadline": [],
  };
  for (const task of tasks) {
    if (task.overdue) groups.Overdue.push(task);
    else if (!task.due_on) groups["No deadline"].push(task);
    else if (task.due_on <= inWeek) groups["This week"].push(task);
    else groups.Later.push(task);
  }
  return (Object.entries(groups) as [When, Task[]][]).filter(([, group]) => group.length > 0);
}

function summary(decisions: number, tasks: number, overdue: number): string {
  const parts = [];
  if (decisions > 0) parts.push(plural(decisions, "decision"));
  if (tasks > 0) parts.push(plural(tasks, "task"));
  const text = parts.join(" and ");
  return overdue > 0 ? `${text}, ${String(overdue)} overdue.` : `${text}.`;
}

function WaitingView({ userId }: { userId: number }) {
  const waiting = useLoad(`waiting@${String(userId)}`, loadWaiting);
  useEffect(() => {
    if (!waiting.data) return;
    rememberOrder([
      ...byWhen(waiting.data.tasks).flatMap(([, group]) => group.map(taskHref)),
      ...waiting.data.decisions.map((item) => item.href),
    ]);
  }, [waiting.data]);
  if (waiting.error) {
    return (
      <div className="card">
        <div className="card-body">
          <ErrorMessage error={waiting.error} retry={waiting.retry} />
        </div>
      </div>
    );
  }
  if (!waiting.data) {
    return (
      <div className="card">
        <div className="card-body">
          <Loading label="Loading what is waiting for you…" />
        </div>
      </div>
    );
  }
  const { decisions, tasks, partial, counts } = waiting.data;
  if (counts.total === 0) {
    return (
      <div className="card">
        <EmptyState icon={IconInbox} title="Nothing is waiting for you">
          New decisions and tasks appear here, with a count beside this page in the menu.
        </EmptyState>
      </div>
    );
  }
  return (
    <div className="stack-3">
      <p className="lead mb-0">{summary(decisions.length, tasks.length, counts.overdue)}</p>
      {partial.length > 0 && (
        <Notice tone="info">
          {`More are waiting than shown here for: ${partial
            .map((kind) => kindLabels[kind].toLowerCase())
            .join(", ")}. Open them from their own pages to see the rest.`}
        </Notice>
      )}
      {byWhen(tasks).map(([when, group]) => (
        <div key={when} className="card">
          <div className="card-header">
            <h2 className="card-title">{`${when} (${String(group.length)})`}</h2>
          </div>
          <ResponsiveTable
            caption={`Your tasks: ${when}`}
            columns={taskColumns}
            rows={group}
            rowKey={(task) =>
              `${task.kind}-${String(task.key ?? task.id)}-${String(task.period_start)}`
            }
          />
        </div>
      ))}
      {decisions.length > 0 && (
        <div className="card">
          <ResponsiveTable
            caption="Decisions waiting for you"
            columns={decisionColumns}
            rows={decisions}
            rowKey={(item) => `${item.kind}-${String(item.id)}`}
          />
        </div>
      )}
    </div>
  );
}

function MineView({ userId }: { userId: number }) {
  const { session } = useAuth();
  const user = session.status === "signed_in" ? session.user : null;
  const queue = useLoad(`reviews@${String(userId)}`, loadReviewQueue);
  const items = user && queue.data ? queue.data.items.filter((item) => isMine(user, item)) : [];
  return (
    <div className="card">
      {queue.error ? (
        <div className="card-body">
          <ErrorMessage error={queue.error} retry={queue.retry} />
        </div>
      ) : !queue.data ? (
        <div className="card-body">
          <Loading label="Loading what you proposed…" />
        </div>
      ) : items.length === 0 ? (
        <EmptyState icon={IconInbox} title="Nothing waiting">
          Nothing you proposed is waiting for a decision.
        </EmptyState>
      ) : (
        <ResponsiveTable
          caption="Proposed by you"
          columns={mineColumns}
          rows={items}
          rowKey={(item) => `${item.kind}-${String(item.id)}`}
        />
      )}
    </div>
  );
}

/** Everything waiting for the user, and what they proposed for others to decide. */
export function ReviewsPage() {
  const { session } = useAuth();
  const user = session.status === "signed_in" ? session.user : null;
  const [params] = useSearchParams();
  const view: View = params.get("view") === "mine" ? "mine" : "waiting";

  const tab = (value: View, label: string) => (
    <li className="nav-item">
      <Link
        to={value === "waiting" ? WAITING_PATH : `${WAITING_PATH}?view=${value}`}
        className={`nav-link ${view === value ? "active" : ""}`}
        aria-current={view === value ? "page" : undefined}
      >
        {label}
      </Link>
    </li>
  );

  return (
    <section aria-labelledby="page-title">
      <PageHeader
        title="Inbox"
        subtitle="Decisions and tasks waiting for you, across every area."
      />
      <nav aria-label="Waiting views">
        <ul className="nav nav-tabs mb-3">
          {tab("waiting", "Waiting for you")}
          {tab("mine", "Proposed by you")}
        </ul>
      </nav>
      {user &&
        (view === "mine" ? (
          <MineView userId={user.user_id} />
        ) : (
          <WaitingView userId={user.user_id} />
        ))}
    </section>
  );
}
