import { render, screen, within } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Periods } from "../api/periods";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const finance: CurrentUser = {
  ...analyst,
  roles: ["finance"],
  permissions: [...analyst.permissions, "costs:read", "periods:close"],
};

const actor = { actor: "user:2", user_id: 2, display_name: "Money" };

const periods: Periods = {
  next_month: "2026-12",
  closes: [
    {
      id: 1,
      month: "2026-11",
      reporting_currency: "USD",
      totals: {
        hours: "3.5000",
        actual: "300.00",
        capex: "200.00",
        opex: "100.00",
        provisional: "50.00",
        unpriced_hours: "0",
        outstanding: [],
      },
      lines: 3,
      adjustments: 0,
      digest: "a".repeat(64),
      note: null,
      closed_by: actor,
      closed_at: "2026-12-01T10:00:00Z",
      reopened_by: null,
      reopened_at: null,
      reopen_reason: null,
    },
  ],
  pending_adjustments: [
    {
      id: null,
      close_id: null,
      month: "2026-11",
      line_key: "1:native:1:2026-11-23",
      kind: "changed",
      person_id: 1,
      work_date: "2026-11-23",
      reference: "acme/ops",
      category: "development",
      previous_line_id: 2,
      previous_state: "provisional",
      state: "actual",
      hours_delta: "0",
      amount_delta: "0",
      capex_delta: "0",
      opex_delta: "100.00",
      provisional_delta: "-100.00",
    },
  ],
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("PeriodsPage", () => {
  it("shows closes, the next month to close and changes waiting to be posted", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(finance),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/finance/periods": () => json(periods),
      "GET /api/v1/finance/costs*": () =>
        json({
          since: "2026-12-01",
          until: "2026-12-31",
          reporting_currency: "USD",
          closed_through: "2026-11",
          leave_hours: "0",
          totals: {
            lines: 4,
            hours: "10",
            unpriced_hours: "2",
            actual: "500.00",
            capex: "300.00",
            opex: "200.00",
            provisional: "0",
            unpriced_reasons: { no_rate: 1 },
          },
          people: [],
          lines: [],
        }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/closing"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByRole("heading", { name: "Closing", level: 1 })).toBeInTheDocument();
    expect(await screen.findByLabelText("Month")).toHaveValue("2026-12");
    expect(screen.getByRole("button", { name: "Close December 2026" })).toBeEnabled();
    // The checklist says what the month still needs and where to fix it.
    const steps = await screen.findByRole("list", { name: "Before closing December 2026" });
    expect(within(steps).getByText("Every cost is classified").closest("li")).toHaveTextContent(
      "Done",
    );
    const rates = within(steps).getByText("Every hour has a rate").closest("li") as HTMLElement;
    expect(rates).toHaveTextContent("2 hours have no rate");
    expect(within(rates).getByRole("link", { name: "Fix it" })).toHaveAttribute("href", "/rates");
    expect(
      screen.getByRole("progressbar", { name: "Ready to close December 2026" }),
    ).toHaveAttribute("aria-valuemax", "3");
    const pending = screen.getByRole("region", { name: "Waiting to be posted" });
    expect(within(pending).getByText("Changed (provisional to actual)")).toBeInTheDocument();
    const closes = screen.getByRole("region", { name: "Closes" });
    expect(within(closes).getByText(/300 USD \(CapEx 200, OpEx 100\)/)).toBeInTheDocument();
    expect(within(closes).getByLabelText("Why reopen 2026-11")).toBeInTheDocument();
  });
});
