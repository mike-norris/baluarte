import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Policy } from "../api/classifications";
import type { Coverage, LabelMapVersion } from "../api/labelMaps";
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
const other = { actor: "user:4", user_id: 4, display_name: "Fay Finance" };

const policy: Policy = {
  id: 1,
  name: "Internal-use software",
  archived_at: null,
  created_by: other,
  created_at: "2026-12-01T10:00:00Z",
  versions: [
    {
      id: 11,
      version: 1,
      effective_from: "2026-01-01",
      body: "ASC 350-40",
      created_by: other,
      created_at: "2026-12-01T10:00:00Z",
    },
  ],
};

const proposed: LabelMapVersion = {
  id: 5,
  version: 1,
  effective_from: "2026-12-01",
  policy_version_id: 11,
  rationale: "Engineering labels build and run work",
  state: "proposed",
  proposed_by: other,
  proposed_at: "2026-12-20T10:00:00Z",
  decided_by: null,
  decided_at: null,
  decision_note: null,
  development_review: false,
  superseded_at: null,
  entries: [
    { label: "Build", treatment: "capex", capex_percent: 100 },
    { label: "Shared", treatment: "mixed", capex_percent: 40 },
  ],
};

function coverage(versionId: number | null): Coverage {
  return {
    since: "2026-10-01",
    until: "2026-12-22",
    version_id: versionId,
    item_minutes: 600,
    other_minutes: 60,
    minutes: {
      label: 240,
      epic_label: 120,
      conflict: 0,
      epic_conflict: 0,
      epic_unclassified: 180,
      epic_unknown: 0,
      no_epic: 60,
      not_read: 0,
    },
    items: [
      {
        reference: "acme/web#7",
        title: "Login form",
        source: "no_epic",
        labels: [],
        minutes: 60,
        lines: 1,
      },
    ],
    epics: [
      {
        reference: "acme&9",
        title: "Upkeep",
        source: "epic_unclassified",
        labels: [],
        minutes: 180,
        lines: 3,
      },
    ],
    unused: ["Shared"],
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

function show(
  versions: LabelMapVersion[],
  extra: Record<string, (init?: RequestInit) => Response>,
) {
  mockApi({
    "GET /api/v1/auth/me": () => json(finance),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    "GET /api/v1/finance/label-maps": () => json(versions),
    "GET /api/v1/finance/policies": () => json([policy]),
    "GET /api/v1/finance/label-maps/coverage": () => json(coverage(null)),
    "GET /api/v1/finance/label-maps/coverage?version_id=5": () => json(coverage(5)),
    ...extra,
  });
  render(
    <RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/label-map"] })} />,
  );
}

describe("LabelMapPage", () => {
  it("shows a waiting map with its coverage and lets another finance user approve it", async () => {
    const user = userEvent.setup();
    let approval: unknown = null;
    show([proposed], {
      "POST /api/v1/finance/label-maps/5/approve": (init) => {
        approval = JSON.parse(String(init?.body));
        return json({ ...proposed, state: "approved" });
      },
    });

    const waiting = await screen.findByRole("region", { name: "Waiting for a decision" });
    expect(within(waiting).getByText("Build")).toBeInTheDocument();
    expect(within(waiting).getByText("Mixed, 40% CapEx")).toBeInTheDocument();
    expect(await within(waiting).findByText("acme&9")).toBeInTheDocument();
    expect(within(waiting).getByText(/No work item with time carries: Shared/)).toBeInTheDocument();
    expect(within(waiting).getByText(/60%/)).toBeInTheDocument();
    // No map is in force yet: everything is flagged.
    expect(screen.getByText(/No label map is approved yet/)).toBeInTheDocument();
    // A map is waiting, so no new one is proposed.
    expect(screen.queryByRole("region", { name: "Propose a new version" })).toBeNull();

    await user.click(within(waiting).getByRole("button", { name: "Approve" }));
    expect(approval).toEqual({ note: null });
    expect(await screen.findByText("Label map v1 was approved.")).toBeInTheDocument();
  });

  it("previews a draft's coverage and proposes it", async () => {
    const user = userEvent.setup();
    let preview: unknown = null;
    let proposal: unknown = null;
    show([], {
      "POST /api/v1/finance/label-maps/preview": (init) => {
        preview = JSON.parse(String(init?.body));
        return json(coverage(null));
      },
      "POST /api/v1/finance/label-maps": (init) => {
        proposal = JSON.parse(String(init?.body));
        return json({ ...proposed, proposed_by: { ...other, user_id: 3 } }, 201);
      },
    });

    const form = await screen.findByRole("region", { name: "Propose a new version" });
    await user.type(within(form).getByLabelText("Label 1"), "Build");
    await user.click(within(form).getByRole("button", { name: "Add a label" }));
    await user.type(within(form).getByLabelText("Label 2"), "Shared");
    await user.selectOptions(within(form).getByLabelText("Treatment 2"), "mixed");
    await user.clear(within(form).getByLabelText("CapEx %"));
    await user.type(within(form).getByLabelText("CapEx %"), "40");
    await user.click(within(form).getByRole("button", { name: "Preview coverage" }));
    expect(preview).toEqual({
      entries: [
        { label: "Build", treatment: "capex", capex_percent: null },
        { label: "Shared", treatment: "mixed", capex_percent: 40 },
      ],
    });
    expect(await within(form).findByText("acme/web#7")).toBeInTheDocument();

    await user.type(within(form).getByLabelText("From"), "2026-12-01");
    await user.type(within(form).getByLabelText("Why"), "Build and shared work");
    await user.click(within(form).getByRole("button", { name: "Propose" }));
    expect(proposal).toEqual({
      entries: [
        { label: "Build", treatment: "capex", capex_percent: null },
        { label: "Shared", treatment: "mixed", capex_percent: 40 },
      ],
      effective_from: "2026-12-01",
      policy_version_id: 11,
      rationale: "Build and shared work",
    });
    expect(
      await screen.findByText("The label map was proposed. Another finance user decides it."),
    ).toBeInTheDocument();
  });
});
