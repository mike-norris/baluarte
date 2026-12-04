import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { HolidayCalendar, Period } from "../api/calendars";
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

const period: Period = {
  kind: "weekly",
  week_starts_on: 1,
  effective_from: null,
  current: { start: "2026-11-30", end: "2026-12-06" },
  next: { start: "2026-12-07", end: "2026-12-13" },
  history: [],
};

const spain: HolidayCalendar = {
  id: 2,
  name: "Spain",
  archived_at: null,
  created_by: boss,
  created_at: "2026-11-30T10:00:00Z",
  holidays: [
    {
      id: 8,
      day: "2026-12-08",
      name: "Inmaculada",
      added_by: boss,
      added_at: "2026-11-30T10:00:00Z",
    },
  ],
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("CalendarsPage", () => {
  it("shows the period, changes it from a later date and adds a schedule", async () => {
    const user = userEvent.setup();
    let periodBody: unknown = null;
    let scheduleBody: unknown = null;
    let removed = false;
    mockApi({
      "GET /api/v1/auth/me": () => json(admin),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/calendars/period": () => json(period),
      "GET /api/v1/calendars/schedules?archived=false": () => json([]),
      "GET /api/v1/calendars/holidays?archived=false": () => json([spain]),
      "GET /api/v1/calendars/leave-types?archived=true": () =>
        json([
          { key: "vacation", name: "Vacation", paid: true, archived_at: null },
          { key: "unpaid", name: "Unpaid leave", paid: false, archived_at: null },
        ]),
      "GET /api/v1/time-capture/categories?archived=true": () =>
        json([
          {
            key: "development",
            name: "Development",
            needs_work_item: true,
            is_leave: false,
            archived_at: null,
          },
        ]),
      "POST /api/v1/calendars/period": (init) => {
        periodBody = JSON.parse(String(init?.body));
        return json(period, 201);
      },
      "POST /api/v1/calendars/schedules": (init) => {
        scheduleBody = JSON.parse(String(init?.body));
        return json({}, 201);
      },
      "POST /api/v1/calendars/holidays/2/days/8/remove": () => {
        removed = true;
        return json({ ...spain, holidays: [] });
      },
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/calendars"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByRole("heading", { name: "Calendars", level: 1 })).toBeInTheDocument();
    expect(await screen.findByText("Weekly from Monday")).toBeInTheDocument();
    expect(
      screen.getByText(/The current period runs 2026-11-30 to 2026-12-06/),
    ).toBeInTheDocument();

    // Monthly is offered first; it starts on the first of a later month.
    await user.click(screen.getByRole("button", { name: "Change the period" }));
    const periodPanel = screen.getByRole("dialog", { name: "Change the timesheet period" });
    const make = within(periodPanel).getByRole("button", { name: "Make timesheets monthly" });
    expect(make).toHaveAccessibleDescription("Choose a start on or after 2026-12-07.");
    await user.type(within(periodPanel).getByLabelText("From"), "2027-01-01");
    await user.type(within(periodPanel).getByLabelText("Reason"), "Finance closes monthly");
    await user.click(make);
    expect(periodBody).toEqual({
      kind: "monthly",
      week_starts_on: null,
      effective_from: "2027-01-01",
      reason: "Finance closes monthly",
    });
    expect(await screen.findByText("Timesheets are monthly from 2027-01-01.")).toBeInTheDocument();

    // With no schedules, the empty list offers to add the first.
    expect(screen.getByText("No schedules yet")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Add the first schedule" }));
    const schedule = screen.getByRole("dialog", { name: "Add a schedule" });
    await user.type(within(schedule).getByLabelText("Name"), "Full time");
    const friday = within(schedule).getByLabelText("Friday hours");
    await user.clear(friday);
    await user.type(friday, "6.5");
    await user.click(within(schedule).getByRole("button", { name: "Add the schedule" }));
    expect(scheduleBody).toEqual({
      name: "Full time",
      minutes: [480, 480, 480, 480, 390, 0, 0],
    });

    expect(await screen.findByText("Full time was added.")).toBeInTheDocument();
    await user.click(await screen.findByRole("button", { name: "Manage" }));
    await user.click(await screen.findByRole("button", { name: "Remove Inmaculada" }));
    expect(removed).toBe(true);
    expect(await screen.findByText("Unpaid")).toBeInTheDocument();
  });
});
