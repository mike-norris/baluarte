import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TimesheetView } from "../api/timecapture";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const submitted = {
  id: 1,
  version: 2,
  state: "submitted" as const,
  corrects_id: null,
  correction_reason: null,
  round_minutes: 15,
  minutes: 120,
  digest: "a".repeat(64),
  submitted_at: "2026-11-30T09:00:00Z",
  decided_at: null,
  decided_as: null,
  decision_reason: null,
};

const view: TimesheetView = {
  person_id: 5,
  person: "Dev One",
  period_start: "2026-11-23",
  period_end: "2026-11-29",
  current: submitted,
  versions: [
    {
      ...submitted,
      id: 9,
      version: 1,
      state: "rejected",
      decided_at: "2026-11-29T10:00:00Z",
      decided_as: "primary",
      decision_reason: "Missing Friday",
    },
    submitted,
  ],
  lines: [
    {
      kind: "imported",
      source_id: 3,
      work_date: "2026-11-23",
      minutes: 52,
      rounded_minutes: 45,
      category: null,
      leave_type: null,
      target_kind: "issue",
      reference: "acme/web#7",
      description: null,
    },
  ],
  minutes: 52,
  rounded_minutes: 45,
  expected_minutes: 2400,
  differences: [],
  decisions: [],
  can_submit: false,
  can_correct: false,
  can_decide_as: "primary",
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("TimesheetsPage", () => {
  it("lists waiting timesheets and rejects one with a reason", async () => {
    const user = userEvent.setup();
    let rejected: unknown = null;
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/time-capture/timesheets/queue": () =>
        json([
          {
            id: 1,
            person_id: 5,
            person: "Dev One",
            period_start: "2026-11-23",
            period_end: "2026-11-29",
            version: 2,
            corrects_id: null,
            minutes: 45,
            submitted_at: "2026-11-30T09:00:00Z",
          },
        ]),
      "GET /api/v1/time-capture/timesheets?on=2026-11-23&person_id=5": () => json(view),
      "POST /api/v1/time-capture/timesheets/1/reject": (init) => {
        rejected = JSON.parse(String(init?.body));
        return json(view);
      },
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/timesheets"] });
    render(<RouterProvider router={router} />);

    expect(
      await screen.findByRole("heading", { name: "Timesheets", level: 1 }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Dev One")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Review" }));
    expect(
      await screen.findByText(/Logged in GitLab, acme\/web#7 \(rounded to 45 min\)/),
    ).toBeInTheDocument();
    // A rejection needs a reason.
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
    await user.type(screen.getByLabelText("Reason"), "Wrong project");
    await user.click(screen.getByRole("button", { name: "Reject" }));
    expect(rejected).toEqual({ reason: "Wrong project" });
    expect(await screen.findByText("Dev One's timesheet was rejected.")).toBeInTheDocument();
  });
});
