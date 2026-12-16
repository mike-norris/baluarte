import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Account, AccountList } from "../api/accounts";
import type { WorkspaceInfo } from "../api/workspace";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi, type Call } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const admin: CurrentUser = {
  ...analyst,
  user_id: 1,
  roles: ["admin"],
  permissions: [...analyst.permissions, "settings:manage", "users:manage"],
};

const workspace = (slug: string, name: string): WorkspaceInfo => ({
  slug,
  name,
  default: slug === "default",
  roles: ["admin"],
  group_roles: null,
  connections: [],
});

function account(overrides: Partial<Account>): Account {
  return {
    user_id: 2,
    username: "bea",
    display_name: "Bea",
    email: null,
    builtin: false,
    disabled: false,
    must_change_password: false,
    locked: false,
    mfa_enrolled: false,
    roles: { default: ["analyst"] },
    created_at: "2026-12-01T00:00:00Z",
    last_login_at: null,
    ...overrides,
  };
}

const builtin = account({
  user_id: 1,
  username: "admin",
  display_name: "Built-in administrator",
  builtin: true,
  roles: { default: ["admin"] },
});

function api(accounts: Account[], extra: Record<string, (init?: RequestInit) => Response> = {}) {
  const list: AccountList = { accounts, provider_admins: false };
  return mockApi({
    "GET /api/v1/auth/me": () => json(admin),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    "GET /api/v1/workspaces": () =>
      json({
        workspaces: [workspace("default", "Default"), workspace("acme", "Acme")],
        can_manage: true,
      }),
    "GET /api/v1/accounts": () => json(list),
    ...extra,
  });
}

function renderAt(path: string) {
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />);
}

function body(call: Call | undefined): unknown {
  return JSON.parse(String(call?.init?.body ?? "null"));
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("AccountsPage", () => {
  it("lists accounts with their roles and state, and none of the actions on your own", async () => {
    api([builtin, account({ locked: true, must_change_password: true })]);
    renderAt("/accounts");

    const own = (await screen.findByText(/Built-in administrator \(admin\)/)).closest("tr");
    expect(own).not.toBeNull();
    expect(within(own as HTMLElement).getByText("(you)")).toBeInTheDocument();
    expect(within(own as HTMLElement).getByText("Built-in")).toBeInTheDocument();
    expect(within(own as HTMLElement).queryByRole("button", { name: /Delete/ })).toBeNull();

    const bea = screen.getByText("Bea (bea)").closest("tr") as HTMLElement;
    expect(within(bea).getByText("Default:")).toBeInTheDocument();
    expect(within(bea).getByText("Analyst")).toBeInTheDocument();
    expect(within(bea).getByText("Locked")).toBeInTheDocument();
    expect(within(bea).getByText("New password due")).toBeInTheDocument();
    expect(within(bea).getByRole("button", { name: "Delete Bea (bea)" })).toBeInTheDocument();
  });

  it("includes analyst, auditor and manager in administrator, never finance", async () => {
    const user = userEvent.setup();
    api([builtin]);
    renderAt("/accounts");
    await user.click(await screen.findByRole("button", { name: "Create an account" }));
    const panel = screen.getByRole("dialog", { name: "Create a local account" });
    const roles = within(panel).getByRole("group", { name: "Roles in Acme" });
    const box = (name: string) => within(roles).getByRole("checkbox", { name });

    await user.click(box("Auditor"));
    await user.click(box("Administrator"));

    for (const name of ["Analyst", "Auditor", "Manager"]) {
      expect(box(name)).toBeChecked();
      expect(box(name)).toBeDisabled();
    }
    expect(box("Finance")).toBeEnabled();
    expect(box("Finance")).not.toBeChecked();

    await user.click(box("Administrator"));
    expect(box("Auditor")).toBeEnabled();
    expect(box("Auditor")).not.toBeChecked();
  });

  it("creates an account with roles per workspace", async () => {
    const user = userEvent.setup();
    const calls = api([builtin], {
      "POST /api/v1/accounts": () =>
        json(account({ username: "cy", display_name: "cy", roles: { acme: ["auditor"] } })),
    });
    renderAt("/accounts");

    await user.click(await screen.findByRole("button", { name: "Create an account" }));
    const panel = screen.getByRole("dialog", { name: "Create a local account" });
    const submit = within(panel).getByRole("button", { name: "Create the account" });
    expect(submit).toBeDisabled();
    await user.type(within(panel).getByLabelText(/Username/), "cy");
    await user.type(within(panel).getByLabelText(/Temporary password/), "temporary-passphrase-1");
    const acme = within(panel).getByRole("group", { name: "Roles in Acme" });
    await user.click(within(acme).getByRole("checkbox", { name: "Auditor" }));
    await user.click(submit);

    expect(await screen.findByText(/cy was created/)).toBeInTheDocument();
    expect(body(calls.find((call) => call.init?.method === "POST"))).toEqual({
      username: "cy",
      display_name: null,
      email: null,
      password: "temporary-passphrase-1",
      roles: { acme: ["auditor"] },
    });
  });

  it("shows why the last administrator cannot be disabled", async () => {
    const user = userEvent.setup();
    api(
      [account({ user_id: 3, username: "cy", display_name: null, roles: { default: ["admin"] } })],
      {
        "POST /api/v1/accounts/3/disable": () =>
          json({ detail: "This is the last enabled local administrator" }, 409),
      },
    );
    renderAt("/accounts");

    await user.click(await screen.findByRole("button", { name: "Disable cy" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This is the last enabled local administrator",
    );
  });

  it("deletes an account after confirming", async () => {
    const user = userEvent.setup();
    const calls = api([builtin, account({})], {
      "DELETE /api/v1/accounts/2": () => new Response(null, { status: 204 }),
    });
    renderAt("/accounts");

    await user.click(await screen.findByRole("button", { name: "Delete Bea (bea)" }));
    const dialog = screen.getByRole("dialog", { name: "Delete the account" });
    expect(within(dialog).getByText(/keep their name/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Delete bea" }));

    expect(await screen.findByText("Bea (bea) was deleted.")).toBeInTheDocument();
    expect(calls.some((call) => call.init?.method === "DELETE")).toBe(true);
  });

  it("resets a password with a temporary one", async () => {
    const user = userEvent.setup();
    const calls = api([builtin, account({})], {
      "POST /api/v1/accounts/2/password": () => new Response(null, { status: 204 }),
    });
    renderAt("/accounts");

    await user.click(await screen.findByRole("button", { name: "Reset Bea (bea)'s password" }));
    const dialog = screen.getByRole("dialog", { name: "Reset the password" });
    await user.type(within(dialog).getByLabelText(/Temporary password/), "another-temporary-1");
    await user.click(within(dialog).getByRole("button", { name: "Reset the password" }));

    expect(await screen.findByText(/password was reset/)).toBeInTheDocument();
    expect(body(calls.find((call) => call.url.endsWith("/password")))).toEqual({
      password: "another-temporary-1",
    });
  });

  it("is only for administrators who manage accounts", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    });
    renderAt("/accounts");

    expect(
      await screen.findByText(/Only administrators of the default workspace/),
    ).toBeInTheDocument();
  });
});
