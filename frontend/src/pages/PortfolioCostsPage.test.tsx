import { render, screen, within } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CostCell } from "../api/portfolio";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const manager: CurrentUser = {
  ...analyst,
  roles: ["manager"],
  permissions: [...analyst.permissions, "portfolio:read", "portfolio:manage", "portfolio:costs"],
};
const day = `${new Date().toISOString().slice(0, 7)}-01`;

function cell(hours: string, provisional: string | null): CostCell {
  return {
    month: null,
    hours,
    unpriced_hours: "0",
    actual: provisional === null ? null : "0",
    provisional,
    capex: provisional === null ? null : "0",
    opex: provisional === null ? null : "0",
    withheld: provisional === null,
    planned_hours: "0",
    unpriced_planned_hours: "0",
    estimated: provisional === null ? null : "0",
    estimate_withheld: provisional === null,
    people: null,
    line_keys: [],
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("PortfolioCostsPage", () => {
  it("shows totals and marks withheld ones", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(manager),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/portfolio/items": () => json([]),
      [`GET /api/v1/portfolio/costs?since=${day}&until=${day}`]: () =>
        json({
          since: day,
          until: day,
          currency: "USD",
          months: [{ month: day, source: "calculated" }],
          rows: [
            {
              item_id: 1,
              level: "portfolio",
              name: "Platform",
              parent_id: null,
              months: [],
              total: cell("5.50", null),
            },
            {
              item_id: 3,
              level: "initiative",
              name: "Checkout",
              parent_id: 1,
              months: [],
              total: cell("4.00", "400.00"),
            },
          ],
          unassigned: {
            item_id: null,
            level: null,
            name: "Unassigned",
            parent_id: null,
            months: [],
            total: cell("0.50", null),
          },
          total: {
            item_id: null,
            level: null,
            name: "Total",
            parent_id: null,
            months: [],
            total: cell("6.00", null),
          },
          budgets: [],
        }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/portfolio-costs"] });
    render(<RouterProvider router={router} />);

    const table = await screen.findByRole("region", { name: "By initiative (USD)" });
    const checkout = within(table).getByText("Checkout").closest("tr");
    expect(checkout).not.toBeNull();
    expect(within(checkout as HTMLElement).getByText("400.00")).toBeInTheDocument();
    const platform = within(table).getByText("Platform").closest("tr") as HTMLElement;
    expect(within(platform).getAllByText("Withheld").length).toBeGreaterThan(1);
    expect(screen.getByText("No budgets in this range.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Set a budget" })).toBeNull();
  });
});
