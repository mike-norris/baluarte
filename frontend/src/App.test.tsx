import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { navItems, navTitle } from "./navigation";
import { NAME_ADDRESSES, routes } from "./routes";
import { analyst, signedIn } from "./test/api";

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<RouterProvider router={router} />);
  return router;
}

describe("navigation", () => {
  beforeEach(() => {
    signedIn();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists the areas the user may see in the primary nav", async () => {
    renderAt("/");

    const nav = await screen.findByRole("navigation", { name: "Primary" });
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["Home", "Fix", "Change", "Audit", "Plan", "Team", "Admin", "Help"]);
  });

  it("shows pages behind permissions only to users who have them", async () => {
    renderAt("/my-time");

    const tabs = await screen.findByRole("navigation", { name: "Team pages" });
    expect(
      within(tabs)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["My time", "Timesheets", "Issue time plans"]);
  });

  it("gives each area its pages as tabs, in order, for users with every permission", async () => {
    vi.unstubAllGlobals();
    signedIn({
      ...analyst,
      roles: ["admin"],
      permissions: [
        ...analyst.permissions,
        "settings:manage",
        "users:manage",
        "audit_log:read",
        "compliance:read",
        "manager:read",
        "rates:read",
        "classifications:propose",
        "costs:read",
        "periods:close",
        "costs:export",
        "portfolio:read",
        "portfolio:manage",
        "portfolio:costs",
        "time:read",
      ],
    });

    renderAt("/settings");

    const tabs = await screen.findByRole("navigation", { name: "Admin pages" });
    expect(
      within(tabs)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(navItems.filter((item) => item.group === "Admin").map((item) => item.label));
  });

  it("marks the current area and the current tab with aria-current", async () => {
    renderAt("/exceptions");

    const nav = await screen.findByRole("navigation", { name: "Primary" });
    expect(within(nav).getByRole("link", { name: "Fix" })).toHaveAttribute("aria-current", "page");
    expect(within(nav).getByRole("link", { name: "Home" })).not.toHaveAttribute("aria-current");
    const tabs = await screen.findByRole("navigation", { name: "Fix pages" });
    expect(within(tabs).getByRole("link", { name: "Exceptions" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(tabs).getByRole("link", { name: "Findings" })).not.toHaveAttribute(
      "aria-current",
    );
  });

  it("opens an area at its first page, then moves between its tabs", async () => {
    const user = userEvent.setup();
    const router = renderAt("/");

    const nav = await screen.findByRole("navigation", { name: "Primary" });
    await user.click(within(nav).getByRole("link", { name: "Fix" }));
    expect(router.state.location.pathname).toBe("/findings");
    expect(await screen.findByRole("heading", { level: 1, name: "Findings" })).toBeInTheDocument();

    const tabs = screen.getByRole("navigation", { name: "Fix pages" });
    await user.click(within(tabs).getByRole("link", { name: "Exceptions" }));
    expect(router.state.location.pathname).toBe("/exceptions");
  });

  it.each(navItems)("renders a page heading for $label", async (item) => {
    renderAt(item.path);

    expect(
      await screen.findByRole("heading", { level: 1, name: navTitle(item) }),
    ).toBeInTheDocument();
  });

  it.each(Object.entries(NAME_ADDRESSES))("opens %s at %s, keeping the query", async (path, to) => {
    const router = renderAt(`${path}?state=open`);

    await vi.waitFor(() => {
      expect(router.state.location.pathname).toBe(to);
    });
    expect(router.state.location.search).toBe("?state=open");
  });

  it.each([
    ["/remediation/12", "/fixes/12"],
    ["/remediation/new", "/fixes/new"],
    ["/changes/3", "/merged-changes/3"],
  ])("keeps the old address %s working at %s", async (path, to) => {
    const router = renderAt(`${path}?as_of=2026-11-01T00:00:00Z#evidence`);

    await vi.waitFor(() => {
      expect(router.state.location.pathname).toBe(to);
    });
    expect(router.state.location.search).toBe("?as_of=2026-11-01T00:00:00Z");
    expect(router.state.location.hash).toBe("#evidence");
  });

  it("shows a not-found page for unknown paths", () => {
    renderAt("/does-not-exist");

    expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Return to Posture" })).toHaveAttribute("href", "/");
  });

  it("offers a skip link to the main landmark", () => {
    renderAt("/");

    expect(screen.getByRole("link", { name: "Skip to main content" })).toHaveAttribute(
      "href",
      "#main",
    );
    expect(screen.getByRole("main")).toHaveAttribute("id", "main");
  });

  it("shows the copyright footer with a link to the About page", async () => {
    const user = userEvent.setup();
    renderAt("/");

    const footer = screen.getByRole("contentinfo");
    expect(footer).toHaveTextContent("© 2026 Open Range Labs, LLC");
    await user.click(within(footer).getByRole("link", { name: "About" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "About Baluarte" }),
    ).toBeInTheDocument();
  });
});
