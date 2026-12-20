import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { issueProvider, type ChangeRequestPage, type SavedRequest } from "../api/changeRequests";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";
import { formatDay } from "./ChangeRequestsPage";

const page: ChangeRequestPage = {
  cannot_tell: 2,
  items: [
    {
      key: "two_factor:instance",
      change: "Shorten the instance's two-factor authentication grace period to 48 hours or less",
      who: "instance_admin",
      who_scope: "https://gitlab.example.test",
      who_text: "A GitLab instance administrator",
      saved: null,
      kind: "setting",
      severity: "high",
      baluarte_fix: false,
      finding_count: 20,
      clears_on: null,
      places: [
        {
          label: "the GitLab instance",
          url: "https://gitlab.example.test/admin/application_settings/general",
          finding_ids: [1, 2],
          detail: null,
          clears_on: null,
        },
      ],
    },
    {
      key: "visibility",
      change: "Set visibility to private or internal",
      who: "project_maintainer",
      who_scope: "",
      who_text: "A maintainer of each project",
      saved: {
        id: 7,
        state: "sent",
        sent_via: "export",
        sent_at: "2026-12-18T10:00:00Z",
        issue_url: null,
        new_findings: 1,
        suggested_project: null,
      },
      kind: "setting",
      severity: "high",
      baluarte_fix: true,
      finding_count: 6,
      clears_on: null,
      places: Array.from({ length: 6 }, (_, n) => ({
        label: `acme/p${String(n + 1)}`,
        url: `https://gitlab.example.test/acme/p${String(n + 1)}/edit`,
        finding_ids: [10 + n],
        detail: null,
        clears_on: null,
      })),
    },
    {
      key: "past:reviewed",
      change: "Past changes reached the default branch without review",
      who: "project_maintainer",
      who_scope: "acme/web",
      who_text: "A maintainer of acme/web",
      saved: null,
      kind: "past_activity",
      severity: "high",
      baluarte_fix: false,
      finding_count: 1,
      clears_on: "2027-03-19",
      places: [
        {
          label: "acme/web",
          url: "https://gitlab.example.test/acme/web/-/settings/repository",
          finding_ids: [30],
          detail: "To stop new ones: require approval from someone other than the author.",
          clears_on: "2027-03-19",
        },
      ],
    },
  ],
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ChangeRequestsPage", () => {
  it("lists each change with who makes it, where and what it clears", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/change-requests": () => json(page),
      "GET /api/v1/change-requests/saved?state=active": () => json({ items: [] }),
      "GET /api/v1/change-requests/issues": () =>
        json({
          available: false,
          reason: "Opening GitLab issues is switched off.",
          provider: "gitlab",
        }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/changes-to-request"] });
    render(<RouterProvider router={router} />);

    const instance = await screen.findByRole("article", {
      name: /two-factor authentication grace period/,
    });
    expect(within(instance).getByText("A GitLab instance administrator")).toBeInTheDocument();
    expect(within(instance).getByText(/20 findings/)).toBeInTheDocument();
    expect(within(instance).getByRole("link", { name: /the GitLab instance/ })).toHaveAttribute(
      "href",
      "https://gitlab.example.test/admin/application_settings/general",
    );
    expect(screen.getByText(/3 changes would clear 27 open findings/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "2 findings" })).toHaveAttribute(
      "href",
      "/findings?state=open&outcome=unknown",
    );

    const visibility = screen.getByRole("article", {
      name: "Set visibility to private or internal",
    });
    expect(within(visibility).getByText("1 more")).toBeInTheDocument();
    expect(within(visibility).getByRole("link", { name: "plan a fix" })).toHaveAttribute(
      "href",
      "/fixes",
    );

    const past = screen.getByRole("article", { name: /without review/ });
    expect(within(past).getByText(/by 19 Mar 2027/)).toBeInTheDocument();
    expect(within(past).getByRole("link", { name: "finding 30" })).toHaveAttribute(
      "href",
      "/findings/30",
    );
    expect(screen.getByRole("heading", { name: "Past activity" })).toBeInTheDocument();
  });

  it("saves a change as a request and copies a saved one as text", async () => {
    const user = userEvent.setup();
    const planner = { ...analyst, permissions: [...analyst.permissions, "remediation:plan"] };
    const saved: SavedRequest = {
      id: 7,
      key: "visibility",
      change: "Set visibility to private or internal",
      who: "project_maintainer",
      who_scope: "",
      who_text: "A maintainer of each project",
      kind: "setting",
      severity: "high",
      clears_on: null,
      state: "sent",
      created_at: "2026-12-18T09:00:00Z",
      created_by: "Ada Lovelace",
      sent_via: "export",
      sent_at: "2026-12-18T10:00:00Z",
      sent_by: "Ada Lovelace",
      issue_url: null,
      done_at: null,
      withdrawn_at: null,
      withdrawn_by: null,
      withdraw_note: null,
      places: page.items[1]?.places ?? [],
      open_findings: 6,
      resolved_findings: 0,
      suggested_project: "acme/p1",
    };
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(planner),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/change-requests": () => json(page),
      "GET /api/v1/change-requests/saved?state=active": () => json({ items: [saved] }),
      "POST /api/v1/change-requests/saved": () => json(saved),
      "GET /api/v1/change-requests/saved/7/message": () =>
        json({ subject: saved.change, body: "Set visibility to private or internal\n\nWho: ..." }),
      "POST /api/v1/change-requests/saved/7/sent": () => json(saved),
      "GET /api/v1/change-requests/issues": () =>
        json({ available: true, reason: null, provider: "gitlab" }),
      "POST /api/v1/change-requests/saved/7/issue": () =>
        json({
          ...saved,
          sent_via: "gitlab_issue",
          issue_url: "https://gitlab.example.test/acme/p1/-/issues/9",
        }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/changes-to-request"] });
    render(<RouterProvider router={router} />);

    const instance = await screen.findByRole("article", {
      name: /two-factor authentication grace period/,
    });
    await user.click(within(instance).getByRole("button", { name: "Save as request" }));
    const post = calls.find(
      (c) => c.url === "/api/v1/change-requests/saved" && c.init?.method === "POST",
    );
    expect(post?.init?.body).toBe(JSON.stringify({ key: "two_factor:instance" }));

    const [tracked] = await screen.findAllByRole("article", {
      name: "Set visibility to private or internal",
    });
    if (!tracked) throw new Error("no request card");
    expect(within(tracked).getByRole("button", { name: /Add 1 new finding/ })).toBeInTheDocument();
    await user.click(within(tracked).getByRole("button", { name: "Copy as text" }));
    expect(await screen.findByLabelText("Message")).toHaveValue(
      "Set visibility to private or internal\n\nWho: ...",
    );
    await user.click(screen.getByRole("button", { name: "Copy and mark sent" }));
    expect(await screen.findByText(/Recorded as sent|Copied and recorded/)).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/api/v1/change-requests/saved/7/sent")).toBe(true);
    const closeButton = screen.getAllByRole("button", { name: "Close" }).at(-1);
    if (closeButton) await user.click(closeButton);

    const savedCard = screen
      .getAllByRole("article", { name: "Set visibility to private or internal" })
      .at(-1);
    if (!savedCard) throw new Error("no saved card");
    await user.click(within(savedCard).getByRole("button", { name: "Open as GitLab issue" }));
    await user.click(await screen.findByRole("button", { name: "Open issue" }));
    const issue = calls.find((c) => c.url === "/api/v1/change-requests/saved/7/issue");
    expect(issue?.init?.body).toBe(JSON.stringify({ project: "acme/p1" }));
    expect(await screen.findByRole("link", { name: /issues\/9/ })).toHaveAttribute(
      "href",
      "https://gitlab.example.test/acme/p1/-/issues/9",
    );
  });

  it("names where issues are opened by the connection's provider", () => {
    expect(issueProvider({ available: true, reason: null, provider: "github" })).toBe("GitHub");
    expect(issueProvider({ available: true, reason: null, provider: "gitlab" })).toBe("GitLab");
    expect(issueProvider(null)).toBe("GitLab");
  });

  it("formats a day in UTC", () => {
    expect(formatDay("2027-03-06")).toBe("6 Mar 2027");
  });
});
