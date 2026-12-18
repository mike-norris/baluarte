import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { inventorySearch, pick } from "../test/pickers";

import { findingsHref, type Finding } from "../api/evaluations";
import { readFindingFilters, writeFindingFilters } from "../findings/filters";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { finding } from "../test/findings";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const ME = "GET /api/v1/auth/me";
const TAGGED = "GET /api/v1/findings?state=open&tag=team%3Apayments&limit=50";
const OPEN = "GET /api/v1/findings?state=open&limit=50";
const FRESHNESS = "GET /api/v1/gitlab/freshness";
const ALL = "GET /api/v1/findings?limit=50";

function page(items: Finding[], next: number | null = null) {
  return json({ items, next_after_id: next });
}

function api(routes: Record<string, () => Response>) {
  return mockApi({
    ...inventorySearch([], ["acme/api"], 105),
    [ME]: () => json(analyst),
    [FRESHNESS]: () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    ...routes,
  });
}

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  return router;
}

describe("findings list", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows an excepted finding's expiry and that it is not passing", async () => {
    api({
      [ALL]: () =>
        page([
          finding(1, {
            state: "excepted",
            latest_outcome: "excepted",
            exception: { id: 31, expires_at: "2027-01-31T23:59:59Z", in_force: true },
          }),
        ]),
    });
    renderAt("/findings");

    const table = await screen.findByRole("table", { name: "Findings" });
    const row = within(table).getByRole("rowheader", { name: "platform/p1" }).closest("tr");
    expect(row).toHaveTextContent("Excepteduntil 31 Jan 2027, 23:59 UTC; not passing");
  });

  it("says when a finding was resolved because its project was archived", async () => {
    api({
      [ALL]: () =>
        page([
          finding(1, {
            state: "resolved",
            resolution: "project_archived",
            resolved_at: "2026-11-01T06:12:00Z",
          }),
        ]),
    });
    renderAt("/findings");

    const table = await screen.findByRole("table", { name: "Findings" });
    const row = within(table).getByRole("rowheader", { name: "platform/p1" }).closest("tr");
    expect(row).toHaveTextContent("Resolvedproject archived; not checked");
  });

  it("lists findings with policy version, severity, state and latest outcome", async () => {
    api({
      [ALL]: () =>
        page([
          finding(1),
          finding(2, { latest_outcome: "unknown", severity: "medium" }),
          finding(3, {
            state: "resolved",
            latest_outcome: "pass",
            resolution: "passed",
            resolved_at: "2026-10-29T06:12:00Z",
          }),
        ]),
    });
    renderAt("/findings");

    const table = await screen.findByRole("table", { name: "Findings" });
    expect(within(table).getAllByRole("row")).toHaveLength(4);
    const row = (path: string) =>
      within(table).getByRole("rowheader", { name: path }).closest("tr");
    expect(row("platform/p1")).toHaveTextContent("corporate-default v2");
    expect(row("platform/p1")).toHaveTextContent("High");
    expect(row("platform/p1")).toHaveTextContent("Open");
    expect(row("platform/p1")).toHaveTextContent("Fail");
    expect(row("platform/p1")).toHaveTextContent("28 Oct 2026, 06:00 UTC");
    expect(row("platform/p2")).toHaveTextContent("Unknown");
    expect(row("platform/p2")).toHaveTextContent("Not counted as passing.");
    expect(row("platform/p3")).toHaveTextContent("Resolved");
    expect(within(table).getByRole("link", { name: "platform/p1" })).toHaveAttribute(
      "href",
      "/findings/1",
    );
    expect(screen.getByText("Showing 3 findings.")).toBeInTheDocument();
    expect(screen.getByText("Policy evaluation: Up to date")).toBeInTheDocument();
  });

  it("opens the dashboard's links with the same filters sent to the API", async () => {
    const href = findingsHref({ state: "open", outcome: "unknown" });
    const calls = api({
      "GET /api/v1/findings?state=open&outcome=unknown&limit=50": () =>
        page([finding(4, { latest_outcome: "unknown" })]),
    });
    renderAt(href);

    expect(await screen.findByRole("rowheader", { name: "platform/p4" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "State" })).toHaveValue("open");
    expect(screen.getByRole("combobox", { name: "Latest outcome" })).toHaveValue("unknown");
    expect(calls.map((call) => call.url)).toContain(
      "/api/v1/findings?state=open&outcome=unknown&limit=50",
    );
  });

  it.each([
    "/findings?state=open&severity=critical",
    "/findings?state=open&policy=corporate-default&rule=project-visibility",
    "/findings?project=105",
    "/findings?state=open&rule_type=gitlab.labels.consistent",
  ])("round-trips %s through the URL", (path) => {
    const query = new URLSearchParams(path.split("?")[1]);
    expect(writeFindingFilters(readFindingFilters(query)).toString()).toBe(query.toString());
  });

  it("shows owners and deadlines and filters overdue findings of mine", async () => {
    api({
      "GET /api/v1/findings?overdue=true&owner=me&limit=50": () =>
        page([
          finding(1, {
            owner: { id: 1, name: "Ada Lovelace" },
            due_on: "2026-11-20",
            due_source: "default",
            overdue: true,
          }),
        ]),
    });
    renderAt("/findings?overdue=true&owner=me");

    const table = await screen.findByRole("table", { name: "Findings" });
    const row = within(table).getByRole("rowheader", { name: "platform/p1" }).closest("tr");
    expect(row).toHaveTextContent("Ada Lovelace");
    expect(row).toHaveTextContent("2026-11-20Overdue");
    const form = screen.getByRole("form", { name: "Filter findings" });
    expect(within(form).getByLabelText("Deadline")).toHaveValue("true");
    expect(within(form).getByLabelText("Owner")).toHaveValue("me");
    expect(readFindingFilters(new URLSearchParams("overdue=maybe&owner=bob"))).toEqual({});
  });

  it("drops filter values the API would reject", () => {
    const filters = readFindingFilters(
      new URLSearchParams({
        state: "closed",
        outcome: "maybe",
        severity: "urgent",
        project: "-3",
        rule: "r".repeat(64),
        rule_type: "Not a type",
      }),
    );
    expect(filters).toEqual({});
  });

  it("applies and clears filters", async () => {
    const user = userEvent.setup();
    const calls = api({
      [ALL]: () => page([finding(1)]),
      "GET /api/v1/findings?severity=critical&project=105&rule=protected-default-branch&limit=50":
        () => page([]),
    });
    const router = renderAt("/findings");
    await screen.findByRole("rowheader", { name: "platform/p1" });

    await user.selectOptions(screen.getByRole("combobox", { name: "Severity" }), "critical");
    await user.type(screen.getByRole("textbox", { name: "Rule ID" }), "protected-default-branch");
    await pick(user, "Project", "acme/api");
    await user.click(screen.getByRole("button", { name: "Apply filters" }));

    expect(await screen.findByText("No findings match these filters.")).toBeInTheDocument();
    expect(router.state.location.search).toBe(
      "?severity=critical&project=105&rule=protected-default-branch",
    );
    expect(calls.map((call) => call.url)).toContain(
      "/api/v1/findings?severity=critical&project=105&rule=protected-default-branch&limit=50",
    );

    await user.click(screen.getByRole("link", { name: "Clear" }));
    expect(router.state.location.search).toBe("");
    expect(await screen.findByRole("rowheader", { name: "platform/p1" })).toBeInTheDocument();
  });

  it("loads more pages on request", async () => {
    const user = userEvent.setup();
    api({
      [ALL]: () => page([finding(1), finding(2)], 2),
      "GET /api/v1/findings?after_id=2&limit=50": () => page([finding(3)]),
    });
    renderAt("/findings");

    expect(await screen.findByText("Showing 2 findings (more available).")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Load more findings" }));

    expect(await screen.findByRole("rowheader", { name: "platform/p3" })).toBeInTheDocument();
    expect(screen.getByText("Showing 3 findings.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Load more findings" })).not.toBeInTheDocument();
  });

  it("does not present an empty list as compliance", async () => {
    api({ [ALL]: () => page([]) });
    renderAt("/findings");

    expect(
      await screen.findByText(/No findings yet\. .*it does not mean every rule passed\./),
    ).toBeInTheDocument();
  });

  it("shows saved views with counts and each filter as a removable chip", async () => {
    api({
      [OPEN]: () => page([finding(1), finding(2)]),
      "GET /api/v1/findings?state=open&severity=high&limit=50": () => page([finding(1)]),
      "GET /api/v1/findings*": () => page([]),
    });
    renderAt("/findings?state=open&severity=high");

    const views = await screen.findByRole("navigation", { name: "Finding views" });
    expect(await within(views).findByRole("link", { name: /^Open:\s*2$/ })).toHaveAttribute(
      "href",
      "/findings?state=open",
    );
    expect(within(views).queryByRole("link", { current: "page" })).not.toBeInTheDocument();
    const chips = screen.getByRole("list", { name: "Active filters" });
    expect(
      within(chips).getByRole("link", { name: "Remove filter Severity: High" }),
    ).toHaveAttribute("href", "/findings?state=open");
    expect(within(chips).getByRole("link", { name: "Remove filter State: Open" })).toHaveAttribute(
      "href",
      "/findings?severity=high",
    );
  });

  it("groups findings by rule, each rule one fix for all its projects", async () => {
    api({
      [OPEN]: () => page([finding(1), finding(2), finding(3, { rule_id: "two-approvals" })]),
    });
    renderAt("/findings?state=open&group=rule");

    const table = await screen.findByRole("table", { name: "Findings by rule" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("project-visibility");
    expect(
      within(rows[0] as HTMLElement).getByRole("link", {
        name: "2 findings for project-visibility in corporate-default",
      }),
    ).toHaveAttribute(
      "href",
      "/findings?state=open&policy=corporate-default&rule=project-visibility",
    );
    expect(
      within(screen.getByRole("navigation", { name: "Show findings as" })).getByRole("link", {
        name: "List",
      }),
    ).toHaveAttribute("href", "/findings?state=open");
  });

  it("offers a retry when the API fails", async () => {
    const user = userEvent.setup();
    // The All view's count asks the same question, so the API fails until the retry.
    let failing = true;
    api({
      [ALL]: () => (failing ? json({ detail: "boom" }, 500) : page([finding(1)])),
    });
    renderAt("/findings");

    expect(await screen.findByText("The API returned an error (500).")).toBeInTheDocument();
    failing = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("rowheader", { name: "platform/p1" })).toBeInTheDocument();
  });

  it("keeps showing results quietly when evaluation is stale", async () => {
    api({
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness({ status: "stale" })),
      [ALL]: () => page([finding(1)]),
    });
    renderAt("/findings");

    expect(
      await screen.findByRole("heading", { name: "Policy evaluation: Showing last results" }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/not current compliance/)).not.toBeInTheDocument();
  });
});

describe("findings for a tag", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("says the list is limited to a tag and links to the whole list", async () => {
    api({ [TAGGED]: () => page([finding(1)]), [OPEN]: () => page([]) });
    const user = userEvent.setup();
    const router = renderAt("/findings?state=open&tag=team:payments");

    expect(await screen.findByText(/Projects tagged team=payments only\./)).toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Remove the tag filter" }));

    expect(router.state.location.search).toBe("?state=open");
    expect(screen.queryByText(/Projects tagged/)).not.toBeInTheDocument();
  });
});
