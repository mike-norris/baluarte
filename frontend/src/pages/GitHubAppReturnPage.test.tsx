import { render, screen } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi, type Call } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const admin: CurrentUser = {
  ...analyst,
  roles: ["admin"],
  permissions: [...analyst.permissions, "settings:manage"],
};

type Routes = Record<string, (init?: RequestInit) => Response>;

function api(extra: Routes): Call[] {
  return mockApi({
    "GET /api/v1/auth/me": () => json(admin),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    ...extra,
  });
}

function renderAt(path: string) {
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />);
}

afterEach(() => vi.unstubAllGlobals());

describe("GitHubAppReturnPage", () => {
  it("exchanges GitHub's code once and offers the install", async () => {
    const calls = api({
      "POST /api/v1/connections/github/app/conversion": () =>
        json({
          id: 3,
          organization: "acme",
          app_id: 42,
          slug: "baluarte-acme",
          created_at: "2026-12-05T10:00:00Z",
          install_url: "https://github.com/apps/baluarte-acme/installations/new",
        }),
    });
    renderAt("/connections/github-app?code=c1&state=s1");
    expect(await screen.findByText(/GitHub created baluarte-acme for acme/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Install on GitHub" })).toHaveAttribute(
      "href",
      "https://github.com/apps/baluarte-acme/installations/new",
    );
    const sent = calls.filter((call) => call.url.endsWith("/github/app/conversion"));
    expect(sent).toHaveLength(1);
    expect(JSON.parse(String(sent[0]?.init?.body))).toEqual({ code: "c1", state: "s1" });
  });

  it("connects the installation GitHub sends back", async () => {
    const calls = api({
      "POST /api/v1/connections/github/app/installation": () =>
        json(
          {
            id: 9,
            provider: "github",
            name: null,
            url: "https://github.com/acme",
            primary: false,
            source: "connections_page",
            paused: false,
            token: "configured",
            timeout_seconds: 15,
            sync_interval_minutes: 360,
            allow_private_network: false,
            auth_kind: "app",
            app_id: 42,
            installation_id: 777,
          },
          201,
        ),
    });
    renderAt("/connections/github-app?installation_id=777&setup_action=install");
    expect(await screen.findByText(/is connected through the App/)).toBeInTheDocument();
    const sent = calls.find((call) => call.url.endsWith("/github/app/installation"));
    expect(JSON.parse(String(sent?.init?.body))).toEqual({ installation_id: 777 });
  });

  it("shows why GitHub's return was refused", async () => {
    api({
      "POST /api/v1/connections/github/app/conversion": () =>
        json({ detail: "This GitHub App setup is more than an hour old; start again" }, 422),
    });
    renderAt("/connections/github-app?code=c1&state=s1");
    expect(await screen.findByText(/more than an hour old/)).toBeInTheDocument();
  });

  it("explains itself when opened directly", async () => {
    const calls = api({});
    renderAt("/connections/github-app");
    expect(await screen.findByText(/GitHub sends you here/)).toBeInTheDocument();
    expect(calls.some((call) => call.init?.method === "POST")).toBe(false);
  });
});
