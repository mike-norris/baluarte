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
  accountable_user_id: 2,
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
    accountable: { user_id: 2, display_name: "Grace Hopper" },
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
      "GET /api/v1/finding-owners": () => json({ items: [{ id: 2, name: "Grace Hopper" }] }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/own-controls"] });
    render(<RouterProvider router={router} />);

    const table = await screen.findByRole("table", { name: "Your controls" });
    const row = within(table).getByRole("link", { name: "AC-01" }).closest("tr");
    if (!row) throw new Error("no row");
    expect(within(row).getByText("Project visibility")).toBeInTheDocument();
    expect(within(row).getByText("Not met")).toBeInTheDocument();
    expect(
      within(row).getByText("Grace Hopper · Head of Engineering · Quarterly"),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Add a control" }));
    await user.type(screen.getByLabelText("Control ID"), "CM-02");
    await user.type(screen.getByLabelText("Name"), "Changes are reviewed");
    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Accountable person" }),
      await screen.findByRole("option", { name: "Grace Hopper" }),
    );
    expect(screen.queryByLabelText("Why")).not.toBeInTheDocument();
    await user.click(screen.getByLabelText("Changes reviewed"));
    await user.type(screen.getByLabelText("Why"), "Our change policy requires a reviewer.");
    await user.click(screen.getByRole("button", { name: "Add control" }));

    const post = calls.find((c) => c.url === "/api/v1/own-controls" && c.init?.method === "POST");
    const body = JSON.parse(String(post?.init?.body)) as Record<string, unknown>;
    expect(body).toMatchObject({
      key: "CM-02",
      name: "Changes are reviewed",
      accountable_user_id: 2,
      rule_types: ["gitlab.change.reviewed"],
      status_kind: null,
      evidence_ref: null,
      justification: "Our change policy requires a reviewer.",
    });
  });

  it("imports a spreadsheet after showing what each row does", async () => {
    const user = userEvent.setup();
    const rows = [
      ["ID", "Name", "Rules"],
      ["AC-01", "Code is visible only to its team", "Project visibility"],
      ["CM-02", "Changes are reviewed", "Changes reviewed"],
    ];
    const dry = {
      applied: false,
      rows: [
        { key: "AC-01", action: "unchanged", changes_met: false, state: null, reasons: [] },
        {
          key: "CM-02",
          action: "add",
          changes_met: true,
          state: null,
          reasons: [{ code: "justification_required", message: "Needs a justification." }],
        },
      ],
    };
    const done = {
      applied: true,
      rows: [dry.rows[0], { ...dry.rows[1], state: "proposed", reasons: [] }],
    };
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/own-controls": () =>
        json({ evaluation_run_id: 4, review_required: true, controls: [control] }),
      "POST /api/v1/own-controls/import/read*": () => json({ rows }),
      "GET /api/v1/finding-owners": () => json({ items: [] }),
      "POST /api/v1/own-controls/import": (init) =>
        json((JSON.parse(String(init?.body)) as { dry_run: boolean }).dry_run ? dry : done),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/own-controls"] });
    render(<RouterProvider router={router} />);

    await screen.findByRole("table", { name: "Your controls" });
    await user.click(screen.getByRole("button", { name: "Import a spreadsheet" }));
    const file = new File(["ID,Name\n"], "controls.csv", { type: "text/csv" });
    await user.upload(screen.getByLabelText(/^Spreadsheet/), file);

    const preview = await screen.findByRole("table", { name: "What importing does" });
    expect(within(preview).getByText("No change")).toBeInTheDocument();
    expect(within(preview).getByText("Add; changes what counts as met")).toBeInTheDocument();
    expect(within(preview).queryByText("Needs a justification.")).not.toBeInTheDocument();
    const button = screen.getByRole("button", { name: "Import" });
    await user.type(screen.getByLabelText("Why"), "Our change policy requires a reviewer.");
    await user.click(button);

    expect(
      await screen.findByText("Imported: 1 added, 0 changed, 1 unchanged. 1 wait for review."),
    ).toBeInTheDocument();
    const sent = calls.filter((c) => c.url === "/api/v1/own-controls/import");
    const last = JSON.parse(String(sent.at(-1)?.init?.body)) as Record<string, unknown>;
    expect(last).toMatchObject({
      dry_run: false,
      justification: "Our change policy requires a reviewer.",
      controls: [
        { key: "AC-01", rule_types: ["gitlab.project.visibility"] },
        { key: "CM-02", rule_types: ["gitlab.change.reviewed"] },
      ],
    });
  });

  it("tells which changes alter what counts as met", () => {
    expect(changesMet({ ...fields, name: "Renamed" }, fields)).toBe(false);
    expect(changesMet({ ...fields, rule_types: [] }, fields)).toBe(true);
    expect(changesMet({ ...fields, retired: true }, fields)).toBe(true);
    expect(changesMet({ ...fields, rule_types: [] }, null)).toBe(false);
  });
});
