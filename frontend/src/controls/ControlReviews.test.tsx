import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ControlReview, ReviewSchedule, ReviewStanding } from "../api/controlReviews";
import type { OwnControlDetail, OwnControlVersion } from "../api/ownControls";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const person = { actor: "user:1", user_id: 1, display_name: "Ada Lovelace" };
const ada = { user_id: 1, display_name: "Ada Lovelace" };

const version: OwnControlVersion = {
  id: 5,
  version: 2,
  state: "active",
  name: "Changes are reviewed",
  description: null,
  owner: "Head of Engineering",
  accountable_user_id: 1,
  accountable: ada,
  frequency: "monthly",
  rule_types: [],
  framework_controls: [],
  status_kind: null,
  evidence_ref: null,
  review_by: null,
  retired: false,
  justification: null,
  review_required: false,
  self_approved: false,
  proposed_by: person,
  proposed_at: "2026-10-20T10:00:00Z",
  decided_by: person,
  decided_at: "2026-10-20T10:00:00Z",
  decision_note: null,
};

const control: OwnControlDetail = {
  id: 3,
  key: "CM-01",
  status: "not_covered",
  counts: { pass: 0, fail: 0, unknown: 0, excepted: 0, projects: 0 },
  version,
  pending: null,
  rules: [],
  versions: [version],
};

const november = { start: "2026-11-01", end: "2026-11-30" };
const december = { start: "2026-12-01", end: "2026-12-31" };
const january = { start: "2027-01-01", end: "2027-01-31" };
const none = { review_ids: [], assessment_ids: [] };

const schedule: ReviewSchedule = {
  control_id: 3,
  key: "CM-01",
  name: "Changes are reviewed",
  reviewed: "monthly",
  accountable: ada,
  can_review: true,
  periods: [
    { ...november, state: "overdue", ...none },
    { ...december, state: "due", ...none },
    { ...january, state: "upcoming", ...none },
  ],
  overdue: 1,
  problem: null,
  reviews: [],
};

const lateReview: ControlReview = {
  id: 11,
  period_start: november.start,
  period_end: november.end,
  outcome: "does_not_work",
  note: "Two repositories skip review",
  version: 2,
  evidence_item_ids: [],
  reviewed_by: ada,
  reviewed_at: "2026-12-22T10:00:00Z",
  late: true,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ControlReviews", () => {
  it("lets the accountable person review a missed period first", async () => {
    const user = userEvent.setup();
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/own-controls/3": () => json(control),
      "GET /api/v1/own-controls/3/reviews": () => json(schedule),
      "GET /api/v1/evidence-items?own_control=CM-01": () =>
        json({ checks_enabled: false, items: [] }),
      "POST /api/v1/own-controls/3/reviews": () =>
        json(
          {
            ...schedule,
            periods: [
              { ...november, state: "reviewed", review_ids: [11], assessment_ids: [] },
              schedule.periods[1],
              schedule.periods[2],
            ],
            overdue: 0,
            problem: lateReview,
            reviews: [lateReview],
          },
          201,
        ),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/own-controls/3"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByText("Every month, by Ada Lovelace.")).toBeInTheDocument();
    expect(screen.getByText(/One review was missed/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Review this control" }));
    const dialog = screen.getByRole("dialog", { name: "Review CM-01" });
    expect(within(dialog).getByLabelText("Period")).toHaveValue(november.start);
    await user.click(within(dialog).getByLabelText("No, it does not work"));
    expect(within(dialog).getByRole("button", { name: "Record review" })).toBeDisabled();
    await user.type(within(dialog).getByLabelText("What does not work"), lateReview.note ?? "");
    await user.click(within(dialog).getByRole("button", { name: "Record review" }));

    const post = calls.find((c) => c.init?.method === "POST");
    expect(JSON.parse(String(post?.init?.body))).toEqual({
      period_start: november.start,
      outcome: "does_not_work",
      note: "Two repositories skip review",
      evidence_item_ids: [],
    });
    expect(await screen.findByText("The owner reports a problem")).toBeInTheDocument();
    expect(screen.queryByText(/One review was missed/)).not.toBeInTheDocument();
  });

  it("shows the officer the most urgent controls first", async () => {
    const standing = (key: string, more: Partial<ReviewStanding>): ReviewStanding => ({
      control_id: key.length,
      key,
      name: `Control ${key}`,
      reviewed: "quarterly",
      accountable: ada,
      due: null,
      overdue: [],
      next: { ...january, state: "upcoming", ...none },
      last_review: null,
      problem: null,
      ...more,
    });
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/control-reviews": () =>
        json({
          today: "2026-12-22",
          controls: [
            standing("A", {}),
            standing("BB", { accountable: null }),
            standing("CCC", { overdue: [{ ...november, state: "overdue", ...none }] }),
            standing("DDDD", { problem: lateReview, last_review: lateReview }),
          ],
        }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/control-reviews"] });
    render(<RouterProvider router={router} />);

    const table = await screen.findByRole("table", { name: "Control reviews" });
    const keys = within(table)
      .getAllByRole("link")
      .map((link) => link.textContent);
    expect(keys).toEqual(["DDDD", "CCC", "BB", "A"]);
    expect(within(table).getByText("No one to ask")).toBeInTheDocument();
    expect(within(table).getByText("1 overdue")).toBeInTheDocument();
    expect(within(table).getByText("Owner reports a problem")).toBeInTheDocument();
    expect(within(table).getAllByText("Next due by 2027-01-31")).toHaveLength(2);
  });
});
