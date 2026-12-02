import { render, screen, within } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const manager: CurrentUser = {
  ...analyst,
  roles: ["manager"],
  permissions: [...analyst.permissions, "portfolio:read", "portfolio:manage"],
};
const day = `${new Date().toISOString().slice(0, 7)}-01`;

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("CapacityPage", () => {
  it("shows capacity, over-allocation and approved time beside the plan", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(manager),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      [`GET /api/v1/portfolio/capacity?month=${day}`]: () =>
        json({
          month: "2026-12-01",
          people: [
            {
              person_id: 1,
              name: "Dev",
              capacity_minutes: 9600,
              planned_minutes: 10560,
              over_allocated: true,
              approved_minutes: 1800,
              shares: [
                {
                  item_id: 3,
                  item_name: "Checkout",
                  percent: 50,
                  planned_minutes: 4800,
                  team_id: 1,
                },
                {
                  item_id: 4,
                  item_name: "Ledger",
                  percent: 60,
                  planned_minutes: 5760,
                  team_id: null,
                },
              ],
            },
          ],
          teams: [
            { team_id: 1, name: "Core", members: 1, capacity_minutes: 9600, planned_minutes: 4800 },
          ],
          initiatives: [],
        }),
      [`GET /api/v1/portfolio/allocations?month=${day}`]: () => json([]),
      "GET /api/v1/portfolio/items": () => json([]),
      "GET /api/v1/portfolio/teams": () =>
        json([
          {
            id: 1,
            name: "Core",
            lead_person_id: 1,
            lead_name: "Dev",
            archived_at: null,
            members: [{ id: 1, person_id: 1, name: "Dev", start_on: "2026-12-01", end_on: null }],
          },
        ]),
      "GET /api/v1/portfolio/people": () => json([{ id: 1, name: "Dev" }]),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/capacity"] });
    render(<RouterProvider router={router} />);

    const capacity = await screen.findByRole("region", { name: /Capacity in/ });
    expect(await within(capacity).findByText("Over-allocated")).toBeInTheDocument();
    expect(within(capacity).getByText("160.0")).toBeInTheDocument();
    expect(within(capacity).getByText("30.0")).toBeInTheDocument();
    expect(within(capacity).getByText("Checkout 50 % via Core; Ledger 60 %")).toBeInTheDocument();
    const teams = screen.getByRole("region", { name: "Teams" });
    expect(
      await within(teams).findByText("Core (lead: Dev)", { exact: false }),
    ).toBeInTheDocument();
  });
});
