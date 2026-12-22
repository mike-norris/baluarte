import { describe, expect, it } from "vitest";

import type { ReviewStanding } from "../api/controlReviews";
import { reviewAttention } from "./Homes";

const ada = { user_id: 1, display_name: "Ada Lovelace" };
const period = (start: string, end: string, state: "due" | "overdue") => ({
  start,
  end,
  state,
  review_ids: [],
  assessment_ids: [],
});

function row(key: string, more: Partial<ReviewStanding>): ReviewStanding {
  return {
    control_id: key.length,
    key,
    name: key,
    reviewed: "quarterly",
    accountable: ada,
    due: null,
    overdue: [],
    next: null,
    last_review: null,
    problem: null,
    ...more,
  };
}

describe("reviewAttention", () => {
  it("lists problems, then missed reviews, then no one to ask, then due ones", () => {
    const review = {
      id: 1,
      period_start: "2026-10-01",
      period_end: "2026-12-31",
      outcome: "does_not_work" as const,
      note: "Broken",
      version: 1,
      evidence_item_ids: [],
      reviewed_by: ada,
      reviewed_at: "2026-12-20T10:00:00Z",
      late: false,
    };
    const needs = reviewAttention([
      row("D", { due: period("2026-12-01", "2026-12-31", "due") }),
      row("NOBODY", { accountable: null }),
      row("FINE", {}),
      row("MM", {
        overdue: [
          period("2026-10-01", "2026-10-31", "overdue"),
          period("2026-11-01", "2026-11-30", "overdue"),
        ],
      }),
      row("PROBLEM", { problem: review }),
      row("UNSCHEDULED", { reviewed: null, accountable: null }),
    ]);

    expect(needs.map(({ row: r, need }) => [r.key, need])).toEqual([
      ["PROBLEM", "owner reports a problem"],
      ["MM", "2 reviews missed"],
      ["NOBODY", "no one to ask"],
      ["D", "due by 2026-12-31"],
    ]);
  });
});
