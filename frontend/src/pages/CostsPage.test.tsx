import { render, screen, within } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { monthOf, type Costs, type CostTotals } from "../api/costs";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const finance: CurrentUser = {
  ...analyst,
  roles: ["finance"],
  permissions: [...analyst.permissions, "costs:read"],
};

const totals: CostTotals = {
  lines: 2,
  hours: "3.0000",
  unpriced_hours: "1.0000",
  actual: "216.00",
  capex: "216.00",
  opex: "0.00",
  provisional: "0",
  unpriced_reasons: { no_rate: 1 },
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("CostsPage", () => {
  it("shows totals, people and priced lines for the month", async () => {
    const { since, until } = monthOf(new Date().toISOString().slice(0, 10));
    const body: Costs = {
      since: "2026-11-01",
      until: "2026-11-30",
      reporting_currency: "USD",
      closed_through: null,
      leave_hours: "8.0000",
      totals,
      people: [{ person_id: 1, person: "Dev", totals }],
      lines: [
        {
          line_id: 1,
          timesheet_id: 1,
          timesheet_version: 1,
          line_digest: "a".repeat(64),
          person_id: 1,
          work_date: "2026-11-02",
          minutes: 120,
          hours: "2.0000",
          category: "development",
          reference: "acme/web#3",
          state: "actual",
          reason: null,
          rate_id: 1,
          rate_kind: "contractor",
          hourly_amount: "80.0000",
          rate_currency: "EUR",
          loaded_factor: "1.2500",
          amount: "200.00",
          exchange_rate_id: 1,
          exchange_rate: "1.0800000000",
          reporting_amount: "216.00",
          classification: "capex",
          capex_percent: 100,
          classified_by: "epic_label",
          classification_id: null,
          policy_version_id: 1,
          label_map_version_id: 2,
          label_source: "epic_label",
          labels: ["Build"],
          phase: null,
          capex: "216.00",
          opex: "0.00",
        },
      ],
    };
    mockApi({
      "GET /api/v1/auth/me": () => json(finance),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      [`GET /api/v1/finance/costs?since=${since}&until=${until}`]: () => json(body),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/costs"] });
    render(<RouterProvider router={router} />);

    expect(
      await screen.findByRole("heading", { name: "Labor cost", level: 1 }),
    ).toBeInTheDocument();
    const summary = await screen.findByRole("region", { name: "2026-11-01 to 2026-11-30" });
    expect(within(summary).getByText(/216 USD: CapEx 216, OpEx 0/)).toBeInTheDocument();
    expect(
      within(summary).getByText(/1 lines: no rate for the person that day/),
    ).toBeInTheDocument();
    expect(within(summary).getByText(/Leave \(8 h\) is not priced/)).toBeInTheDocument();
    const lines = screen.getByRole("region", { name: "Lines" });
    expect(within(lines).getByText("80 EUR × 1.25")).toBeInTheDocument();
    expect(within(lines).getByText("CapEx (by its epic's label: Build)")).toBeInTheDocument();
    expect(within(lines).getByText("Actual")).toBeInTheDocument();
  });
});
