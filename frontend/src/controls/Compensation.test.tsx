import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { OwnControlDetail, OwnControlVersion } from "../api/ownControls";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const person = { actor: "user:1", user_id: 1, display_name: "Ada Lovelace" };

const version: OwnControlVersion = {
  id: 5,
  version: 1,
  state: "active",
  name: "Branches are protected",
  description: null,
  owner: null,
  accountable_user_id: null,
  accountable: null,
  frequency: null,
  rule_types: ["gitlab.branch.default_protected"],
  framework_controls: [],
  status_kind: null,
  evidence_ref: null,
  review_by: null,
  retired: false,
  justification: null,
  review_required: false,
  self_approved: true,
  proposed_by: person,
  proposed_at: "2026-12-20T10:00:00Z",
  decided_by: person,
  decided_at: "2026-12-20T10:00:00Z",
  decision_note: null,
};

const counts = { pass: 0, fail: 0, unknown: 2, excepted: 0, projects: 2 };

const rule: OwnControlDetail["rules"][number] = {
  policy: { name: "baseline", version: 1 },
  rule_id: "branch-protected",
  rule_type: "gitlab.branch.default_protected",
  counts: { ...counts, compensated: 0, unsupported: 2 },
  compensation: null,
};

function control(overrides: Partial<OwnControlDetail> = {}): OwnControlDetail {
  return {
    id: 3,
    key: "BR-02",
    status: "unknown",
    counts: { ...counts, compensated: 0, unsupported: 2 },
    version,
    pending: null,
    rules: [rule],
    versions: [version],
    compensates: [],
    ...overrides,
  };
}

const covering = {
  ...control(),
  id: 4,
  key: "BR-01",
  status: "met",
  version: { ...version, id: 6, name: "Releases are reviewed by hand" },
};

function open(detail: OwnControlDetail) {
  const calls = mockApi({
    "GET /api/v1/auth/me": () => json(analyst),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    "GET /api/v1/own-controls/3": () => json(detail),
    "GET /api/v1/own-controls": () =>
      json({ evaluation_run_id: 1, review_required: false, controls: [covering] }),
    "POST /api/v1/own-controls/4/compensates": () => json({ id: 9 }, 201),
    "POST /api/v1/compensating-controls/9/end": () => json({ id: 9 }),
  });
  const router = createMemoryRouter(routes, { initialEntries: ["/own-controls/3"] });
  render(<RouterProvider router={router} />);
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("Compensating controls", () => {
  it("links one of the organization's controls to a rule with unsupported results", async () => {
    const calls = open(control());
    const user = userEvent.setup();

    await user.click(await screen.findByRole("button", { name: "Add compensating control" }));
    const dialog = await screen.findByRole("dialog", { name: "Add a compensating control" });
    await user.selectOptions(
      await within(dialog).findByLabelText("Control"),
      "BR-01 Releases are reviewed by hand",
    );
    await user.type(
      within(dialog).getByLabelText("How it covers the rule"),
      "Every release is checked by the change board.",
    );
    await user.click(within(dialog).getByRole("button", { name: "Add compensating control" }));

    const sent = calls.find((call) => call.url.endsWith("/own-controls/4/compensates"));
    expect(JSON.parse(String(sent?.init?.body))).toEqual({
      policy_name: "baseline",
      rule_id: "branch-protected",
      justification: "Every release is checked by the change board.",
    });
  });

  it("names the compensating control and why it does not cover the rule", async () => {
    open(
      control({
        rules: [
          {
            ...rule,
            compensation: {
              link_id: 9,
              own_control_id: 4,
              key: "BR-01",
              name: "Releases are reviewed by hand",
              covered: false,
              reason: "it is not met",
            },
          },
        ],
      }),
    );

    expect(
      await screen.findByRole("link", { name: "BR-01 Releases are reviewed by hand" }),
    ).toBeInTheDocument();
    expect(screen.getByText(", which does not cover it now: it is not met")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Add compensating control" })).toBeNull();
  });

  it("lists the rules a control compensates for and ends a link", async () => {
    const calls = open(
      control({
        compensates: [
          {
            id: 9,
            policy_name: "baseline",
            rule_id: "branch-protected",
            own_control_id: 3,
            justification: "Every release is checked by the change board.",
            created_by: person,
            created_at: "2026-12-21T10:00:00Z",
            ended_by: null,
            ended_at: null,
          },
        ],
      }),
    );
    const user = userEvent.setup();

    const card = (await screen.findByRole("heading", { name: "Compensates for" })).closest(".card");
    if (!(card instanceof HTMLElement)) throw new Error("no card");
    expect(within(card).getByText("baseline / branch-protected")).toBeInTheDocument();
    await user.click(within(card).getByRole("button", { name: "End link" }));

    expect(calls.some((call) => call.url.endsWith("/compensating-controls/9/end"))).toBe(true);
  });
});
