import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ReportCell, ReportDefinition, ReportResult } from "../api/reporting";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const manager: CurrentUser = {
  ...analyst,
  roles: ["manager"],
  permissions: [...analyst.permissions, "time:read", "portfolio:costs"],
};
const day = `${new Date().toISOString().slice(0, 7)}-01`;
const window = `since=${day}&until=${day}`;

const cost: ReportDefinition = {
  key: "cost",
  title: "Labor cost",
  description: "Approved time priced and classified.",
  dimensions: [
    {
      key: "department",
      label: "Department",
      description: "On the work date.",
      personal: false,
      overlapping: false,
    },
  ],
  measures: [
    { key: "hours", label: "Hours", unit: "hours", formula: "Sum of hours.", money: false },
    {
      key: "provisional",
      label: "Provisional",
      unit: "money",
      formula: "Sum of pending line amounts.",
      money: true,
    },
  ],
  sources: ["Closed months: frozen lines."],
  limitations: ["Open months are provisional."],
};

function cell(hours: string, provisional: string | null): ReportCell {
  return {
    measures: { hours, provisional },
    people: provisional === null ? 1 : 4,
    lines: 2,
    withheld: provisional === null,
  };
}

function result(groups: ReportResult["groups"], groupBy: string[]): ReportResult {
  return {
    definition: cost,
    since: day,
    until: day,
    months: [day],
    currency: "USD",
    group_by: groupBy,
    filters: {},
    coverage: [{ month: day, source: "calculated", lines: 6, submitted: 1, unpriced_lines: 0 }],
    groups,
    total: cell("6.5", "650.00"),
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ReportsPage", () => {
  it("groups a report, shows how it is calculated and drills down to the lines", async () => {
    const user = userEvent.setup();
    const ops = { dimension: "department", key: "department:2", label: "OPS · Ops" };
    mockApi({
      "GET /api/v1/auth/me": () => json(manager),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/reports": () => json([cost]),
      [`GET /api/v1/reports/cost?${window}`]: () => json(result([], [])),
      [`GET /api/v1/reports/cost?${window}&group_by=department`]: () =>
        json(result([{ keys: [ops], figures: cell("0.5", null) }], ["department"])),
      [`GET /api/v1/reports/cost/lines?${window}&filter=department%3Adepartment%3A2`]: () =>
        json({
          filters: { department: "department:2" },
          truncated: false,
          lines: [
            {
              line_key: null,
              timesheet_line_id: null,
              work_date: day,
              person_id: null,
              person: null,
              hours: "0.5000",
              detail: { project: "acme/ops", state: "provisional" },
            },
          ],
        }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/reports"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByRole("heading", { name: "Reports", level: 1 })).toBeInTheDocument();
    expect(await screen.findByText("650.00 USD")).toBeInTheDocument();
    expect(screen.getByText(/1 timesheets waiting for approval/)).toBeInTheDocument();
    expect(screen.getByText("Sum of pending line amounts.")).toBeInTheDocument();

    await user.selectOptions(screen.getByLabelText("Group by"), "department");
    expect(await screen.findByText("OPS · Ops")).toBeInTheDocument();
    const row = screen.getByText("OPS · Ops").closest("tr");
    if (!row) throw new Error("no row");
    expect(within(row).getByText("Withheld", { selector: "td" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Lines behind OPS · Ops" }));
    const lines = await screen.findByRole("region", { name: "Lines behind OPS · Ops" });
    expect(within(lines).getByText("acme/ops")).toBeInTheDocument();
    expect(within(lines).getByText("Not shown")).toBeInTheDocument();
  });
});
