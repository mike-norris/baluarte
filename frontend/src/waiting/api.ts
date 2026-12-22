import { getJson } from "../api/client";
import { reviewItem, type ReviewItem, type ReviewItemOut, type ReviewKind } from "../reviews/queue";

/** The person's own tasks (docs/FORMS_AND_ACTIONS.md). */
export type TaskKind =
  "timesheet_rejected" | "timesheet_missing" | "period_close" | "finding_due" | "control_review";

export interface Task {
  kind: TaskKind;
  id: number | null;
  title: string;
  since: string;
  due_on: string | null;
  overdue: boolean;
  period_start: string | null;
}

export interface WaitingCounts {
  total: number;
  overdue: number;
}

export interface Waiting {
  decisions: ReviewItem[];
  tasks: Task[];
  partial: ReviewKind[];
  counts: WaitingCounts;
}

export const taskLabels: Record<TaskKind, string> = {
  timesheet_rejected: "Rejected timesheet",
  timesheet_missing: "Missing timesheet",
  period_close: "Month to close",
  finding_due: "Finding you own",
  control_review: "Control you review",
};

export const taskActions: Record<TaskKind, string> = {
  timesheet_rejected: "Fix and resubmit",
  timesheet_missing: "Submit",
  period_close: "Close the month",
  finding_due: "Fix or request an exception",
  control_review: "Review the control",
};

export function taskHref(task: Task): string {
  switch (task.kind) {
    case "timesheet_rejected":
    case "timesheet_missing":
      return "/my-time";
    case "period_close":
      return "/closing";
    case "finding_due":
      return task.id === null ? "/findings" : `/findings/${String(task.id)}`;
    case "control_review":
      return task.id === null ? "/control-reviews" : `/own-controls/${String(task.id)}`;
  }
}

export async function loadWaiting(signal: AbortSignal): Promise<Waiting> {
  const body = await getJson<{
    decisions: ReviewItemOut[];
    tasks: Task[];
    partial: ReviewKind[];
    counts: WaitingCounts;
  }>("/api/v1/waiting", undefined, signal);
  return { ...body, decisions: body.decisions.map(reviewItem) };
}

export function loadWaitingCounts(signal: AbortSignal): Promise<WaitingCounts> {
  return getJson<WaitingCounts>("/api/v1/waiting/counts", undefined, signal);
}
