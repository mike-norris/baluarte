import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { changesMet, type OwnControl, type OwnControlFields } from "../api/ownControls";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const person = { actor: "user:1", user_id: 1, display_name: "Ada Lovelace" };

const fields: OwnControlFields = {
  name: "Code is visible only to its team",
  description: null,
  owner: "Head of Engineering",
  frequency: "quarterly",
  rule_types: ["gitlab.project.visibility"],
  framework_controls: [{ framework: "soc2", control_id: "CC6.1", title: "Logical access" }],
  status_kind: null,
  evidence_ref: null,
  review_by: null,
  retired: false,
  justification: "Agreed with the auditor for this period.",
};

const control: OwnControl = {
  id: 3,
  key: "AC-01",
  status: "not_met",
  counts: { pass: 1, fail: 1, unknown: 0, excepted: 0, projects: 2 },
  version: {
    ...fields,
    id: 5,
    version: 1,
    state: "active",
    review_required: false,
    self_approved: true,
    proposed_by: person,
    proposed_at: "2026-12-20T10:00:00Z",
    decided_by: person,
    decided_at: "2026-12-20T10:00:00Z",
    decision_note: null,
  },
  pending: null,
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("OwnControlsPage", () => {
  it("lists the organization's controls and adds one with the rules that decide it", async () => {
    const user = userEvent.setup();
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/own-controls": () =>
        json({ evaluation_run_id: 4, review_required: false, controls: [control] }),
      "POST /api/v1/own-controls": () => json({ ...control.version, id: 6 }, 201),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/own-controls"] });
    render(<RouterProvider router={router} />);

    const table = await screen.findByRole("table", { name: "Your controls" });
    const row = within(table).getByRole("link", { name: "AC-01" }).closest("tr");
    if (!row) throw new Error("no row");
    expect(within(row).getByText("Project visibility")).toBeInTheDocument();
    expect(within(row).getByText("Not met")).toBeInTheDocument();
    expect(within(row).getByText("Head of Engineering · Quarterly")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Add a control" }));
    await user.type(screen.getByLabelText("Control ID"), "CM-02");
    await user.type(screen.getByLabelText("Name"), "Changes are reviewed");
    expect(screen.queryByLabelText("Why")).not.toBeInTheDocument();
    await user.click(screen.getByLabelText("Changes reviewed"));
    await user.type(screen.getByLabelText("Why"), "Our change policy requires a reviewer.");
    await user.click(screen.getByRole("button", { name: "Add control" }));

    const post = calls.find((c) => c.url === "/api/v1/own-controls" && c.init?.method === "POST");
    const body = JSON.parse(String(post?.init?.body)) as Record<string, unknown>;
    expect(body).toMatchObject({
      key: "CM-02",
      name: "Changes are reviewed",
      rule_types: ["gitlab.change.reviewed"],
      status_kind: null,
      evidence_ref: null,
      justification: "Our change policy requires a reviewer.",
    });
  });

  it("tells which changes alter what counts as met", () => {
    expect(changesMet({ ...fields, name: "Renamed" }, fields)).toBe(false);
    expect(changesMet({ ...fields, rule_types: [] }, fields)).toBe(true);
    expect(changesMet({ ...fields, retired: true }, fields)).toBe(true);
    expect(changesMet({ ...fields, rule_types: [] }, null)).toBe(false);
  });
});
