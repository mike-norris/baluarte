import { describe, expect, it } from "vitest";

import type { EvaluationRun } from "../api/evaluations";
import { passSeries, passShare, weekDelta } from "./trend";

function run(id: number, finished: string, pass: number, fail: number): EvaluationRun {
  return {
    id,
    status: "succeeded",
    started_at: finished,
    finished_at: finished,
    projects: 3,
    counts: { outcomes: { pass, fail } },
    error: null,
  };
}

// Newest first, as the API lists them.
const runs = [
  run(4, "2026-12-15T10:00:00Z", 80, 20),
  run(3, "2026-12-10T10:00:00Z", 75, 25),
  run(2, "2026-12-08T10:00:00Z", 70, 30),
  { ...run(9, "2026-12-07T10:00:00Z", 0, 0), status: "failed" as const },
  run(1, "2026-12-01T10:00:00Z", 60, 40),
];

describe("posture trend", () => {
  it("reads each run's share passed, oldest first, skipping failed runs", () => {
    expect(passShare(runs[0] as EvaluationRun)).toBe(80);
    expect(passSeries(runs)).toEqual([60, 70, 75, 80]);
    expect(passSeries(runs, 2)).toEqual([75, 80]);
  });

  it("compares with the latest run a week or more earlier", () => {
    expect(weekDelta(runs)).toBe("▲ 10 points vs a week ago");
    expect(weekDelta([run(5, "2026-12-15T10:00:00Z", 50, 50), ...runs.slice(1)])).toBe(
      "▼ 20 points vs a week ago",
    );
    expect(weekDelta(runs.slice(0, 2))).toBeNull();
  });
});
