import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { HOME_VIEW_KEY, chooseView, rankFindings, viewsFor, weekStart } from "./views";

function finding(id: number, severity: string, extra: object = {}) {
  return {
    id,
    severity,
    rule_id: `rule-${String(id)}`,
    project: { id, path: `team/project-${String(id)}` },
    state: "open",
    ...extra,
  };
}

describe("home views", () => {
  it("gives everyone My week and each role its own home", () => {
    expect(viewsFor([]).map((v) => v.id)).toEqual(["week"]);
    expect(viewsFor(["analyst"]).map((v) => v.id)).toEqual(["week", "fix"]);
    expect(viewsFor(["finance", "auditor"]).map((v) => v.id)).toEqual(["week", "audit", "close"]);
    expect(viewsFor(["admin"]).map((v) => v.id)).toEqual([
      "week",
      "team",
      "fix",
      "audit",
      "health",
    ]);
  });

  it("opens the home asked for, else the last chosen, else the first role's", () => {
    const views = viewsFor(["analyst"]);
    expect(chooseView(views, "week", "fix")).toBe("week");
    expect(chooseView(views, null, "week")).toBe("week");
    expect(chooseView(views, "close", null)).toBe("fix");
    expect(chooseView(viewsFor([]), null, null)).toBe("week");
  });

  it("starts the week on Monday", () => {
    expect(weekStart(new Date(2026, 11, 17))).toBe("2026-12-14");
    expect(weekStart(new Date(2026, 11, 14))).toBe("2026-12-14");
    expect(weekStart(new Date(2026, 11, 20))).toBe("2026-12-14");
  });

  it("ranks overdue first, then severity, then the nearest deadline", () => {
    const ranked = rankFindings([
      finding(1, "low"),
      finding(2, "high", { due_on: "2027-02-01" }),
      finding(3, "medium", { overdue: true }),
      finding(4, "high", { due_on: "2027-01-01" }),
      finding(5, "critical"),
    ]);
    expect(ranked.map((f) => f.id)).toEqual([3, 5, 4, 2, 1]);
  });
});

describe("home page", () => {
  beforeEach(() => {
    localStorage.clear();
    mockApi({
      "GET /api/v1/auth/me": () => json({ ...analyst, roles: ["analyst"] }),
      "GET /api/v1/findings?state=open&limit=50": () =>
        json({
          items: [finding(7, "low"), finding(8, "critical", { overdue: true })],
          next_after_id: null,
        }),
      "GET /api/v1/findings?state=open&owner=me&limit=50": () =>
        json({ items: [finding(8, "critical")], next_after_id: null }),
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("opens an analyst on the fix queue, most urgent first", async () => {
    const router = createMemoryRouter(routes, { initialEntries: ["/"] });
    render(<RouterProvider router={router} />);

    const queue = await screen.findByRole("region", { name: "Fix these next" });
    const items = await within(queue).findAllByRole("listitem");
    expect(items.map((item) => item.textContent)).toEqual([
      "rule-8 on team/project-8 · Critical · overdue",
      "rule-7 on team/project-7 · Low",
    ]);
    const homes = screen.getByRole("navigation", { name: "Your homes" });
    expect(within(homes).getByRole("link", { name: "Fix queue" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("remembers the home chosen last", async () => {
    const user = userEvent.setup();
    const router = createMemoryRouter(routes, { initialEntries: ["/"] });
    render(<RouterProvider router={router} />);

    const homes = await screen.findByRole("navigation", { name: "Your homes" });
    await user.click(within(homes).getByRole("link", { name: "My week" }));
    expect(localStorage.getItem(HOME_VIEW_KEY)).toBe("week");
    expect(router.state.location.search).toBe("?view=week");
  });
});
