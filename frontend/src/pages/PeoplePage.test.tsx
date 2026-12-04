import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PersonRecord, Suggestions } from "../api/people";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const admin: CurrentUser = {
  ...analyst,
  roles: ["admin"],
  permissions: [...analyst.permissions, "settings:manage"],
};

const boss = { actor: "user:1", user_id: 1, display_name: "Ada Lovelace" };

const dev: PersonRecord = {
  id: 5,
  display_name: "Dev One",
  time_zone: "Europe/Madrid",
  active: true,
  user: { user_id: 2, display_name: "Dev One", email: null, username: "dev1" },
  source: "provider",
  identities: [
    {
      id: 9,
      connection_id: 1,
      connection: "gitlab.example.test",
      provider: "gitlab",
      username: "dev1",
      confirmed_by: boss,
      confirmed_at: "2026-11-30T10:00:00Z",
      ended_by: null,
      ended_at: null,
    },
  ],
  sources: [],
  approvers: [],
  schedule: null,
  calendar: null,
  schedules: [],
  calendars: [],
  department: null,
  cost_center: null,
  organization: [],
  created_by: boss,
  created_at: "2026-11-30T10:00:00Z",
  updated_at: "2026-11-30T10:00:00Z",
};

const eng = {
  id: 7,
  kind: "department" as const,
  code: "ENG",
  name: "Engineering",
  created_by: boss,
  created_at: "2026-11-30T10:00:00Z",
  archived_by: null,
  archived_at: null,
};

const suggestions: Suggestions = {
  sign_ins: [],
  unattributed: [
    {
      connection_id: 1,
      connection: "gitlab.example.test",
      username: "ghost",
      user_name: "Ghost Writer",
      time_entries: 2,
      seconds: 5400,
      last_spent_at: "2026-11-29T10:00:00Z",
    },
  ],
};

const users = {
  items: [
    { id: 1, display_name: "Ada Lovelace", email: null, roles: ["admin"], last_login_at: null },
    { id: 2, display_name: "Dev One", email: null, roles: ["analyst"], last_login_at: null },
    { id: 3, display_name: "Mia Manager", email: null, roles: ["manager"], last_login_at: null },
  ],
};

const connections = {
  connections: [
    {
      id: 1,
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
      version: null,
      edition: null,
      created_at: "2026-11-01T00:00:00Z",
      health: freshness(),
      collections: {},
    },
  ],
};

