import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CheckInInfo } from "../api/checkIn";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";

const admin: CurrentUser = {
  ...analyst,
  roles: ["admin"],
  permissions: [...analyst.permissions, "settings:manage"],
  csrf_token: "a".repeat(64),
};
const CHECK_IN = "/api/v1/settings/check-in";
const LIMITED = {
  contract: "baluarte-checkin/v1",
  token: "0d6b8a4e-2f1c-4b7e-9a3d-5c8e1f2a4b6c",
  level: "limited",
  version: "0.9.0",
  host: "baluarte.corp.example",
};
const EXTENDED = { ...LIMITED, level: "extended", repositories: 7, git_systems: ["gitlab"] };

function info(overrides: Partial<CheckInInfo> = {}): CheckInInfo {
  return {
    level: "limited",
    level_changed_at: null,
    level_changed_by: null,
    not_sent: null,
    registry_url: "https://registry.example/functions/v1/baluarte-registry",
    next_body: LIMITED,
    examples: { limited: LIMITED, extended: EXTENDED },
    token: LIMITED.token,
    registered_at: "2026-12-24T10:00:00Z",
    last_attempt_at: "2026-12-24T10:00:00Z",
    last_outcome: "registered",
    last_error: null,
    last_success_at: "2026-12-24T10:00:00Z",
    ...overrides,
  };
}

async function card(): Promise<HTMLElement> {
  render(<RouterProvider router={createMemoryRouter(routes, { initialEntries: ["/settings"] })} />);
  return (await screen.findByRole("heading", { name: "Check-in" })).closest(
    "section",
  ) as HTMLElement;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("check-in", () => {
  it("shows the next body and the token, and switches to Extended", async () => {
    let current = info();
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(admin),
      [`GET ${CHECK_IN}`]: () => json(current),
      [`PUT ${CHECK_IN}`]: () => {
        current = info({ level: "extended", next_body: EXTENDED });
        return json(current);
      },
    });
    const user = userEvent.setup();
    const section = await card();

    const next = await within(section).findByLabelText("The next check-in's body");
    expect(next).toHaveTextContent('"host": "baluarte.corp.example"');
    expect(next).not.toHaveTextContent("repositories");
    expect(within(section).getByText(LIMITED.token)).toBeInTheDocument();
    expect(within(section).getByRole("radio", { name: "Limited" })).toBeChecked();
    expect(within(section).queryByRole("radio", { name: /off/i })).toBeNull();

    await user.click(within(section).getByRole("radio", { name: "Extended" }));

    expect(await within(section).findByText(/Extended chosen/)).toBeInTheDocument();
    const put = calls.find((c) => c.init?.method === "PUT");
    expect(JSON.parse(String(put?.init?.body))).toEqual({ level: "extended" });
    expect(await within(section).findByLabelText("The next check-in's body")).toHaveTextContent(
      '"repositories": 7',
    );
    expect(within(section).getByRole("radio", { name: "Extended" })).toBeChecked();
  });

  it("shows a failed attempt and what never checks in", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(admin),
      [`GET ${CHECK_IN}`]: () =>
        json(info({ last_outcome: "failed", last_error: "ConnectError", token: null })),
    });
    const section = await card();
    expect(await within(section).findByText(/Failed \(ConnectError\)/)).toBeInTheDocument();
    expect(within(section).getByText("Not issued yet")).toBeInTheDocument();
  });

  it("says the sandbox never checks in", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(admin),
      [`GET ${CHECK_IN}`]: () => json(info({ not_sent: "sandbox" })),
    });
    const section = await card();
    expect(await within(section).findByText(/sandbox never checks in/)).toBeInTheDocument();
  });
});
