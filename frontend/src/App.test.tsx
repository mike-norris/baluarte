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

  it("lists every section the user may see in the primary nav", async () => {
    renderAt("/");

    const nav = await screen.findByRole("navigation", { name: "Primary" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual(
      navItems.filter((item) => !item.permission).map((item) => item.label),
    );
  });

  it("shows Manager, Settings, Compliance and the Audit log only to users with their permissions", async () => {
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

    renderAt("/governance");

    const nav = await screen.findByRole("navigation", { name: "Primary" });
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(navItems.map((item) => item.label));
  });

  it("marks only the current section with aria-current", async () => {
    renderAt("/inventory");

    const nav = await screen.findByRole("navigation", { name: "Primary" });
    expect(within(nav).getByRole("link", { name: "Inventory" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).getByRole("link", { name: "Posture" })).not.toHaveAttribute("aria-current");
  });

  it("navigates between sections", async () => {
    const user = userEvent.setup();
    const router = renderAt("/");

    await user.click(await screen.findByRole("link", { name: "Findings" }));

    expect(router.state.location.pathname).toBe("/findings");
    expect(await screen.findByRole("heading", { level: 1, name: "Findings" })).toBeInTheDocument();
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
