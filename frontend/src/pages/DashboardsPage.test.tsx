import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Dashboard, DashboardMetric } from "../api/dashboards";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";
import { shown } from "./DashboardsPage";

const today = new Date();
const until = today.toISOString().slice(0, 10);
const start = new Date(today);
start.setUTCDate(start.getUTCDate() - 77);
const since = start.toISOString().slice(0, 10);
const window = `since=${since}&until=${until}`;

function metric(
  key: string,
  unit: DashboardMetric["unit"],
  value: number | null,
  reason: string | null = null,
): DashboardMetric {
  return {
    key,
    label: key === "deployment_frequency" ? "Deployment frequency" : "Lead time for changes",
    unit,
    formula: `${key} formula`,
    value,
    detail: unit === "hours" && value !== null ? { median: value, p85: 80, samples: 4 } : {},
    available: reason === null,
    reason,
  };
}

function delivery(groupBy: string | null): Dashboard {
  const metrics = [
    metric("deployment_frequency", "per_week", 1.5),
    metric("lead_time", "hours", null, "No deployment deployed a recorded change's commit."),
  ];
  return {
    name: "delivery",
    since,
    until,
    weeks: [since],
    group_by: groupBy,
    total: {
      key: "all",
      label: "All",
      metrics,
      weeks: [{ week: since, deployment_frequency: 3, lead_time: null }],
    },
    groups: groupBy ? [{ key: "project:1", label: "acme/web", metrics, weeks: [] }] : [],
    notes: ["Incidents are not linked to deployments."],
    extra: {},
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("DashboardsPage", () => {
  it("shows available figures, explains unavailable ones and lists what a figure counts", async () => {
    const user = userEvent.setup();
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      [`GET /api/v1/reports/dashboards/delivery?${window}`]: () => json(delivery(null)),
      [`GET /api/v1/reports/dashboards/delivery?${window}&group_by=project`]: () =>
        json(delivery("project")),
      [`GET /api/v1/reports/dashboards/delivery/items?${window}&group=all&metric=deployment_frequency`]:
        () =>
          json({
            truncated: false,
            items: [
              {
                kind: "deployment",
                id: 7,
                project: "acme/web",
                label: "acme/web deployment 11 (abcdef12)",
                at: `${since}T10:00:00+00:00`,
                figure: "deployments",
              },
            ],
          }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/dashboards"] });
    render(<RouterProvider router={router} />);

    const tiles = await screen.findByRole("list", { name: "Figures for the window" });
    expect(within(tiles).getByText("1.50 / week")).toBeInTheDocument();
    expect(within(tiles).getByText("Unavailable")).toBeInTheDocument();
    expect(
      within(tiles).getByText(/No deployment deployed a recorded change's commit/),
    ).toBeInTheDocument();

    await user.click(within(tiles).getByRole("button", { name: "List items" }));
    const items = await screen.findByRole("region", { name: "Deployment frequency: All" });
    expect(await within(items).findByText("acme/web deployment 11 (abcdef12)")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Group by"), "project");
    const groups = await screen.findByRole("region", { name: "By project" });
    expect(within(groups).getByText("acme/web")).toBeInTheDocument();
  });

  it("formats figures by unit", () => {
    expect(shown("percent", 66.66)).toBe("66.7%");
    expect(shown("hours", 38)).toBe("38.0 h");
    expect(shown("count", null)).toBe("—");
  });
});
