import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ChangeSet, ChangeSetSummary } from "../api/changeSets";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi, type Call } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";
import { catalogLists, inventorySearch, pick } from "../test/pickers";
import { selectionFrom } from "./ChangeSetsPage";

const ME = "GET /api/v1/auth/me";
const LIST = "GET /api/v1/template-change-sets";
const SAVED = "GET /api/v1/template-selections";
const PREVIEW = "POST /api/v1/template-selections/preview";
const CREATE = "POST /api/v1/template-change-sets";

const planner: CurrentUser = {
  ...analyst,
  user_id: 1,
  permissions: [...analyst.permissions, "changes:plan"],
};
const approver: CurrentUser = {
  ...analyst,
  user_id: 2,
  roles: ["admin"],
  permissions: [...analyst.permissions, "changes:plan", "changes:approve"],
};

const created = "2026-11-24T15:00:00Z";
const WHY = "Bring the platform projects in line with the template.";
const summary: ChangeSetSummary = {
  id: 7,
  connection_id: 1,
  title: "Tighten platform",
  state: "proposed",
  digest: "b".repeat(64),
  targets: 2,
  changes: 2,
  skipped: 1,
  sensitive: true,
  approvals_needed: 2,
  source: "service@1",
  source_kind: "template",
  created_by: { user_id: 1, display_name: "Ana" },
  created_by_system: false,
  created_at: created,
  expires_at: "2026-11-27T15:00:00Z",
  first_approved_by: null,
  first_approved_at: null,
  first_approval_note: null,
  decided_by: null,
  decided_at: null,
  decision_note: null,
  development_decision: false,
  ended_at: null,
  changing_targets: 1,
  stage_targets: 0,
  applied_by: null,
  apply_started_at: null,
  finished_at: null,
  cancelled_by: null,
  cancelled_at: null,
  rollback_by: null,
  rollback_started_at: null,
  halt_reason: null,
  rationale: "Bring the platform projects in line with the template.",
};
const changeSet: ChangeSet = {
  ...summary,
  runs: [],
  controls: [{ framework: "soc2", control_id: "CC8.1", settings: ["default_branch_protected"] }],
  template_versions: ["service@1"],
  items: [],
  irreversible: [],
  write_refusals: [],
  verification: [],
  document: {
    format: 1,
    connection: { id: 1, provider: "gitlab" },
    selection: { groups: ["platform"] },
    source: { template: "service@1", template_id: 3, settings: {} },
    targets: [
      {
        project: { id: 55, gitlab_id: 101, path: "platform/site" },
        changes: [
          {
            key: "visibility",
            before: "public",
            after: "private",
            observed_at: created,
            warnings: [
              {
                code: "removes_access",
                text: "Narrows visibility from public to private: people who are not members lose access.",
              },
            ],
          },
          {
            key: "default_branch_protected",
            before: false,
            after: true,
            observed_at: created,
            warnings: [],
          },
        ],
        skipped: [
          {
            key: "security_features",
            code: "unsupported",
            reason: "A GitHub setting; GitLab security scanning is set by policies.",
          },
        ],
        unchanged: [],
      },
      {
        project: { id: 56, gitlab_id: 100, path: "platform/api" },
        changes: [],
        skipped: [],
        unchanged: ["visibility", "default_branch_protected"],
      },
    ],
  },
};

function api(user: CurrentUser, routes: Record<string, (init?: RequestInit) => Response> = {}) {
  return mockApi({
    [ME]: () => json(user),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    [LIST]: () => json({ change_sets: [summary] }),
    [SAVED]: () => json({ selections: [] }),
    "GET /api/v1/template-change-sets/7": () => json(changeSet),
    ...inventorySearch(["platform", "tools"], ["platform/site", "platform/api"]),
    ...catalogLists({
      tags: [
        ["team", "payments"],
        ["tier", "1"],
      ],
      templates: [["service", [1]]],
      baselines: ["corporate-default"],
    }),
    ...routes,
  });
}

/** Opens the new change set panel from the page's primary action. */
async function openBuild(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "New change set" }));
  return screen.getByRole("dialog", { name: "New change set" });
}

function renderPage(path = "/governance/change-sets") {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<RouterProvider router={router} />);
}

