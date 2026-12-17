import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlanItem, PlanItemDetail } from "../api/portfolio";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const manager: CurrentUser = {
  ...analyst,
  roles: ["manager"],
  permissions: [...analyst.permissions, "portfolio:read", "portfolio:manage"],
};
const lead = { actor: "user:2", user_id: 2, display_name: "Lead" };

function item(id: number, level: PlanItem["level"], name: string, parent: number | null): PlanItem {
  return {
    id,
    level,
    parent_id: parent,
    name,
    description: null,
    owner: null,
    state: "active",
    priority: "medium",
    start_on: null,
    target_on: "2027-03-31",
    products: [],
    created_by: lead,
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("PortfolioPage", () => {
  it("shows the tree and an item's history", async () => {
    const initiative = item(3, "initiative", "Checkout rewrite", 2);
    const items = [
      item(1, "portfolio", "Platform", null),
      item(2, "program", "Payments", 1),
      initiative,
    ];
    const detail: PlanItemDetail = {
      ...initiative,
      products: [{ id: 1, name: "Web store", archived_at: null }],
      children: [],
      history: [
        {
          id: 1,
          field: "target_on",
          before: "2027-02-28",
          after: "2027-03-31",
          reason: "Vendor delay",
          changed_by: lead,
          changed_at: "2026-12-02T09:00:00Z",
        },
      ],
    };
    mockApi({
      "GET /api/v1/auth/me": () => json(manager),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/portfolio/items": () => json(items),
      "GET /api/v1/portfolio/items/3": () => json(detail),
      "GET /api/v1/portfolio/products": () => json(detail.products),
      "GET /api/v1/portfolio/items/3/links": () =>
        json([
          {
            id: 5,
            item_id: 3,
            scope: "initiative",
            target_kind: "project",
            target_key: "project:1",
            connection_id: 1,
            reference: "acme/web",
            effective_from: "2026-11-01",
            effective_to: null,
            reason: null,
            created_by: lead,
            created_at: "2026-12-01T10:00:00Z",
            ended_by: null,
            ended_at: null,
            end_reason: null,
          },
        ]),
      "GET /api/v1/portfolio/items/3/standing": () =>
        json({
          on: "2026-12-02",
          statuses: [
            {
              id: 1,
              status: "at_risk",
              note: "PSP v3",
              reported_by: lead,
              reported_at: "2026-12-01T10:00:00Z",
            },
          ],
          delivery: {},
          milestones: [
            { id: 4, name: "Beta", state: "active", target_on: "2026-11-30", late: true },
          ],
          dependencies: [],
          open_risks: 1,
          broken_assumptions: 0,
        }),
      "GET /api/v1/portfolio/items/3/dependencies": () =>
        json([
          {
            id: 1,
            item_id: 3,
            item_name: "Checkout rewrite",
            depends_on_id: 5,
            depends_on_name: "Ledger",
            depends_on_target_on: "2026-11-01",
            kind: "blocks",
            late: true,
            reason: null,
            created_by: lead,
            created_at: "2026-12-01T10:00:00Z",
          },
        ]),
      "GET /api/v1/portfolio/items/3/risks": () =>
        json([
          {
            id: 1,
            item_id: 3,
            title: "Card network delay",
            owner: lead,
            likelihood: "medium",
            impact: "high",
            mitigation: null,
            state: "open",
            state_reason: null,
            review_on: "2026-12-01",
            review_due: true,
            created_by: lead,
            created_at: "2026-12-01T10:00:00Z",
            updated_at: "2026-12-01T10:00:00Z",
            history: [],
          },
        ]),
      "GET /api/v1/portfolio/items/3/assumptions": () => json([]),
      "GET /api/v1/portfolio/items/3/delivery": () =>
        json({
          on: "2026-12-02",
          issues_open: 4,
          issues_closed: 6,
          issues_unknown: 1,
          merged: 9,
          merge_requests_unknown: 0,
          read_at: "2026-12-02T08:00:00Z",
          notes: [],
        }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/portfolio"] });
    render(<RouterProvider router={router} />);

    const tree = await screen.findByRole("region", { name: "Plan" });
    expect(within(tree).getByText("Payments")).toBeInTheDocument();
    // Adding opens a side panel from the header, so the tree leads the page.
    await userEvent.click(screen.getByRole("button", { name: "Add to the plan" }));
    const adding = await screen.findByRole("dialog", { name: "Add to the plan" });
    expect(within(adding).getByRole("button", { name: "Add" })).toBeDisabled();
    await userEvent.keyboard("{Escape}");
    await userEvent.click(within(tree).getByRole("button", { name: /Checkout rewrite/ }));
    const panel = await screen.findByRole("region", { name: "Initiative: Checkout rewrite" });
    expect(within(panel).getByText("Web store")).toBeInTheDocument();
    expect(
      within(panel).getByText(/target on from 2027-02-28 to 2027-03-31 \(Vendor delay\)/),
    ).toBeInTheDocument();
    expect(within(panel).getByText("acme/web")).toBeInTheDocument();
    expect(
      await within(panel).findByText(/Issues: 4 open, 6 closed, 1 not read\. Merged: 9/),
    ).toBeInTheDocument();
    expect(await within(panel).findByText(/(PSP v3)/)).toBeInTheDocument();
    expect(within(panel).getByText("Past target")).toBeInTheDocument();
    expect(await within(panel).findByText(/Needs Ledger/)).toBeInTheDocument();
    expect(within(panel).getByText("Late")).toBeInTheDocument();
    expect(
      await within(panel).findByText(/Card network delay: likelihood medium, impact high, Open/),
    ).toBeInTheDocument();
    expect(within(panel).getByText("Review due")).toBeInTheDocument();
    expect(await within(panel).findByText("None stated.")).toBeInTheDocument();
  });
});
