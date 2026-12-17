import { render, screen } from "@testing-library/react";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

function api(timer: object | null) {
  mockApi({
    "GET /api/v1/auth/me": () => json(analyst),
    "GET /api/v1/gitlab/freshness": () => json(freshness()),
    [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
    "GET /api/v1/time-capture/timer": () => json({ timer, written: [] }),
  });
}

describe("header timer", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it("keeps a running timer in the header on any page", async () => {
    vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-17T10:42:00Z") });
    api({
      id: 1,
      started_at: "2026-12-17T10:00:00Z",
      category: "development",
      target: { reference: "acme/api#12" },
      description: null,
    });
    render(
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/findings"] })} />,
    );

    const link = await screen.findByRole("link", { name: /^Timer running: .* on acme\/api#12/ });
    expect(link).toHaveAttribute("href", "/my-time");
  });

  it("shows nothing when no timer runs", async () => {
    api(null);
    render(
      <RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/findings"] })} />,
    );

    expect(await screen.findByRole("heading", { level: 1, name: "Findings" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Timer running/ })).not.toBeInTheDocument();
  });
});