const schedules = [
  {
    id: 4,
    name: "Full time",
    minutes: [480, 480, 480, 480, 480, 0, 0],
    weekly_minutes: 2400,
    archived_at: null,
    created_by: boss,
    created_at: "2026-11-30T10:00:00Z",
  },
];

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("PeoplePage", () => {
  it("lists people, offers unattributed usernames and assigns an approver", async () => {
    const user = userEvent.setup();
    let approverBody: unknown = null;
    let created: unknown = null;
    let scheduleBody: unknown = null;
    let orgBody: unknown = null;
    let unitBody: unknown = null;
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(admin),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/people?state=active": () => json({ items: [dev] }),
      "GET /api/v1/people/suggestions": () => json(suggestions),
      "GET /api/v1/manager/users": () => json(users),
      "GET /api/v1/connections": () => json(connections),
      "GET /api/v1/calendars/schedules?archived=false": () => json(schedules),
      "GET /api/v1/calendars/holidays?archived=false": () => json([]),
      "GET /api/v1/organization/units?state=active": () => json({ items: [eng] }),
      "GET /api/v1/organization/units?state=all": () => json({ items: [eng] }),
      "POST /api/v1/organization/units": (init) => {
        unitBody = JSON.parse(String(init?.body));
        return json({ ...eng, id: 8, kind: "cost_center", code: "CC-1", name: "R&D" }, 201);
      },
      "POST /api/v1/people/5/organization": (init) => {
        orgBody = JSON.parse(String(init?.body));
        return json(dev, 201);
      },
      "POST /api/v1/people/5/schedules": (init) => {
        scheduleBody = JSON.parse(String(init?.body));
        return json(dev, 201);
      },
      "POST /api/v1/people/5/approvers": (init) => {
        approverBody = JSON.parse(String(init?.body));
        return json(dev, 201);
      },
      "POST /api/v1/people": (init) => {
        created = JSON.parse(String(init?.body));
        return json({ ...dev, id: 6, display_name: "Ghost Writer", user: null }, 201);
      },
      "POST /api/v1/people/6/identities": () => json(dev, 201),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/people"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByRole("heading", { name: "People", level: 1 })).toBeInTheDocument();
    expect(await screen.findByText("Dev One", { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByText(/no approver/)).toBeInTheDocument();
    expect(
      await screen.findByText(/2 time logs, 1\.5 h, not linked to anyone/),
    ).toBeInTheDocument();

    // Everything about one person opens in a side panel; its changes are reported there.
    await user.click(screen.getByRole("button", { name: "Manage Dev One" }));
    const panel = screen.getByRole("dialog", { name: "Manage Dev One" });
    // A person is never offered as their own approver.
    const [approverUser] = within(panel).getAllByLabelText("User");
    if (!approverUser) throw new Error("no approver select");
    expect(within(approverUser).queryByRole("option", { name: "Dev One" })).toBeNull();
    await user.selectOptions(approverUser, "3");
    await user.click(within(panel).getByRole("button", { name: "Assign" }));
    expect(approverBody).toEqual({ user_id: 3, role: "primary" });
    expect(await within(panel).findByText("The approver for Dev One was set.")).toBeInTheDocument();

    expect(within(panel).getByText("none, so no time is expected")).toBeInTheDocument();
    await user.selectOptions(within(panel).getByLabelText("Work schedule"), "4");
    await user.click(within(panel).getByRole("button", { name: "Set schedule" }));
    expect(scheduleBody).toEqual({ schedule_id: 4, effective_from: expect.any(String) as string });
    expect(await within(panel).findByText(/Dev One follows Full time from/)).toBeInTheDocument();

    // A department from a date.
    expect(within(panel).getByText(/Department today:/)).toBeInTheDocument();
    await user.selectOptions(within(panel).getByLabelText("To"), "7");
    await user.click(within(panel).getByRole("button", { name: "Set department" }));
    expect(orgBody).toEqual({
      kind: "department",
      org_unit_id: 7,
      effective_from: expect.any(String) as string,
      reason: null,
    });
    expect(
      await within(panel).findByText(/Dev One is in ENG · Engineering from/),
    ).toBeInTheDocument();

    await user.click(within(panel).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();

    // Departments and cost centers are kept on the same page.
    const units = screen.getByRole("region", { name: "Departments and cost centers" });
    expect(within(units).getByText("ENG · Engineering")).toBeInTheDocument();
    await user.click(
      within(units).getByRole("button", { name: "Add a department or cost center" }),
    );
    const unitPanel = screen.getByRole("dialog", { name: "Add a department or cost center" });
    await user.selectOptions(within(unitPanel).getByLabelText("Kind"), "cost_center");
    await user.type(within(unitPanel).getByLabelText("Code"), "CC-1");
    await user.type(within(unitPanel).getByLabelText("Name"), "R&D");
    await user.click(within(unitPanel).getByRole("button", { name: "Add the cost center" }));
    expect(unitBody).toEqual({ kind: "cost_center", code: "CC-1", name: "R&D" });
    expect(await screen.findByText("Cost center CC-1 added.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Add as a person" }));
    expect(created).toEqual({ display_name: "Ghost Writer", time_zone: "UTC", user_id: null });
    expect(await screen.findByText("Ghost Writer was added, linked to ghost.")).toBeInTheDocument();
    expect(calls.some((call) => call.url === "/api/v1/people/6/identities")).toBe(true);
  });
});
