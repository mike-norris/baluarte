import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { routes } from "../routes";
import { analyst, json, mockApi, type Call } from "../test/api";
import { localPath } from "./session";

const CSRF = "p".repeat(64);
const ANONYMOUS = { "GET /api/v1/auth/me": () => json({ detail: "Not authenticated" }, 401) };
const LOCAL_ONLY = { "GET /api/v1/auth/methods": () => json({ provider: false, local: true }) };
const REFUSED = "The username or password is not right, or the account cannot sign in.";

function renderAt(path: string) {
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: [path] })} />);
}

function sent(calls: Call[], url: string): { body: unknown; headers: Record<string, string> } {
  const call = calls.filter((c) => c.url === url && c.init?.method === "POST").at(-1);
  return {
    body: call?.init?.body ? JSON.parse(String(call.init.body)) : undefined,
    headers: (call?.init?.headers ?? {}) as Record<string, string>,
  };
}

const assign = vi.fn();

beforeEach(() => {
  assign.mockReset();
  vi.stubGlobal("location", { ...window.location, assign });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("local sign-in", () => {
  it("signs in with a password and goes where the API says", async () => {
    const calls = mockApi({
      ...ANONYMOUS,
      ...LOCAL_ONLY,
      "POST /api/v1/auth/local/login": () => json({ next: "/change-password" }),
    });
    const user = userEvent.setup();

    renderAt("/sign-in?return_to=%2Ffindings");
    await user.type(await screen.findByLabelText("Username"), " admin ");
    await user.type(screen.getByLabelText("Password"), "adminO123");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(assign).toHaveBeenCalledWith("/change-password");
    const { body, headers } = sent(calls, "/api/v1/auth/local/login");
    expect(body).toEqual({ username: "admin", password: "adminO123", return_to: "/findings" });
    expect(headers["X-Baluarte-Sign-In"]).toBe("1");
    // No identity provider: no single sign-on to offer.
    expect(screen.queryByRole("link", { name: /single sign-on/ })).not.toBeInTheDocument();
  });

  it("shows the API's refusal and clears the password", async () => {
    mockApi({
      ...ANONYMOUS,
      ...LOCAL_ONLY,
      "POST /api/v1/auth/local/login": () => json({ detail: REFUSED }, 401),
    });
    const user = userEvent.setup();

    renderAt("/sign-in");
    await user.type(await screen.findByLabelText("Username"), "ada");
    await user.type(screen.getByLabelText("Password"), "wrong");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(REFUSED);
    expect(screen.getByLabelText("Password")).toHaveValue("");
    expect(assign).not.toHaveBeenCalled();
  });

  it("offers both ways when both are configured", async () => {
    mockApi({
      ...ANONYMOUS,
      "GET /api/v1/auth/methods": () => json({ provider: true, local: true }),
    });

    renderAt("/sign-in");

    expect(await screen.findByLabelText("Username")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in with single sign-on" })).toBeInTheDocument();
  });

  it("offers GitHub when it is configured, keeping where the person was going", async () => {
    mockApi({
      ...ANONYMOUS,
      "GET /api/v1/auth/methods": () => json({ provider: false, local: true, github: true }),
    });

    renderAt("/sign-in?return_to=%2Ffindings");

    expect(await screen.findByLabelText("Username")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in with GitHub" })).toHaveAttribute(
      "href",
      "/api/v1/auth/github/login?return_to=%2Ffindings",
    );
    expect(screen.queryByRole("link", { name: /single sign-on/ })).not.toBeInTheDocument();
  });

  it("never returns to another site", () => {
    expect(localPath("/findings?open=1")).toBe("/findings?open=1");
    expect(localPath("//evil.example.test")).toBe("/");
    expect(localPath("/\\evil.example.test")).toBe("/");
    expect(localPath("https://evil.example.test")).toBe("/");
    expect(localPath(null)).toBe("/");
  });
});

describe("choosing a new password", () => {
  const pending = {
    ...ANONYMOUS,
    "GET /api/v1/auth/local/password": () => json({ username: "admin", csrf_token: CSRF }),
  };

  it("completes sign-in with the new password", async () => {
    const calls = mockApi({
      ...pending,
      "POST /api/v1/auth/local/password": () => json({ next: "/findings" }),
    });
    const user = userEvent.setup();

    renderAt("/change-password?return_to=%2Ffindings");
    expect(await screen.findByText("admin")).toBeInTheDocument();
    await user.type(screen.getByLabelText("New password"), "correct-horse-battery-staple");
    await user.type(screen.getByLabelText("New password again"), "correct-horse-battery-staple");
    await user.click(screen.getByRole("button", { name: "Save and continue" }));

    expect(assign).toHaveBeenCalledWith("/findings");
    const { body, headers } = sent(calls, "/api/v1/auth/local/password");
    expect(body).toEqual({ new_password: "correct-horse-battery-staple", return_to: "/findings" });
    expect(headers["X-CSRF-Token"]).toBe(CSRF);
  });

  it("checks length and the repeat before sending, and shows the API's reason", async () => {
    const calls = mockApi({
      ...pending,
      "POST /api/v1/auth/local/password": () =>
        json({ detail: "The password must not contain the username." }, 422),
    });
    const user = userEvent.setup();

    renderAt("/change-password");
    await user.type(await screen.findByLabelText("New password"), "short");
    await user.click(screen.getByRole("button", { name: "Save and continue" }));
    expect(screen.getByRole("alert")).toHaveTextContent("at least 12 characters");

    await user.clear(screen.getByLabelText("New password"));
    await user.type(screen.getByLabelText("New password"), "my-admin-password");
    await user.click(screen.getByRole("button", { name: "Save and continue" }));
    expect(screen.getByRole("alert")).toHaveTextContent("not the same");
    expect(calls.some((c) => c.init?.method === "POST")).toBe(false);

    await user.type(screen.getByLabelText("New password again"), "my-admin-password");
    await user.click(screen.getByRole("button", { name: "Save and continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("must not contain the username");
    expect(assign).not.toHaveBeenCalled();
  });

  it("says so when no sign-in is waiting", async () => {
    mockApi({
      ...ANONYMOUS,
      "GET /api/v1/auth/local/password": () => json({ detail: "none" }, 401),
    });

    renderAt("/change-password");

    expect(await screen.findByRole("alert")).toHaveTextContent("No sign-in is waiting");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/sign-in");
  });
});

describe("a signed-in local account", () => {
  const admin = {
    ...analyst,
    roles: ["admin"],
    local_account: true,
    builtin_admin_enabled: true,
    csrf_token: CSRF,
  };

  it("changes its own password from the account menu", async () => {
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(admin),
      "GET /api/v1/auth/local/password": () => json({ detail: "none" }, 401),
      "POST /api/v1/auth/password": () => new Response(null, { status: 204 }),
    });
    const user = userEvent.setup();

    renderAt("/");
    await user.click(await screen.findByRole("button", { name: /^Account:/ }));
    await user.click(screen.getByRole("link", { name: "Change password" }));
    await user.type(await screen.findByLabelText("Current password"), "old-password-here");
    await user.type(screen.getByLabelText("New password"), "correct-horse-battery-staple");
    await user.type(screen.getByLabelText("New password again"), "correct-horse-battery-staple");
    await user.click(screen.getByRole("button", { name: "Change password" }));

    expect(await screen.findByText(/Your password is changed/)).toBeInTheDocument();
    expect(sent(calls, "/api/v1/auth/password").body).toEqual({
      current_password: "old-password-here",
      new_password: "correct-horse-battery-staple",
    });
  });

  it("warns administrators while the built-in admin can sign in", async () => {
    mockApi({ "GET /api/v1/auth/me": () => json(admin) });

    renderAt("/");

    expect(await screen.findByText("The built-in admin account is enabled.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Manage accounts" })).toHaveAttribute(
      "href",
      "/accounts",
    );
  });

  it("offers no password change to single sign-on accounts", async () => {
    mockApi({ "GET /api/v1/auth/me": () => json(analyst) });
    const user = userEvent.setup();

    renderAt("/");
    await user.click(await screen.findByRole("button", { name: /^Account:/ }));

    expect(screen.queryByRole("link", { name: "Change password" })).not.toBeInTheDocument();
    expect(screen.queryByText("The built-in admin account is enabled.")).not.toBeInTheDocument();
  });
});
