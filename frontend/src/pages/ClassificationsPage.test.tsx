import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { pick } from "../test/pickers";

import type { Classification, Policy, Queue } from "../api/classifications";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const finance: CurrentUser = {
  ...analyst,
  user_id: 3,
  roles: ["finance"],
  permissions: [
    ...analyst.permissions,
    "classifications:propose",
    "classifications:approve",
    "capitalization:manage",
  ],
};

const lead = { actor: "user:2", user_id: 2, display_name: "Lin Lead" };

const proposal: Classification = {
  id: 7,
  target_kind: "project",
  target: "acme/web",
  effective_from: "2026-11-01",
  treatment: "capex",
  capex_percent: 100,
  always_opex: false,
  rationale: "New storefront",
  proposed_treatment: "capex",
  proposed_capex_percent: 100,
  state: "proposed",
  proposed_by: lead,
  proposed_at: "2026-12-01T10:00:00Z",
  decided_by: null,
  decided_at: null,
  decision_note: null,
  policy_version_id: null,
  development_review: false,
  superseded_at: null,
};

const policy: Policy = {
  id: 1,
  name: "Internal-use software",
  archived_at: null,
  created_by: lead,
  created_at: "2026-12-01T10:00:00Z",
  versions: [
    {
      id: 11,
      version: 1,
      effective_from: "2026-01-01",
      body: "ASC 350-40",
      created_by: lead,
      created_at: "2026-12-01T10:00:00Z",
    },
  ],
};

const queue: Queue = {
  since: "2026-10-01",
  until: "2026-12-01",
  proposals: [proposal],
  stale: [],
  pending: [
    {
      target_key: "project:2",
      target_kind: "project",
      label: "acme/ops",
      minutes: 90,
      lines: 2,
      proposed_id: null,
    },
  ],
};

afterEach(() => {
  vi.unstubAllGlobals();
});

function routesFor(user: CurrentUser, extra: Record<string, (init?: RequestInit) => Response>) {
  mockApi({
    "GET /api/v1/auth/me": () => json(user),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    "GET /api/v1/finance/classifications/queue": () => json(queue),
    "GET /api/v1/finance/policies": () => json([policy]),
    "GET /api/v1/finance/phases": () => json([]),
    "GET /api/v1/finance/classifications?state=approved": () => json([]),
    ...extra,
  });
  const router = createMemoryRouter(routes, { initialEntries: ["/classifications"] });
  render(<RouterProvider router={router} />);
}

describe("ClassificationsPage", () => {
  it("shows pending time and lets finance approve a proposal under a policy", async () => {
    const user = userEvent.setup();
    let approval: unknown = null;
    routesFor(finance, {
      "POST /api/v1/finance/classifications/7/approve": (init) => {
        approval = JSON.parse(String(init?.body));
        return json({ ...proposal, state: "approved" });
      },
    });

    expect(
      await screen.findByRole("heading", { name: "Classifications", level: 1 }),
    ).toBeInTheDocument();
    expect(await screen.findByText("acme/ops")).toBeInTheDocument();
    expect(screen.getByText(/1.5 h/)).toBeInTheDocument();
    const review = screen.getByRole("region", { name: "To review" });
    expect(within(review).getByText("New storefront")).toBeInTheDocument();
    await user.click(within(review).getByRole("button", { name: "Approve" }));
    expect(approval).toEqual({ policy_version_id: 11, note: null });
    expect(await screen.findByText("acme/web was approved.")).toBeInTheDocument();
  });

  it("lets a manager propose but not approve", async () => {
    const user = userEvent.setup();
    let body: unknown = null;
    routesFor(
      {
        ...analyst,
        user_id: 2,
        roles: ["manager"],
        permissions: [...analyst.permissions, "classifications:propose"],
      },
      {
        "GET /api/v1/work-items?*": () =>
          json({
            items: [
              {
                kind: "epic",
                reference: "acme&5",
                title: "Payments revamp",
                container: "acme",
                state: null,
              },
            ],
          }),
        "POST /api/v1/finance/classifications": (init) => {
          body = JSON.parse(String(init?.body));
          return json(proposal, 201);
        },
      },
    );

    const review = await screen.findByRole("region", { name: "To review" });
    expect(await within(review).findByRole("button", { name: "Withdraw" })).toBeInTheDocument();
    expect(within(review).queryByRole("button", { name: "Approve" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Add policy" })).toBeNull();

    const form = screen.getByRole("region", { name: "Propose a classification" });
    // The epic is found by its title; the form sends its reference.
    await pick(user, "Work item", "revamp", "Payments revamp Epic · acme&5", form);
    await user.selectOptions(within(form).getByLabelText("Treatment"), "mixed");
    await user.clear(within(form).getByLabelText("CapEx %"));
    await user.type(within(form).getByLabelText("CapEx %"), "60");
    await user.type(within(form).getByLabelText("From"), "2026-11-01");
    await user.type(within(form).getByLabelText("Rationale"), "Payments");
    await user.click(within(form).getByRole("button", { name: "Propose" }));
    expect(body).toEqual({
      reference: "acme&5",
      category: null,
      treatment: "mixed",
      capex_percent: 60,
      effective_from: "2026-11-01",
      rationale: "Payments",
      always_opex: false,
    });
  });
});
