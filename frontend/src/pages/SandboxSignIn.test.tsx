import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { resetEnvironment } from "../api/sandbox";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";

const personas = {
  environment: "sandbox",
  banner: "Sandbox: fictional data, not connected to any provider",
  personas: [
    {
      key: "fran",
      name: "Fran Okafor",
      title: "Finance manager",
      roles: ["finance"],
      description: "Rates, CapEx and OpEx, costs, closing and finance reports.",
    },
    {
      key: "sam",
      name: "Sam Patel",
      title: "Security analyst",
      roles: ["analyst"],
      description: "Findings, exceptions and evidence, read-only.",
    },
  ],
};

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  return router;
}

beforeEach(() => {
  document.title = "Baluarte";
});

afterEach(() => {
  vi.unstubAllGlobals();
  resetEnvironment();
  document.title = "Baluarte";
});

describe("sandbox", () => {
  it("offers its personas and signs in as the one chosen", async () => {
    let signedIn = false;
    const calls = mockApi({
      "GET /api/v1/health": () => json({ status: "ok", version: "0", environment: "sandbox" }),
      "GET /api/v1/auth/me": () =>
        signedIn
          ? json({ ...analyst, display_name: "Fran Okafor", environment: "sandbox" })
          : json({}, 401),
      "GET /api/v1/auth/sandbox": () => json(personas),
      "POST /api/v1/auth/sandbox/sign-in": () => {
        signedIn = true;
        return new Response(null, { status: 204 });
      },
      "GET /api/v1/dashboard/summary": () => json({}, 503),
    });

    renderAt("/sign-in");

    expect(
      await screen.findByRole(
        "heading",
        { level: 1, name: "Sign in to the sandbox" },
        // Two redirects and a lazily loaded page: slow on a busy CI runner.
        { timeout: 5000 },
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByRole("status")[0]).toHaveTextContent("Sandbox.");
    expect(document.title).toBe("[Sandbox] Baluarte");
    const people = await screen.findByRole("list", { name: "Sandbox people" });
    expect(within(people).getAllByRole("listitem")).toHaveLength(2);
    expect(within(people).getByText("You'll land on: Month close")).toBeInTheDocument();
    expect(within(people).getByText("You'll land on: Fix queue")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Sign in" })).not.toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Sign in as Fran Okafor" }));

    const post = calls.find((call) => call.url === "/api/v1/auth/sandbox/sign-in");
    expect(post?.init?.headers).toMatchObject({ "X-Baluarte-Sandbox": "1" });
    expect(post?.init?.body).toBe(JSON.stringify({ persona: "fran" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Home" })).toBeInTheDocument();
    // The test, not only the wait above, needs room on a busy CI runner.
  }, 15_000);

  it("sends signed-out visitors to the personas, never to an identity provider", async () => {
    mockApi({
      "GET /api/v1/health": () => json({ status: "ok", version: "0", environment: "sandbox" }),
      "GET /api/v1/auth/me": () => json({}, 401),
      "GET /api/v1/auth/sandbox": () => json(personas),
    });

    const router = renderAt("/findings");

    expect(
      await screen.findByRole(
        "heading",
        { level: 1, name: "Sign in to the sandbox" },
        // Two redirects and a lazily loaded page: slow on a busy CI runner.
        { timeout: 5000 },
      ),
    ).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/sign-in");
    expect(screen.queryByRole("link", { name: "Sign in" })).not.toBeInTheDocument();
    // The test, not only the wait above, needs room on a busy CI runner.
  }, 15_000);

  it("shows the usual sign-in and no banner outside the sandbox", async () => {
    mockApi({
      "GET /api/v1/health": () => json({ status: "ok", version: "0", environment: "live" }),
      "GET /api/v1/auth/me": () => json({}, 401),
    });

    renderAt("/sign-in");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Sign in to Baluarte" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("link", { name: "Sign in with single sign-on" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Sandbox.")).not.toBeInTheDocument();
    expect(document.title).toBe("Baluarte");
  });
});
