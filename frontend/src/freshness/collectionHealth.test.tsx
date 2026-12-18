import { render, screen, within } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CollectionAlert, FreshnessReport, Population } from "../api/gitlab";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const ME = "GET /api/v1/auth/me";
const FRESHNESS = "GET /api/v1/gitlab/freshness";
const RUNS = "GET /api/v1/evaluations/runs?limit=100";
const OPEN = "GET /api/v1/findings?state=open&limit=200";
const PROJECTS = "GET /api/v1/gitlab/projects?limit=100";

const admin: CurrentUser = {
  ...analyst,
  roles: ["admin"],
  permissions: [...analyst.permissions, "settings:manage"],
};

const stopped: CollectionAlert = {
  reason: "overdue",
  kinds: ["capabilities", "groups", "projects"],
  consecutive_failures: 0,
  failing_since: null,
  last_success_at: "2026-10-31T18:00:50Z",
  last_error: null,
  last_run_at: "2026-10-31T18:00:50Z",
  message: "No GitLab collection has run since 2026-10-31T18:00:50+00:00.",
};

const member: Population = {
  basis: "token_visibility",
  token_username: "auditor",
  is_admin: false,
  statement:
    "Inventory covers only the groups and projects visible to auditor. auditor is not a GitLab " +
    "administrator, so projects this account cannot see are not included and are not checked.",
};

const instanceAdmin: Population = {
  basis: "instance",
  token_username: "root",
  is_admin: true,
  statement: "Inventory covers every group and project on the instance.",
};

function api(report: FreshnessReport, user: CurrentUser = analyst) {
  return mockApi({
    [ME]: () => json(user),
    [FRESHNESS]: () => json(report),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    [RUNS]: () => json({ items: [], next_before_id: null }),
    [OPEN]: () => json({ items: [], next_after_id: null }),
    [PROJECTS]: () => json({ items: [], next_after_id: null }),
  });
}

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  return router;
}

describe("collection health in the attention strip", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("tells an administrator when the worker has stopped", async () => {
    api(freshness({ alert: stopped }), admin);
    renderAt("/posture");

    await screen.findByText(/Baluarte's worker has not collected since/);
    const alert = screen.getByRole("region", { name: "Needs your attention" });
    expect(alert).toHaveTextContent("Check that Baluarte's worker is running.");
    expect(within(alert).getByRole("link", { name: "Connections" })).toHaveAttribute(
      "href",
      "/connections",
    );
  });

  it("shows nothing to other roles", async () => {
    api(freshness({ alert: stopped, population: member }));
    renderAt("/inventory");

    expect(await screen.findByLabelText("Inventory coverage")).toBeInTheDocument();
    expect(screen.queryByText(/worker has not collected/)).not.toBeInTheDocument();
  });

  it("says nothing when GitLab cannot be reached", async () => {
    api(freshness({ status: "failed", alert: null, population: member }), admin);
    renderAt("/posture");

    expect(await screen.findByLabelText("Inventory coverage")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Needs your attention" })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("inventory population", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it.each([
    ["/posture", member],
    ["/inventory", member],
    ["/posture", instanceAdmin],
    ["/inventory", instanceAdmin],
  ])("states the population on %s", async (path, population) => {
    api(freshness({ population }));
    renderAt(path);

    expect(await screen.findByLabelText("Inventory coverage")).toHaveTextContent(
      population.statement,
    );
  });
});
