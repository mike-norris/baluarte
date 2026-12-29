import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Connection } from "../api/connections";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { healthSentence } from "./ConnectionsPage";
import { analyst, json, mockApi, type Call } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness, kind } from "../test/freshness";

const admin: CurrentUser = {
  ...analyst,
  roles: ["admin"],
  permissions: [...analyst.permissions, "settings:manage"],
};

function connection(id: number, extra: Partial<Connection> = {}): Connection {
  return {
    id,
    provider: "gitlab",
    name: null,
    url: "https://gitlab.example.test",
    primary: true,
    source: "deployment",
    paused: false,
    token: "configured",
    timeout_seconds: 15,
    sync_interval_minutes: 360,
    allow_private_network: false,
    version: "17.5.1",
    edition: "ee",
    created_at: "2026-10-01T00:00:00Z",
    health: "fresh",
    collections: { capabilities: kind("fresh"), groups: kind("fresh"), projects: kind("fresh") },
    ...extra,
  };
}

const primary = connection(1);
const second = connection(2, {
  name: "EU GitLab",
  url: "https://eu.example.test",
  primary: false,
  source: "connections_page",
  sync_interval_minutes: 60,
  health: "failed",
  collections: {
    capabilities: kind("failed", {
      last_run: {
        id: 9,
        kind: "capabilities",
        status: "failed",
        started_at: "2026-10-29T06:00:00Z",
        finished_at: "2026-10-29T06:00:01Z",
        seen: 0,
        error: "GitLab returned 401",
      },
    }),
    groups: kind("never"),
    projects: kind("never"),
  },
});

type Routes = Record<string, (init?: RequestInit) => Response>;

function api(user: CurrentUser, extra: Routes = {}): Call[] {
  return mockApi({
    "GET /api/v1/auth/me": () => json(user),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    "GET /api/v1/connections": () => json({ connections: [primary, second] }),
    ...extra,
  });
}

function renderAt(path: string) {
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />);
}

function body(call: Call | undefined): unknown {
  return JSON.parse(String(call?.init?.body ?? "null"));
}