function bodyOf(calls: Call[], key: string): unknown {
  const call = calls.find((c) => `${c.init?.method ?? "GET"} ${c.url}` === key);
  return JSON.parse(String(call?.init?.body));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("selectionFrom", () => {
  it("keeps only the criteria given", () => {
    expect(
      selectionFrom({
        groups: "platform, tools/",
        projects: "a/b\n\n c/d ",
        tags: "",
        template: " service ",
        drift: ["drift"],
        findings: "",
        policy: "",
      }),
    ).toEqual({
      groups: ["platform", "tools/"],
      projects: ["a/b", "c/d"],
      template: "service",
      drift: ["drift"],
    });
  });
});

describe("ChangeSetsPage", () => {
  it("shows a set's changes, warnings and skips, and approves the digest reviewed", async () => {
    const user = userEvent.setup();
    const calls = api(approver, {
      "POST /api/v1/template-change-sets/7/approve": () =>
        json({
          ...changeSet,
          first_approved_by: { user_id: 2, display_name: "Bea" },
          approvals_needed: 1,
        }),
    });
    renderPage();

    const list = await screen.findByRole("table", { name: "Change sets" });
    expect(within(list).getByText("sensitive")).toBeInTheDocument();
    expect(within(list).getByText("2 approvals needed")).toBeInTheDocument();
    await user.click(within(list).getByRole("button", { name: "Open Tighten platform" }));

    const changes = await screen.findByRole("table", { name: "Changes to platform/site" });
    expect(within(changes).getByText("public")).toBeInTheDocument();
    expect(within(changes).getByText("Removes access")).toBeInTheDocument();
    expect(screen.getByText(/skipped, not on this provider/)).toBeInTheDocument();
    expect(screen.getByText("1 projects with nothing to change")).toBeInTheDocument();
    expect(
      screen.getByText(/two people other than its creator must approve it/),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Approve change set Tighten platform" }));
    await screen.findByText("Recorded the first approval of change set Tighten platform.");
    expect(bodyOf(calls, "POST /api/v1/template-change-sets/7/approve")).toEqual({
      digest: "b".repeat(64),
    });
  });

  it("lets the creator withdraw but not approve", async () => {
    const user = userEvent.setup();
    api(
      { ...approver, user_id: 1 },
      {
        "POST /api/v1/template-change-sets/7/withdraw": () =>
          json({ ...changeSet, state: "withdrawn" }),
      },
    );
    renderPage();

    const list = await screen.findByRole("table", { name: "Change sets" });
    await user.click(within(list).getByRole("button", { name: "Open Tighten platform" }));
    await screen.findByRole("table", { name: "Changes to platform/site" });
    expect(screen.queryByRole("button", { name: /Approve change set/ })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Withdraw" }));
    await screen.findByText("Withdrew change set Tighten platform.");
  });

  it("lets the creator approve their own set in development mode, as the API does", async () => {
    const user = userEvent.setup();
    api({ ...approver, user_id: 1, development_mode: true });
    renderPage();

    const list = await screen.findByRole("table", { name: "Change sets" });
    await user.click(within(list).getByRole("button", { name: "Open Tighten platform" }));
    expect(
      await screen.findByRole("button", { name: "Approve change set Tighten platform" }),
    ).toBeInTheDocument();
  });

  it("selects projects by tag, template in force and baseline, all chosen from lists", async () => {
    const user = userEvent.setup();
    const calls = api(planner, {
      [PREVIEW]: () => json({ projects: 1, listed: [], truncated: false }),
    });
    renderPage();

    const panel = await openBuild(user);
    await user.click(
      within(panel).getByRole("radio", { name: "Each project's templates (fix drift)" }),
    );
    await user.click(within(panel).getByRole("button", { name: "Continue to where" }));
    const where = within(panel).getByRole("form", { name: "Where" });
    await pick(user, "Tags", "pay", "team=payments", where);
    // The rarer criteria are folded until asked for.
    await user.click(within(where).getByRole("button", { name: "More options" }));
    await pick(user, "Template in force", "serv", "service", where);
    await pick(user, "Baseline", "corp", "corporate-default Version 1", where);
    expect(
      within(where).getByRole("button", { name: "Fewer options (2 set)" }),
    ).toBeInTheDocument();
    await user.click(within(where).getByRole("button", { name: "Preview the projects" }));

    await within(panel).findByRole("region", { name: "Selected projects" });
    expect(bodyOf(calls, PREVIEW)).toEqual({
      tags: ["team=payments"],
      template: "service",
      policy: "corporate-default",
    });
  });

  it("previews a selection and submits a change set from a template version, step by step", async () => {
    const user = userEvent.setup();
    const calls = api(planner, {
      [PREVIEW]: () =>
        json({
          projects: 2,
          listed: [
            { id: 55, gitlab_id: 101, path: "platform/site" },
            { id: 56, gitlab_id: 100, path: "platform/api" },
          ],
          truncated: false,
        }),
      [CREATE]: () => json(changeSet, 201),
    });
    renderPage();

    const panel = await openBuild(user);
    expect(within(panel).getByRole("listitem", { current: "step" })).toHaveTextContent(
      "What to change",
    );
    // 1. What to change: the button says what is missing.
    const next = within(panel).getByRole("button", { name: "Continue to where" });
    expect(next).toHaveAccessibleDescription("Choose a template version.");
    await pick(user, "Template version", "serv", "service@1", panel);
    await user.click(next);

    // 2. Where, with the choice so far summarized.
    expect(within(panel).getByText("Template version service@1")).toBeInTheDocument();
    const where = within(panel).getByRole("form", { name: "Where" });
    await pick(user, "Groups", "platform", "platform", where);
    await user.click(within(where).getByRole("button", { name: "More options" }));
    await user.click(within(where).getByRole("checkbox", { name: "Differs" }));
    await user.click(within(where).getByRole("button", { name: "Preview the projects" }));

    // 3. Review the projects it touches.
    const region = await within(panel).findByRole("region", { name: "Selected projects" });
    expect(within(region).getByText("2 projects selected")).toBeInTheDocument();
    expect(bodyOf(calls, PREVIEW)).toEqual({ groups: ["platform"], drift: ["drift"] });
    await user.click(within(panel).getByRole("button", { name: "Continue to submit" }));

    // 4. Submit for approval, with a title and reason.
    expect(within(panel).getByText("groups platform; drift: differs")).toBeInTheDocument();
    const submit = within(panel).getByRole("button", { name: "Submit for approval" });
    expect(submit).toHaveAccessibleDescription("Give the change set a title.");
    await user.type(within(panel).getByLabelText("Title"), "Tighten platform");
    await user.type(within(panel).getByLabelText("Why this change is wanted"), WHY);
    await user.click(submit);
    await screen.findByText("Submitted change set Tighten platform for approval: 2 changes.");
    expect(bodyOf(calls, CREATE)).toEqual({
      title: "Tighten platform",
      rationale: WHY,
      selection: { groups: ["platform"], drift: ["drift"] },
      template: "service@1",
      expires_in_hours: 72,
    });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(
      await screen.findByRole("table", { name: "Changes to platform/site" }),
    ).toBeInTheDocument();
  });

  it("builds a change set from each project's templates to fix drift", async () => {
    const user = userEvent.setup();
    const [site] = changeSet.document.targets;
    const [visibility] = site?.changes ?? [];
    if (!site || !visibility) throw new Error("The fixture has a change to platform/site");
    const effective: ChangeSet = {
      ...changeSet,
      source: null,
      source_kind: "effective",
      document: {
        ...changeSet.document,
        source: { template: null, template_id: null, settings: {}, effective: true },
        targets: [
          {
            ...site,
            changes: [
              {
                ...visibility,
                decided_by: {
                  template: "service@1",
                  origin: "override",
                  assignment_id: 4,
                  assigned_to: "platform/site",
                },
              },
            ],
          },
        ],
      },
    };
    const calls = api(planner, {
      [PREVIEW]: () => json({ projects: 1, listed: [], truncated: false }),
      [CREATE]: () => json(effective, 201),
      "GET /api/v1/template-change-sets/7": () => json(effective),
    });
    renderPage();

    const panel = await openBuild(user);
    await user.click(
      within(panel).getByRole("radio", { name: "Each project's templates (fix drift)" }),
    );
    await user.click(within(panel).getByRole("button", { name: "Continue to where" }));
    await user.click(within(panel).getByRole("button", { name: "More options" }));
    await user.click(within(panel).getByRole("checkbox", { name: "Differs" }));
    await user.click(within(panel).getByRole("button", { name: "Preview the projects" }));
    await user.click(await within(panel).findByRole("button", { name: "Continue to submit" }));
    await user.type(within(panel).getByLabelText("Title"), "Fix drift");
    await user.type(within(panel).getByLabelText("Why this change is wanted"), WHY);
    await user.click(within(panel).getByRole("button", { name: "Submit for approval" }));
    await screen.findByText("Submitted change set Tighten platform for approval: 2 changes.");
    expect(bodyOf(calls, CREATE)).toEqual({
      title: "Fix drift",
      rationale: WHY,
      selection: { drift: ["drift"] },
      effective: true,
      expires_in_hours: 72,
    });
    expect(await screen.findByText(/Source: each project's templates/)).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Changes to platform/site" });
    expect(within(table).getByText("service@1 (override) on platform/site")).toBeInTheDocument();
  });

  it("says when Baluarte proposed a set itself, and lets anyone with approval decide it", async () => {
    const automatic: ChangeSet = { ...changeSet, created_by: null, created_by_system: true };
    api(approver, { "GET /api/v1/template-change-sets/7": () => json(automatic) });
    renderPage();
    const user = userEvent.setup();
    const list = await screen.findByRole("table", { name: "Change sets" });
    await user.click(within(list).getByRole("button", { name: "Open Tighten platform" }));
    expect(
      await screen.findByText(/Proposed automatically by Baluarte for drift/),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Approve/ })).toBeInTheDocument();
  });

  it("builds a change set that synchronizes tags to topics", async () => {
    const user = userEvent.setup();
    const [site] = changeSet.document.targets;
    if (!site) throw new Error("The fixture has a target");
    const topics: ChangeSet = {
      ...changeSet,
      source: null,
      source_kind: "topics",
      sensitive: false,
      document: {
        ...changeSet.document,
        source: { template: null, template_id: null, settings: {}, topics: { keys: ["team"] } },
        targets: [
          {
            ...site,
            changes: [
              {
                key: "topics",
                before: ["docs", "team:old"],
                after: ["docs", "team:web"],
                observed_at: created,
                warnings: [],
              },
            ],
            skipped: [],
          },
        ],
      },
    };
    const calls = api(planner, {
      [PREVIEW]: () => json({ projects: 1, listed: [], truncated: false }),
      [CREATE]: () => json(topics, 201),
      "GET /api/v1/template-change-sets/7": () => json(topics),
    });
    renderPage();

    const panel = await openBuild(user);
    await user.click(within(panel).getByRole("radio", { name: "Tags to topics" }));
    const next = within(panel).getByRole("button", { name: "Continue to where" });
    expect(next).toHaveAccessibleDescription("Choose at least one tag key.");
    await pick(user, "Tag keys to synchronize", "te", "team", panel);
    await pick(user, "Tag keys to synchronize", "ti", "tier", panel);
    await user.click(next);
    await pick(user, "Groups", "platform", "platform", panel);
    await user.click(within(panel).getByRole("button", { name: "Preview the projects" }));
    await user.click(await within(panel).findByRole("button", { name: "Continue to submit" }));
    await user.type(within(panel).getByLabelText("Title"), "Team topics");
    await user.type(within(panel).getByLabelText("Why this change is wanted"), WHY);
    await user.click(within(panel).getByRole("button", { name: "Submit for approval" }));
    await screen.findByText(/Submitted change set Tighten platform/);
    expect(bodyOf(calls, CREATE)).toEqual({
      title: "Team topics",
      rationale: WHY,
      selection: { groups: ["platform"] },
      topics: { keys: ["team", "tier"] },
      expires_in_hours: 72,
    });
    expect(await screen.findByText(/Source: tags to topics \(team\)/)).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Changes to platform/site" });
    expect(within(table).getByText("docs, team:web")).toBeInTheDocument();
  });

  it("opens the new change set panel straight from ?new=1", async () => {
    api(planner);
    renderPage("/governance/change-sets?new=1");

    expect(await screen.findByRole("dialog", { name: "New change set" })).toBeInTheDocument();
  });

  it("hides building from those who cannot plan", async () => {
    api({ ...analyst, roles: ["auditor"], permissions: ["findings:read"] });
    renderPage();

    await screen.findByRole("table", { name: "Change sets" });
    expect(screen.queryByRole("button", { name: "New change set" })).not.toBeInTheDocument();
    expect(
      within(screen.getByRole("navigation", { name: "Change pages" })).getByRole("link", {
        name: "Change sets",
      }),
    ).toHaveAttribute("aria-current", "page");
  });

  it("shows why an approved set cannot be applied while writes are off", async () => {
    const user = userEvent.setup();
    const approved: ChangeSet = {
      ...changeSet,
      state: "approved",
      approvals_needed: 0,
      write_refusals: ["writes_disabled", "token_missing"],
    };
    api(approver, {
      [LIST]: () => json({ change_sets: [{ ...summary, state: "approved" }] }),
      "GET /api/v1/template-change-sets/7": () => json(approved),
    });
    renderPage();

    const list = await screen.findByRole("table", { name: "Change sets" });
    await user.click(within(list).getByRole("button", { name: "Open Tighten platform" }));
    expect(await screen.findByText("Cannot write now")).toBeInTheDocument();
    expect(screen.getByText(/BALUARTE_TEMPLATE_WRITES/)).toBeInTheDocument();
    expect(screen.getByText("No template write token is stored (Settings).")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Apply change set Tighten platform" }),
    ).toBeDisabled();
  });

  it("applies in stages, shows progress and rolls back", async () => {
    const user = userEvent.setup();
    let current: ChangeSet = { ...changeSet, state: "approved", approvals_needed: 0 };
    const item = {
      id: 1,
      position: 0,
      target_index: 0,
      project_path: "platform/site",
      setting: "visibility",
      before: "public",
      after: "private",
      irreversible: null,
      status: "applied" as const,
      attempts: 1,
      request_status: 200,
      observed: "private",
      message: "Written and read back as wanted.",
      finished_at: created,
      rollback_status: null,
      rollback_message: null,
      rolled_back_at: null,
    };
    const paused: ChangeSet = {
      ...current,
      state: "paused",
      stage_targets: 1,
      applied_by: { user_id: 2, display_name: "Bea" },
      apply_started_at: created,
      items: [item],
      verification: [
        {
          item_id: 1,
          project_path: "platform/site",
          setting: "visibility",
          after: "private",
          status: "awaiting_collection",
          observed: "public",
          observed_at: created,
          reason: "No evidence has been collected since the write.",
        },
      ],
    };
    const calls = api(approver, {
      [LIST]: () => json({ change_sets: [{ ...summary, state: "approved" }] }),
      "GET /api/v1/template-change-sets/7": () => json(current),
      "POST /api/v1/template-change-sets/7/apply": () => {
        current = paused;
        return json(current);
      },
      "POST /api/v1/template-change-sets/7/rollback": () => {
        current = {
          ...paused,
          state: "rolling_back",
          rollback_by: { user_id: 2, display_name: "Bea" },
        };
        return json(current);
      },
    });
    renderPage();

    const list = await screen.findByRole("table", { name: "Change sets" });
    await user.click(within(list).getByRole("button", { name: "Open Tighten platform" }));
    await user.click(
      await screen.findByRole("button", { name: "Apply change set Tighten platform" }),
    );
    await screen.findByText("Started applying change set Tighten platform.");
    expect(bodyOf(calls, "POST /api/v1/template-change-sets/7/apply")).toEqual({
      stage_targets: 1,
      acknowledge_irreversible: false,
    });

    const progress = await screen.findByRole("table", {
      name: "Each change and what happened to it",
    });
    expect(within(progress).getByText("Applied")).toBeInTheDocument();
    const check = screen.getByRole("table", {
      name: "Applied changes against collected evidence",
    });
    expect(within(check).getByText("Awaiting collection")).toBeInTheDocument();
    expect(screen.getByText(/1 of 1 projects included so far/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Continue" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Roll back" }));
    await screen.findByText("Started rolling back change set Tighten platform.");
  });

  it("shows the record: why, who requested, approved and ran it, and the controls", async () => {
    const user = userEvent.setup();
    api(approver, {
      "GET /api/v1/template-change-sets/7": () =>
        json({
          ...changeSet,
          state: "finished",
          decided_by: { user_id: 3, display_name: "Cy" },
          runs: [
            {
              id: 1,
              kind: "apply",
              user: { user_id: 2, display_name: "Bea" },
              started_at: created,
              stage_targets: 1,
              development_execution: false,
            },
          ],
        }),
    });
    renderPage();

    const list = await screen.findByRole("table", { name: "Change sets" });
    await user.click(within(list).getByRole("button", { name: "Open Tighten platform" }));
    const record = await screen.findByRole("region", { name: "Record" });
    expect(within(record).getByText(WHY)).toBeInTheDocument();
    expect(within(record).getByText("Ana")).toBeInTheDocument();
    expect(within(record).getByText("Cy")).toBeInTheDocument();
    expect(within(record).getByText(/Applied by Bea/)).toBeInTheDocument();
    expect(within(record).getByText("service@1")).toBeInTheDocument();
    expect(within(record).getByText("soc2 CC8.1")).toBeInTheDocument();
  });

  it("leaves applying to someone other than the approvers", async () => {
    const user = userEvent.setup();
    api(approver, {
      [LIST]: () => json({ change_sets: [{ ...summary, state: "approved" }] }),
      "GET /api/v1/template-change-sets/7": () =>
        json({
          ...changeSet,
          state: "approved",
          approvals_needed: 0,
          decided_by: { user_id: 2, display_name: "Bea" },
        }),
    });
    renderPage();

    const list = await screen.findByRole("table", { name: "Change sets" });
    await user.click(within(list).getByRole("button", { name: "Open Tighten platform" }));
    expect(await screen.findByText("Someone else runs it")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Apply change set Tighten platform" }),
    ).toBeDisabled();
  });
});
