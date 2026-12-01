import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Reconciliation, Sums } from "../api/reconciliation";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const finance: CurrentUser = {
  ...analyst,
  roles: ["finance"],
  permissions: [...analyst.permissions, "costs:read", "costs:export"],
};

const sums = (amount: string, capex: string): Sums => ({
  lines: 1,
  hours: "2.0000",
  amount,
  capex,
  opex: "0",
  provisional: "0",
  unpriced_hours: "0",
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ReconciliationPage", () => {
  it("shows both views agreeing, the export link and a group's lines", async () => {
    const month = new Date().toISOString().slice(0, 7);
    const body: Reconciliation = {
      month,
      source: "closed",
      close_id: 1,
      reporting_currency: "USD",
      totals: sums("200.00", "200.00"),
      by_person: [
        { key: "person:1", label: "Dev", totals: sums("200.00", "200.00"), line_keys: ["k"] },
      ],
      by_work: [
        {
          key: "project:1:epic:4:5",
          label: "acme/web, epic acme&5",
          totals: sums("200.00", "200.00"),
          line_keys: ["k"],
        },
      ],
      difference: { lines: "0", hours: "0", amount: "0" },
      lines: [
        {
          line_key: "k",
          person_id: 1,
          work_date: `${month}-02`,
          hours: "2.0000",
          reference: "acme/web#3",
          category: "development",
          state: "actual",
          reporting_amount: "200.00",
          capex: "200.00",
          opex: "0.00",
          timesheet_id: 7,
          timesheet_version: 1,
          rate_id: 3,
          exchange_rate_id: null,
          classification_id: 9,
          policy_version_id: 2,
        },
      ],
      adjustments: [],
      outstanding: [],
      missing: [],
      pending_approvals: 1,
    };
    mockApi({
      "GET /api/v1/auth/me": () => json(finance),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      [`GET /api/v1/finance/reconciliation?month=${month}`]: () => json(body),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/reconciliation"] });
    render(<RouterProvider router={router} />);

    expect(
      await screen.findByText("By person and by work agree: the difference is zero."),
    ).toBeInTheDocument();
    expect(screen.getByText("1 timesheets waiting for approval")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download CSV and JSON Lines" })).toHaveAttribute(
      "href",
      `/api/v1/finance/exports?month=${month}`,
    );
    const work = screen.getByRole("region", { name: "By project and epic" });
    await userEvent.click(within(work).getByRole("button", { name: "acme/web, epic acme&5" }));
    const lines = screen.getByRole("region", { name: "Lines for acme/web, epic acme&5" });
    expect(
      within(lines).getByText(/timesheet 7 v1, rate 3, classification 9, policy version 2/),
    ).toBeInTheDocument();
  });
});