function webhook(configured: boolean, relay: unknown = null) {
  return {
    relay,
    configured,
    url: "https://baluarte.example.test/api/v1/webhooks/github/5",
    events: ["pull_request", "push"],
    deliveries: configured
      ? [
          {
            delivery_id: "d-1",
            event: "push",
            action: "none",
            repository_id: 1,
            status: "processed",
            received_at: "2026-11-21T10:00:00Z",
            processed_at: "2026-11-21T10:00:20Z",
            error: null,
            via: "relay",
          },
        ]
      : [],
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("connection health", () => {
  it("says in one sentence whether a connection works, with nothing to do when it cannot", () => {
    expect(healthSentence(primary)).toBe("Working: everything was collected on schedule.");
    expect(healthSentence(second)).toBe(
      "Showing the last values read. The last capabilities collection did not finish: GitLab returned 401.",
    );
    expect(healthSentence({ ...primary, paused: true })).toMatch(/^Paused/);
  });
});

describe("ConnectionsPage", () => {
  it("shows each connection's health, source and last error", async () => {
    api(admin);
    renderAt("/connections");

    const eu = await screen.findByRole("region", { name: "EU GitLab" });
    expect(within(eu).getAllByText("Showing last values")).toHaveLength(2); // badge, capabilities
    expect(within(eu).getByText("Added here")).toBeInTheDocument();
    expect(within(eu).getByText("Every 1 h")).toBeInTheDocument();
    expect(within(eu).getByText("GitLab returned 401")).toBeInTheDocument();
    const main = screen.getByRole("region", { name: "gitlab.example.test" });
    expect(within(main).getByText("Primary")).toBeInTheDocument();
    expect(within(main).getByText("Set in the deployment")).toBeInTheDocument();
    expect(within(main).queryByRole("button", { name: "Remove" })).not.toBeInTheDocument();
  });

  it("adds a connection with its token and never shows the token again", async () => {
    const added = connection(3, { name: "Lab", url: "https://lab.example.test", primary: false });
    const calls = api(admin, { "POST /api/v1/connections": () => json(added, 201) });
    renderAt("/connections");
    const form = await screen.findByRole("form", { name: "Add a GitLab connection" });

    await userEvent.type(within(form).getByLabelText("Name (optional)"), "Lab");
    await userEvent.type(within(form).getByLabelText("GitLab URL"), "https://lab.example.test");
    await userEvent.type(within(form).getByLabelText("Token (read_api)"), "glpat-secret");
    await userEvent.click(within(form).getByLabelText(/private network/));
    await userEvent.click(within(form).getByRole("button", { name: "Add connection" }));

    expect(await screen.findByText(/Lab added/)).toBeInTheDocument();
    const post = calls.find((call) => call.init?.method === "POST");
    expect(body(post)).toEqual({
      name: "Lab",
      url: "https://lab.example.test",
      token: "glpat-secret",
      timeout_seconds: 15,
      sync_interval_minutes: 360,
      allow_private_network: true,
    });
    expect(screen.queryByDisplayValue("glpat-secret")).not.toBeInTheDocument();
  });

  it("checks the form before sending", async () => {
    const calls = api(admin);
    renderAt("/connections");
    const form = await screen.findByRole("form", { name: "Add a GitLab connection" });

    await userEvent.type(within(form).getByLabelText("GitLab URL"), "http://plain.example.test");
    await userEvent.click(within(form).getByRole("button", { name: "Add connection" }));

    expect(await within(form).findByText(/starting https/)).toBeInTheDocument();
    expect(within(form).getByText(/read_api scope/)).toBeInTheDocument();
    expect(calls.some((call) => call.init?.method === "POST")).toBe(false);
  });

  it("shows the API's refusal of a private host", async () => {
    api(admin, {
      "POST /api/v1/connections": () =>
        json({ detail: "eu.example.test resolves to the private address 10.0.0.5" }, 422),
    });
    renderAt("/connections");
    const form = await screen.findByRole("form", { name: "Add a GitLab connection" });

    await userEvent.type(within(form).getByLabelText("GitLab URL"), "https://eu.example.test");
    await userEvent.type(within(form).getByLabelText("Token (read_api)"), "glpat-x");
    await userEvent.click(within(form).getByRole("button", { name: "Add connection" }));

    expect(await within(form).findByText(/private address 10.0.0.5/)).toBeInTheDocument();
  });

  it("tests, pauses and removes an added connection", async () => {
    const calls = api(admin, {
      "POST /api/v1/connections/2/diagnostics": () =>
        json({
          status: "failed",
          checked_at: "2026-10-29T07:00:00Z",
          gitlab_url: "https://eu.example.test",
          version: null,
          checks: [{ id: "connectivity", status: "failed", summary: "The token was rejected" }],
        }),
      "PATCH /api/v1/connections/2": () => json({ ...second, paused: true }),
      "DELETE /api/v1/connections/2": () => new Response(null, { status: 204 }),
    });
    renderAt("/connections");
    const eu = await screen.findByRole("region", { name: "EU GitLab" });

    await userEvent.click(within(eu).getByRole("button", { name: "Test connection" }));
    expect(await within(eu).findByText("The token was rejected")).toBeInTheDocument();
    expect(within(eu).getByText("Test failed")).toBeInTheDocument();

    await userEvent.click(within(eu).getByRole("button", { name: "Pause" }));
    expect(await screen.findByText("EU GitLab paused.")).toBeInTheDocument();
    expect(body(calls.find((call) => call.init?.method === "PATCH"))).toEqual({ paused: true });

    await userEvent.click(
      within(await screen.findByRole("region", { name: "EU GitLab" })).getByRole("button", {
        name: "Remove",
      }),
    );
    const dialog = await screen.findByRole("dialog", { name: "Remove EU GitLab?" });
    expect(within(dialog).getByText(/evidence stay/)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole("button", { name: "Remove connection" }));
    expect(await screen.findByText(/EU GitLab removed/)).toBeInTheDocument();
    expect(calls.some((call) => call.init?.method === "DELETE")).toBe(true);
  });

  it("assumes Free for a Bitbucket workspace until an administrator acknowledges a paid plan", async () => {
    const workspace = connection(3, {
      provider: "bitbucket",
      name: "Team workspace",
      url: "https://bitbucket.org/team",
      primary: false,
      source: "connections_page",
      version: "bitbucket.org",
      edition: null,
      paid_plan: false,
    });
    const calls = api(admin, {
      "GET /api/v1/connections": () => json({ connections: [primary, workspace] }),
      "PATCH /api/v1/connections/3": () => json({ ...workspace, paid_plan: true }),
    });
    renderAt("/connections");
    const card = await screen.findByRole("region", { name: "Team workspace" });
    expect(within(card).getByText("Free (assumed)")).toBeInTheDocument();
    expect(within(card).getByText(/required approvals show as unsupported/)).toBeInTheDocument();

    await userEvent.click(within(card).getByRole("button", { name: "Acknowledge a paid plan" }));

    expect(await screen.findByText(/Paid plan acknowledged/)).toBeInTheDocument();
    expect(body(calls.find((call) => call.init?.method === "PATCH"))).toEqual({ paid_plan: true });
  });

  it("sets up a Bitbucket webhook with Bitbucket's words", async () => {
    const workspace = connection(3, {
      provider: "bitbucket",
      name: "Team workspace",
      url: "https://bitbucket.org/team",
      primary: false,
      source: "connections_page",
      version: "bitbucket.org",
      edition: null,
      paid_plan: false,
    });
    const hook = {
      ...webhook(false),
      url: "https://baluarte.example.test/api/v1/webhooks/bitbucket/3",
      events: ["repo:push", "pullrequest:fulfilled"],
    };
    api(admin, {
      "GET /api/v1/connections": () => json({ connections: [primary, workspace] }),
      "GET /api/v1/connections/3/webhook": () => json(hook),
      "POST /api/v1/connections/3/webhook": () =>
        json({ url: hook.url, secret: "shown-once", events: hook.events }, 201),
    });
    renderAt("/connections");
    const card = await screen.findByRole("region", { name: "Team workspace" });
    const panel = await within(card).findByRole("region", { name: "Webhook" });
    expect(await within(panel).findByText("How Bitbucket reaches Baluarte")).toBeInTheDocument();

    await userEvent.click(within(panel).getByRole("button", { name: "Set up webhook" }));

    expect(await within(panel).findByText("shown-once")).toBeInTheDocument();
    expect(
      within(panel).getByText(/each repository's settings, then Webhooks/),
    ).toBeInTheDocument();
    expect(within(panel).queryByText("application/json")).not.toBeInTheDocument();
    expect(within(panel).getByText("repo:push, pullrequest:fulfilled")).toBeInTheDocument();
  });

  it("does not offer a plan for GitLab connections", async () => {
    api(admin);
    renderAt("/connections");
    const eu = await screen.findByRole("region", { name: "EU GitLab" });
    expect(within(eu).queryByRole("button", { name: /paid plan/ })).not.toBeInTheDocument();
  });

  it("collects a connection now", async () => {
    const calls = api(admin, {
      "POST /api/v1/connections/2/collect": () => json({ job_ids: [4, 5, 6] }, 202),
    });
    renderAt("/connections");
    const eu = await screen.findByRole("region", { name: "EU GitLab" });

    await userEvent.click(within(eu).getByRole("button", { name: "Collect now" }));

    expect(await screen.findByText("Collection of EU GitLab queued.")).toBeInTheDocument();
    expect(calls.some((call) => call.url.endsWith("/connections/2/collect"))).toBe(true);
  });
  it("adds a GitHub organization with a fine-grained token", async () => {
    const added = connection(4, {
      provider: "github",
      url: "https://github.com/acme",
      primary: false,
      source: "connections_page",
      version: "github.com",
      edition: null,
    });
    const calls = api(admin, { "POST /api/v1/connections/github": () => json(added, 201) });
    renderAt("/connections");
    const form = await screen.findByRole("form", { name: "Add a GitHub organization" });

    await userEvent.selectOptions(within(form).getByLabelText("Read it with"), "token");
    await userEvent.click(within(form).getByRole("button", { name: "Add organization" }));
    expect(await within(form).findByText(/organization's name/)).toBeInTheDocument();
    expect(calls.some((call) => call.init?.method === "POST")).toBe(false);

    await userEvent.type(within(form).getByLabelText("Organization on github.com"), "acme");
    await userEvent.type(within(form).getByLabelText("Token"), "github_pat_example");
    await userEvent.click(within(form).getByRole("button", { name: "Add organization" }));

    expect(await screen.findByText(/github\.com\/acme added/)).toBeInTheDocument();
    const post = calls.find((call) => call.url.endsWith("/connections/github"));
    expect(body(post)).toEqual({
      name: "",
      organization: "acme",
      auth_kind: "token",
      secret: "github_pat_example",
      timeout_seconds: 15,
      sync_interval_minutes: 360,
    });
  });

  it("creates the GitHub App by posting its manifest to github.com", async () => {
    const posted: { action: string; manifest: string | null }[] = [];
    const submit = vi.spyOn(HTMLFormElement.prototype, "submit").mockImplementation(function (
      this: HTMLFormElement,
    ) {
      posted.push({
        action: this.action,
        manifest: new FormData(this).get("manifest") as string | null,
      });
    });
    const action = "https://github.com/organizations/acme/settings/apps/new?state=s1";
    const calls = api(admin, {
      "POST /api/v1/connections/github/app": () => json({ action, manifest: '{"name":"x"}' }),
    });
    renderAt("/connections");
    const form = await screen.findByRole("form", { name: "Add a GitHub organization" });
    expect(within(form).queryByLabelText(/App ID|Installation ID|Private key/)).toBeNull();

    await userEvent.type(within(form).getByLabelText("Organization on github.com"), "acme");
    await userEvent.click(within(form).getByRole("button", { name: "Create the App on GitHub" }));

    await vi.waitFor(() => expect(posted).toHaveLength(1));
    expect(posted[0]).toEqual({ action, manifest: '{"name":"x"}' });
    const start = calls.find(
      (call) => call.init?.method === "POST" && call.url.endsWith("/connections/github/app"),
    );
    expect(body(start)).toEqual({ organization: "acme", name: "" });
    submit.mockRestore();
  });

  it("lists Apps waiting to be installed, to install or forget", async () => {
    let waiting = [
      {
        id: 3,
        organization: "acme",
        app_id: 42,
        slug: "baluarte-acme",
        created_at: "2026-12-05T10:00:00Z",
        install_url: "https://github.com/apps/baluarte-acme/installations/new",
      },
    ];
    const calls = api(admin, {
      "GET /api/v1/connections/github/app": () => json(waiting),
      "DELETE /api/v1/connections/github/app/3": () => {
        waiting = [];
        return new Response(null, { status: 204 });
      },
    });
    renderAt("/connections");
    const card = await screen.findByRole("region", {
      name: "GitHub Apps waiting to be installed",
    });
    expect(within(card).getByRole("link", { name: "Install on GitHub" })).toHaveAttribute(
      "href",
      "https://github.com/apps/baluarte-acme/installations/new",
    );
    await userEvent.click(within(card).getByRole("button", { name: "Forget…" }));
    await userEvent.click(within(card).getByRole("button", { name: "Forget" }));
    expect(await screen.findByText(/Delete the App on GitHub too/)).toBeInTheDocument();
    expect(calls.some((call) => call.init?.method === "DELETE")).toBe(true);
  });

  it("shows a GitHub connection without GitLab's diagnostics", async () => {
    const org = connection(5, {
      provider: "github",
      url: "https://github.com/acme",
      primary: false,
      source: "connections_page",
      version: "github.com",
      edition: null,
    });
    api(admin, {
      "GET /api/v1/connections": () => json({ connections: [org] }),
      "GET /api/v1/connections/5/webhook": () => json(webhook(false)),
    });
    renderAt("/connections");
    const card = await screen.findByRole("region", { name: "github.com/acme" });

    expect(within(card).getAllByText("GitHub").length).toBeGreaterThan(0);
    expect(within(card).queryByRole("button", { name: "Test connection" })).not.toBeInTheDocument();
    expect(within(card).getByRole("button", { name: "Collect now" })).toBeInTheDocument();
  });

  it("says whether fixes are allowed on a GitHub connection, and how to allow them", async () => {
    const github = { provider: "github", primary: false, source: "connections_page" } as const;
    const readOnly = connection(5, {
      ...github,
      url: "https://github.com/acme",
      auth_kind: "app",
      fixes: { writes_enabled: true, app: true, permission: "read", allowed: false },
    });
    const allowed = connection(6, {
      ...github,
      url: "https://github.com/beta",
      auth_kind: "app",
      fixes: { writes_enabled: true, app: true, permission: "write", allowed: true },
      change_sets: { writes_enabled: false, app: true, permission: "write", allowed: false },
    });
    api(admin, {
      "GET /api/v1/connections": () => json({ connections: [readOnly, allowed] }),
      "GET /api/v1/connections/5/webhook": () => json(webhook(false)),
      "GET /api/v1/connections/6/webhook": () => json(webhook(false)),
    });
    renderAt("/connections");

    const blocked = within(await screen.findByRole("region", { name: "github.com/acme" }));
    const fixes = within(blocked.getByRole("region", { name: "Fixes for findings" }));
    expect(fixes.getByText("Not allowed")).toBeInTheDocument();
    expect(fixes.getByText("Read only")).toBeInTheDocument();
    expect(fixes.getByText("To allow fixes")).toBeInTheDocument();

    const open = within(screen.getByRole("region", { name: "github.com/beta" }));
    const ready = within(open.getByRole("region", { name: "Fixes for findings" }));
    expect(ready.getByText("Allowed")).toBeInTheDocument();
    expect(ready.getByText("Read and write")).toBeInTheDocument();
    expect(ready.queryByText("To allow fixes")).not.toBeInTheDocument();

    const sets = within(open.getByRole("region", { name: "Change sets" }));
    expect(sets.getByText("Not allowed")).toBeInTheDocument();
    expect(sets.getByText("BALUARTE_GITHUB_TEMPLATE_WRITES")).toBeInTheDocument();
    expect(sets.getByText("Off: set by whoever runs this deployment")).toBeInTheDocument();
    expect(blocked.queryByRole("region", { name: "Change sets" })).not.toBeInTheDocument();
  });

  it("sets up a GitHub webhook, shows its secret once and lists deliveries", async () => {
    const org = connection(5, {
      provider: "github",
      url: "https://github.com/acme",
      primary: false,
      source: "connections_page",
      version: "github.com",
      edition: null,
    });
    let configured = false;
    const calls = api(admin, {
      "GET /api/v1/connections": () => json({ connections: [org] }),
      "GET /api/v1/connections/5/webhook": () => json(webhook(configured)),
      "POST /api/v1/connections/5/webhook": () => {
        configured = true;
        return json(
          {
            url: "https://baluarte.example.test/api/v1/webhooks/github/5",
            secret: "s3cret-value",
            events: ["pull_request", "push"],
          },
          201,
        );
      },
    });
    renderAt("/connections");
    const panel = await screen.findByRole("region", { name: "Webhook" });
    expect(await within(panel).findByText("Not set up")).toBeInTheDocument();

    await userEvent.click(within(panel).getByRole("button", { name: "Set up webhook" }));

    expect(await within(panel).findByText("s3cret-value")).toBeInTheDocument();
    expect(within(panel).getByText("pull_request, push")).toBeInTheDocument();
    expect(await within(panel).findByText("Set up")).toBeInTheDocument();
    expect(within(panel).getByText("push (none)")).toBeInTheDocument();
    expect(within(panel).getByRole("button", { name: "Rotate secret" })).toBeInTheDocument();
    const post = calls.find((call) => call.init?.method === "POST");
    expect(post?.url).toMatch(/\/connections\/5\/webhook$/);
  });

  it("pulls deliveries through a relay, shows the pull token once and tests it", async () => {
    const org = connection(5, {
      provider: "github",
      url: "https://github.com/acme",
      primary: false,
      source: "connections_page",
      version: "github.com",
      edition: null,
    });
    const address = "https://abc.supabase.co/functions/v1/baluarte-relay";
    let relay: unknown = null;
    const calls = api(admin, {
      "GET /api/v1/connections": () => json({ connections: [org] }),
      "GET /api/v1/connections/5/webhook": () => json(webhook(true, relay)),
      "PUT /api/v1/connections/5/webhook/relay": () => {
        relay = {
          url: address,
          created_by: "admin",
          created_at: "2026-12-05T10:00:00Z",
          last_pulled_at: "2026-12-05T10:00:10Z",
          last_success_at: "2026-12-05T10:00:10Z",
          last_error: null,
          waiting: 0,
          pulled: 3,
          refused: 1,
          last_refused_at: "2026-12-05T10:00:10Z",
          last_refusal: "delivery d-4: the signature does not match",
        };
        return json({ url: address, pull_token: "pull-t0ken", contract: "baluarte-relay/v1" });
      },
      "POST /api/v1/connections/5/webhook/relay/test": () =>
        json({ ok: true, waiting: 2, error: null }),
    });
    renderAt("/connections");
    const panel = await screen.findByRole("region", { name: "Webhook" });
    await userEvent.click(await within(panel).findByLabelText(/Through a relay/));
    await userEvent.type(within(panel).getByLabelText("Relay address"), address);
    await userEvent.click(within(panel).getByRole("button", { name: "Use this relay" }));

    expect(await within(panel).findByText("pull-t0ken")).toBeInTheDocument();
    expect(await within(panel).findByText("3 accepted, 1 refused")).toBeInTheDocument();
    expect(
      within(panel).getByText(/delivery d-4: the signature does not match/),
    ).toBeInTheDocument();
    expect(within(panel).getByText(address, { selector: "code" })).toBeInTheDocument();
    const put = calls.find((call) => call.init?.method === "PUT");
    expect(body(put)).toEqual({ url: address, new_token: false });

    await userEvent.click(within(panel).getByRole("button", { name: "Test relay" }));
    expect(
      await within(panel).findByText("The relay answered with 2 waiting."),
    ).toBeInTheDocument();
    expect(within(panel).getByText("Relay")).toBeInTheDocument();
  });
});
