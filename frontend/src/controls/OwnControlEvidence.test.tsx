import { render, screen, within } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { EvidenceItem } from "../api/evidenceItems";
import type { OwnControlDetail, OwnControlVersion } from "../api/ownControls";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const person = { actor: "user:1", user_id: 1, display_name: "Ada Lovelace" };

const version: OwnControlVersion = {
  id: 5,
  version: 2,
  state: "active",
  name: "Changes are reviewed",
  description: null,
  owner: null,
  accountable_user_id: null,
  accountable: null,
  frequency: null,
  rule_types: [],
  framework_controls: [{ framework: "soc2", control_id: "CC8.1", title: "Change management" }],
  status_kind: null,
  evidence_ref: null,
  review_by: null,
  retired: false,
  justification: null,
  review_required: false,
  self_approved: false,
  proposed_by: person,
  proposed_at: "2026-12-20T10:00:00Z",
  decided_by: person,
  decided_at: "2026-12-20T10:00:00Z",
  decision_note: null,
};

const control: OwnControlDetail = {
  id: 3,
  key: "CM-01",
  status: "not_covered",
  counts: { pass: 0, fail: 0, unknown: 0, excepted: 0, projects: 0 },
  version,
  pending: null,
  rules: [],
  versions: [version],
};

function evidence(id: number, title: string, links: Partial<EvidenceItem>): EvidenceItem {
  return {
    id,
    kind: "file",
    title,
    description: "",
    owner: { user_id: 1, display_name: "Ada Lovelace" },
    period_start: null,
    period_end: null,
    valid_until: null,
    freshness: "fresh",
    restricted: false,
    state: "accepted",
    controls: [],
    own_controls: [],
    supersedes_id: null,
    superseded_by_id: null,
    filename: null,
    content_type: null,
    size_bytes: null,
    sha256: null,
    file_removed_at: null,
    url: null,
    check_status: null,
    checked_at: null,
    check_http_status: null,
    check_sha256: null,
    added_by: { user_id: 1, display_name: "Ada Lovelace" },
    added_at: "2026-12-20T10:00:00Z",
    submitted_at: null,
    reviewed_by: null,
    reviewed_at: null,
    review_note: null,
    development_review: false,
    capture: null,
    ...links,
  };
}

function open(user: CurrentUser) {
  const calls = mockApi({
    "GET /api/v1/auth/me": () => json(user),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    "GET /api/v1/own-controls/3": () => json(control),
    "GET /api/v1/evidence-items?own_control=CM-01": () =>
      json({
        checks_enabled: false,
        items: [
          evidence(7, "Release checklist", {
            own_controls: [{ key: "CM-01", version: 1, name: "Changes are reviewed" }],
          }),
          evidence(8, "Change board minutes", {
            controls: [{ framework: "soc2", version: "2017-r2022", control_id: "CC8.1" }],
          }),
        ],
      }),
    "GET /api/v1/assessments?own_control=CM-01": () =>
      json({
        items: [
          {
            id: 4,
            control: null,
            own_control: { key: "CM-01", version: 1, name: "Changes are reviewed" },
            period_start: "2026-07-01",
            period_end: "2026-09-30",
            conclusion: "partially_effective",
            narrative: "Sampled changes for the quarter.",
            state: "approved",
            supersedes_id: null,
            superseded_by_id: null,
            assessor: { user_id: 1, display_name: "Ada Lovelace" },
            created_at: "2026-10-01T10:00:00Z",
            submitted_at: null,
            reviewed_by: null,
            reviewed_at: null,
            review_note: null,
            development_review: false,
            citations: [],
          },
        ],
      }),
  });
  const router = createMemoryRouter(routes, { initialEntries: ["/own-controls/3"] });
  render(<RouterProvider router={router} />);
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("OwnControlEvidence", () => {
  it("lists evidence linked directly and through the framework controls it maps to", async () => {
    open({ ...analyst, permissions: [...analyst.permissions, "evidence:manage"] });

    const card = (await screen.findByRole("heading", { name: "Evidence" })).closest(".card");
    if (!(card instanceof HTMLElement)) throw new Error("no card");
    expect(
      await within(card).findByText("Accepted · Fresh · Linked directly, under version 1"),
    ).toBeInTheDocument();
    expect(within(card).getByText("Accepted · Fresh · Via SOC 2 CC8.1")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Add evidence" })).toHaveAttribute(
      "href",
      "/evidence-items?own_control=CM-01",
    );
  });

  it("lists the control's assessments with the version each was made under", async () => {
    open({ ...analyst, permissions: [...analyst.permissions, "assessments:write"] });

    const card = (await screen.findByRole("heading", { name: "Assessments" })).closest(".card");
    if (!(card instanceof HTMLElement)) throw new Error("no card");
    expect(
      await within(card).findByText("Partially effective, 2026-07-01 to 2026-09-30"),
    ).toBeInTheDocument();
    expect(within(card).getByText("Approved · version 1")).toBeInTheDocument();
    expect(within(card).getByRole("link", { name: "Assess this control" })).toHaveAttribute(
      "href",
      "/assessments?own_control=CM-01",
    );
  });

  it("is left out for someone who cannot read evidence", async () => {
    const calls = open({ ...analyst, permissions: ["findings:read"] });

    await screen.findByRole("heading", { name: "Versions" });
    expect(screen.queryByRole("heading", { name: "Evidence" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Assessments" })).not.toBeInTheDocument();
    expect(calls.some((call) => /evidence-items|assessments/.test(call.url))).toBe(false);
  });
});
