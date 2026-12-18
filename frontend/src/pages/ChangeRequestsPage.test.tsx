import { render, screen, within } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { whoText, type ChangeRequestPage } from "../api/changeRequests";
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

describe("whoText", () => {
  it("names the person by role and scope", () => {
    expect(whoText("group_owner", "acme")).toBe("An owner of group acme");
    expect(whoText("project_maintainer", "")).toBe("A maintainer of each project");
    expect(whoText("policy_project_maintainer", "acme")).toBe(
      "A maintainer of group acme's security policy project",
    );
  });
});

describe("ChangeRequestsPage", () => {
  it("lists each change with who makes it, where and what it clears", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/change-requests": () => json(page),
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

  it("formats a day in UTC", () => {
    expect(formatDay("2027-03-06")).toBe("6 Mar 2027");
  });
});
