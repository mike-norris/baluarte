import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi, type Call } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

type Item = {
  kind: string;
  id: number;
  title: string;
  proposed_by: { user_id: number | null; display_name: string | null };
  proposed_at: string;
  expires_at: string | null;
  can_decide: boolean;
  framework?: string | null;
  control_id?: string | null;
};

function item(
  kind: string,
  id: number,
  title: string,
  by: number,
  extra: Partial<Item> = {},
): Item {
  return {
    kind,
    id,
    title,
    proposed_by: { user_id: by, display_name: by === 1 ? "Ada Lovelace" : "Grace Hopper" },
    proposed_at: "2026-11-13T10:00:00Z",
    expires_at: "2099-11-14T10:00:00Z",
    can_decide: by !== 1,
    ...extra,
  };
}

type Queue = { items: Item[]; partial: string[] };

function task(kind: string, title: string, extra: Record<string, unknown> = {}) {
  return {
    kind,
    id: null,
    title,
    since: "2026-11-30",
    due_on: null,
    overdue: false,
    period_start: null,
    ...extra,
  };
}

/** Serves the review queue and the waiting list made from it (the items the user may decide). */
function serve(queue: Queue, tasks: unknown[] = [], user: CurrentUser = analyst): Call[] {
  const decisions = queue.items.filter((entry) => entry.can_decide);
  const counts = {
    total: decisions.length + tasks.length,
    overdue: tasks.filter((entry) => (entry as { overdue: boolean }).overdue).length,
  };
  return mockApi({
    "GET /api/v1/auth/me": () => json(user),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    "GET /api/v1/reviews": () => json(queue),
    "GET /api/v1/waiting": () => json({ decisions, tasks, partial: queue.partial, counts }),
    "GET /api/v1/waiting/counts": () => json(counts),
  });
}

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  return router;
}

describe("waiting for you", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists what the user may decide, and what they proposed under its own tab", async () => {
    const calls = serve({
      items: [
        item("label_plan", 4, "Label plan 4: 12 steps", 2),
        item("issue_plan", 9, "Issue plan 9: 12 steps", 1),
        item("mapping_change", 3, "SOC2 CC8.1", 2, {
          expires_at: null,
          framework: "soc2",
          control_id: "CC8.1",
        }),
      ],
      partial: [],
    });
    const user = userEvent.setup();
    renderAt("/reviews");

    const waiting = await screen.findByRole("table", { name: "Decisions waiting for you" });
    expect(screen.getByText("2 decisions.")).toBeInTheDocument();
    const rows = within(waiting).getAllByRole("row");
    expect(rows).toHaveLength(3);
    expect(
      within(rows[1] as HTMLElement).getByRole("link", { name: "Label plan 4: 12 steps" }),
    ).toHaveAttribute("href", "/labels/plans/4");
    expect(
      within(rows[1] as HTMLElement).getByRole("link", {
        name: "Approve or reject: Label plan 4: 12 steps",
      }),
    ).toHaveAttribute("href", "/labels/plans/4");
    expect(rows[1]).toHaveTextContent("Grace Hopper");
    expect(within(waiting).getByRole("link", { name: "SOC2 CC8.1" })).toHaveAttribute(
      "href",
      "/controls/soc2/CC8.1",
    );

    await user.click(screen.getByRole("link", { name: "Proposed by you" }));
    const mine = await screen.findByRole("table", { name: "Proposed by you" });
    expect(within(mine).getByRole("link", { name: "Issue plan 9: 12 steps" })).toHaveAttribute(
      "href",
      "/time/issue-plans/9",
    );
    // One request for the waiting list, one for the queue of the user's own proposals.
    expect(calls.filter((call) => call.url === "/api/v1/waiting")).toHaveLength(1);
    expect(calls.filter((call) => call.url.startsWith("/api/v1/reviews"))).toHaveLength(1);
  });

  it("says when nothing is waiting", async () => {
    serve({ items: [item("label_plan", 4, "Label plan 4: 12 steps", 1)], partial: [] });
    renderAt("/reviews");
    expect(await screen.findByText("Nothing is waiting for you")).toBeInTheDocument();
  });

  it("puts the user's tasks first, overdue ones in red with the action named", async () => {
    const user = userEvent.setup();
    serve({ items: [item("timesheet", 7, "Dana Kim: Nov 23 to Nov 29", 2)], partial: [] }, [
      task("timesheet_missing", "Submit your timesheet for Nov 16 to Nov 22", {
        due_on: "2026-11-24",
        overdue: true,
        period_start: "2026-11-16",
      }),
      task("finding_due", "gitlab.branch.default_protected on acme/api", {
        id: 12,
        due_on: "2099-01-01",
      }),
    ]);
    renderAt("/reviews");

    const tasks = await screen.findByRole("table", { name: "Your tasks: Overdue" });
    const later = screen.getByRole("table", { name: "Your tasks: Later" });
    expect(screen.getByText("1 decision and 2 tasks, 1 overdue.")).toBeInTheDocument();
    const submit = within(tasks).getByRole("link", {
      name: "Submit: Submit your timesheet for Nov 16 to Nov 22",
    });
    expect(submit).toHaveAttribute("href", "/my-time");
    expect(submit).toHaveClass("btn-danger");
    expect(within(tasks).getByText("Overdue since 2026-11-24")).toBeInTheDocument();
    expect(
      within(later).getByRole("link", { name: "gitlab.branch.default_protected on acme/api" }),
    ).toHaveAttribute("href", "/findings/12");
    expect(
      within(screen.getByRole("table", { name: "Decisions waiting for you" })).getByRole("link", {
        name: "Dana Kim: Nov 23 to Nov 29",
      }),
    ).toHaveAttribute("href", "/timesheets?open=7");

    // j and k move through the rows, landing on each row's action.
    await user.keyboard("j");
    expect(document.activeElement).toHaveTextContent("Submit");
    await user.keyboard("j");
    expect(document.activeElement).toHaveAccessibleName(
      "gitlab.branch.default_protected on acme/api",
    );
    await user.keyboard("k");
    expect(document.activeElement).toHaveTextContent("Submit");
  });

  it("sends an exclusion from monitoring to the changes page, where it is decided", async () => {
    serve({
      items: [item("scope_exclusion", 5, "Stop monitoring acme/legacy", 2, { expires_at: null })],
      partial: [],
    });
    renderAt("/reviews");
    expect(
      await screen.findByRole("link", { name: "Stop monitoring acme/legacy" }),
    ).toHaveAttribute("href", "/governance/changes");
  });

  it("says which kinds have more waiting than it shows", async () => {
    serve({ items: [item("exception", 2, "Base r1 on acme/api", 2)], partial: ["exception"] });
    renderAt("/reviews");
    expect(
      await screen.findByText(/More are waiting than shown here for: exception\./),
    ).toBeInTheDocument();
  });

  it("counts what is waiting beside the menu entry and in the dashboard's first card", async () => {
    serve({ items: [item("label_plan", 4, "Label plan 4: 12 steps", 2)], partial: [] }, [
      task("period_close", "Close November 2026", { overdue: true, due_on: "2026-12-01" }),
    ]);
    renderAt("/posture");

    expect(
      await screen.findByRole("heading", { name: "2 things are waiting for you" }),
    ).toBeInTheDocument();
    expect(screen.getByText("1 overdue")).toBeInTheDocument();
    expect(screen.getAllByText("2 waiting, 1 overdue").length).toBeGreaterThan(0);
    expect(screen.getByText("1 thing waiting for you is overdue.")).toBeInTheDocument();
  });
});
