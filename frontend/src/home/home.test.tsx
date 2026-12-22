import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { LAST_VISIT_KEY } from "./Habits";
import {
  HOME_VIEW_KEY,
  chooseView,
  rankFindings,
  rankRequests,
  viewsFor,
  weekStart,
} from "./views";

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
      "compliance",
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

  it("asks for the most severe change first, then the one that clears most", () => {
    const ranked = rankRequests([
      { key: "a", severity: "low", finding_count: 9 },
      { key: "b", severity: "high", finding_count: 1 },
      { key: "c", severity: "high", finding_count: 4 },
    ]);
    expect(ranked.map((r) => r.key)).toEqual(["c", "b", "a"]);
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

  it("says what changed since the last visit, and records this one", async () => {
    localStorage.setItem(LAST_VISIT_KEY, "2026-12-01T00:00:00Z");
    vi.unstubAllGlobals();
    mockApi({
      "GET /api/v1/auth/me": () => json({ ...analyst, roles: ["analyst"] }),
      "GET /api/v1/findings?state=open&limit=50": () =>
        json({
          items: [
            finding(7, "low", { first_seen_at: "2026-12-02T00:00:00Z" }),
            finding(8, "high", { first_seen_at: "2026-11-02T00:00:00Z" }),
          ],
          next_after_id: null,
        }),
      "GET /api/v1/findings?state=resolved&limit=50": () =>
        json({
          items: [finding(3, "low", { resolved_at: "2026-12-03T00:00:00Z" })],
          next_after_id: null,
        }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/"] });
    render(<RouterProvider router={router} />);

    const since = await screen.findByRole("region", { name: "Since your last visit" });
    expect(within(since).getByRole("link", { name: "1 new finding" })).toBeInTheDocument();
    expect(within(since).getByRole("link", { name: "1 fixed" })).toBeInTheDocument();
    expect(localStorage.getItem(LAST_VISIT_KEY)).not.toBe("2026-12-01T00:00:00Z");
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

function request(key: string, severity: string, saved: object | null = null) {
  return {
    key,
    change: `Change ${key}`,
    who: "group_owner",
    who_scope: "tidewater",
    who_text: "Owners of tidewater",
    kind: "setting",
    severity,
    baluarte_fix: false,
    finding_count: 2,
    clears_on: null,
    places: [],
    saved,
  };
}

function control(id: number, key: string, status: string) {
  return {
    id,
    key,
    status,
    counts: { pass: 0, fail: 0, unknown: 0, excepted: 0, projects: 0 },
    version: { name: `Control ${key}` },
    pending: null,
  };
}

describe("compliance home", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    localStorage.clear();
  });

  it("opens an administrator on their controls and the changes to ask for", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json({ ...analyst, roles: ["admin"] }),
      "GET /api/v1/own-controls": () =>
        json({
          evaluation_run_id: 1,
          review_required: false,
          controls: [
            control(1, "CM-01", "not_met"),
            control(2, "AC-03", "met"),
            control(3, "HR-02", "manual"),
            control(4, "XX-09", "not_applicable"),
          ],
        }),
      "GET /api/v1/change-requests": () =>
        json({
          cannot_tell: 0,
          items: [
            request("low", "low"),
            request("high", "high"),
            request("sent", "critical", {
              id: 5,
              state: "sent",
              sent_via: "gitlab_issue",
              sent_at: new Date().toISOString(),
              issue_url: null,
              new_findings: 0,
              suggested_project: null,
            }),
            { ...request("fine", "high"), kind: "not_a_problem" },
          ],
        }),
      "GET /api/v1/change-requests/saved?state=done": () =>
        json({ items: [{ id: 9, change: "Change done", done_at: new Date().toISOString() }] }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/"] });
    render(<RouterProvider router={router} />);

    const met = await screen.findByRole("link", { name: /Our controls met/ });
    expect(await within(met).findByText("2 of 3")).toBeInTheDocument();
    const notMet = await screen.findByRole("region", { name: "Controls not met" });
    expect(
      await within(notMet).findByRole("link", { name: "CM-01 Control CM-01" }),
    ).toHaveAttribute("href", "/own-controls/1");
    const next = screen.getByRole("region", { name: "Ask for these next" });
    const asks = await within(next).findAllByRole("listitem");
    expect(asks.map((item) => item.textContent)).toEqual([
      "Change high · Owners of tidewater · clears 2 findings",
      "Change low · Owners of tidewater · clears 2 findings",
    ]);
    const sent = await screen.findByRole("region", { name: "Requests you sent" });
    expect(within(sent).getByText(/sent as a GitLab issue/)).toBeInTheDocument();
    expect(within(sent).getByText("Change done")).toBeInTheDocument();
  });
});
