import { outcomes, type EvaluationRun } from "../api/evaluations";

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

/** The share of a run's rule results that passed, 0–100, or null with no results. */
export function passShare(run: EvaluationRun): number | null {
  const counts = run.counts.outcomes ?? {};
  const total = outcomes.reduce((sum, outcome) => sum + (counts[outcome] ?? 0), 0);
  return total > 0 ? ((counts.pass ?? 0) * 100) / total : null;
}

function succeeded(runs: readonly EvaluationRun[]): EvaluationRun[] {
  return runs.filter((run) => run.status === "succeeded" && run.finished_at !== null);
}

/** Pass shares of the latest successful runs (given newest first), oldest first. */
export function passSeries(runs: readonly EvaluationRun[], last = 12): number[] {
  return succeeded(runs)
    .slice(0, last)
    .map(passShare)
    .filter((share): share is number => share !== null)
    .reverse();
}

/** "▲ 2.5 points vs a week ago", against the latest run that finished a week or more earlier. */
export function weekDelta(runs: readonly EvaluationRun[]): string | null {
  const done = succeeded(runs);
  const latest = done[0];
  if (!latest?.finished_at) return null;
  const cutoff = Date.parse(latest.finished_at) - WEEK_MS;
  const before = done.find((run) => run.finished_at && Date.parse(run.finished_at) <= cutoff);
  const now = passShare(latest);
  const then = before ? passShare(before) : null;
  if (now === null || then === null) return null;
  const change = Math.round((now - then) * 10) / 10;
  if (change === 0) return "No change vs a week ago";
  return `${change > 0 ? "▲" : "▼"} ${String(Math.abs(change))} points vs a week ago`;
}
