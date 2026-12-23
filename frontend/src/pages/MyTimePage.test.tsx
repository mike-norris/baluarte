import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { durationProblem, parseDuration } from "../api/timecapture";
import type { CurrentUser } from "../auth/session";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";
import { workingDays } from "./MyTimePage";

const me: CurrentUser = analyst;
const boss = { actor: "user:1", user_id: 1, display_name: "Ada Lovelace" };

const person = {
  id: 5,
  display_name: "Dev One",
  time_zone: "UTC",
  active: true,
  user: { user_id: 2, display_name: "Dev One", email: null, username: "dev1" },
  source: "baluarte",
  identities: [],
  sources: [],
  approvers: [],
  schedule: null,
  calendar: null,
  schedules: [],
  calendars: [],
  created_by: boss,
  created_at: "2026-11-30T10:00:00Z",
  updated_at: "2026-11-30T10:00:00Z",
};

const categories = [
  {
    key: "development",
    name: "Development",
    needs_work_item: true,
    is_leave: false,
    archived_at: null,
  },
  { key: "meeting", name: "Meeting", needs_work_item: false, is_leave: false, archived_at: null },
  { key: "leave", name: "Leave", needs_work_item: false, is_leave: true, archived_at: null },
];

const period = {
  kind: "weekly",
  week_starts_on: 1,
  effective_from: null,
  current: { start: "2026-11-30", end: "2026-12-06" },
  next: { start: "2026-12-07", end: "2026-12-13" },
  history: [],
};

const days = [
  "2026-11-30",
  "2026-12-01",
  "2026-12-02",
  "2026-12-03",
  "2026-12-04",
  "2026-12-05",
  "2026-12-06",
];

function today(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${String(now.getFullYear())}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("parseDuration", () => {
  it("reads times written with their unit, and clock times", () => {
    expect(parseDuration("1:30")).toBe(90);
    expect(parseDuration("45m")).toBe(45);
    expect(parseDuration("45 min")).toBe(45);
    expect(parseDuration("1.5h")).toBe(90);
    expect(parseDuration("1h 30m")).toBe(90);
    expect(parseDuration("1h30m")).toBe(90);
    expect(parseDuration("1d")).toBe(480);
    expect(parseDuration("1w")).toBe(2400);
    expect(parseDuration("soon")).toBeNull();
    expect(parseDuration("1h 2h")).toBeNull();
  });

  it("offers the scheduled days in the grid, or weekdays without a schedule", () => {
    const week = ["2026-11-30", "2026-12-01", "2026-12-05", "2026-12-06"];
    expect(
      workingDays(week.map((day, i) => ({ day, expected_minutes: i === 1 ? 480 : 0 }))),
    ).toEqual(["2026-12-01"]);
    expect(workingDays(week.map((day) => ({ day, expected_minutes: 0 })))).toEqual([
      "2026-11-30",
      "2026-12-01",
    ]);
  });

  it("refuses a bare number, which could be minutes or hours", () => {
    expect(parseDuration("8")).toBeNull();
    expect(durationProblem("8")).toBe("Add a unit: 8h for hours or 8m for minutes.");
    expect(durationProblem("1w")).toBe("One entry covers one day: at most 24h.");
    expect(durationProblem("8h")).toBeNull();
  });
});

describe("MyTimePage", () => {
  it("shows the period against expected time, records time and runs a timer", async () => {
    const user = userEvent.setup();
    let created: unknown = null;
    let started: unknown = null;
    const calls = mockApi({
      "GET /api/v1/work-items?*": () => json({ items: [] }),
      "GET /api/v1/auth/me": () => json(me),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/people/me": () => json({ person, approves: [] }),
      "GET /api/v1/time-capture/categories": () => json(categories),
      "GET /api/v1/calendars/leave-types?archived=false": () =>
        json([{ key: "vacation", name: "Vacation", paid: true, archived_at: null }]),
      "GET /api/v1/time-capture/timer": () => json({ timer: null, written: [] }),
      [`GET /api/v1/calendars/period?on=${today()}`]: () => json(period),
      "GET /api/v1/time-capture/records?start=2026-11-30&end=2026-12-06": () =>
        json({
          person_id: 5,
          start: "2026-11-30",
          end: "2026-12-06",
          minutes: 90,
          items: [
            {
              id: 1,
              work_date: "2026-11-30",
              minutes: 90,
              category: "development",
              leave_type: null,
              target: { kind: "issue", reference: "platform/api#12", title: "Login fails" },
              description: null,
              source: "timer",
              timer_id: 3,
              flagged: false,
              created_at: "2026-11-30T10:00:00Z",
              updated_at: "2026-11-30T10:00:00Z",
            },
          ],
        }),
      "GET /api/v1/people/me/expected?start=2026-11-30&end=2026-12-06": () =>
        json({
          person_id: 5,
          start: "2026-11-30",
          end: "2026-12-06",
          expected_minutes: 480,
          days: days.map((day, index) => ({
            day,
            schedule_id: 1,
            scheduled_minutes: index < 1 ? 480 : 0,
            holiday: null,
            expected_minutes: index < 1 ? 480 : 0,
          })),
        }),
      "GET /api/v1/time-capture/timesheets?on=2026-11-30": () =>
        json({
          person_id: 5,
          person: "Dev One",
          period_start: "2026-11-30",
          period_end: "2026-12-06",
          current: null,
          versions: [],
          shown: null,
          lines: [],
          minutes: 90,
          rounded_minutes: 90,
          expected_minutes: 480,
          differences: [],
          corrections: [],
          decisions: [],
          can_submit: false,
          can_correct: false,
          changed_by: [],
          can_decide_as: null,
        }),
      "POST /api/v1/time-capture/records": (init) => {
        created = JSON.parse(String(init?.body));
        return json({}, 201);
      },
      "POST /api/v1/time-capture/timer/start": (init) => {
        started = JSON.parse(String(init?.body));
        return json({ timer: null, written: [] });
      },
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/my-time"] });
    render(<RouterProvider router={router} />);

    expect(await screen.findByRole("heading", { name: "My time", level: 1 })).toBeInTheDocument();
    expect(await screen.findByText("2026-11-30 to 2026-12-06")).toBeInTheDocument();
    expect(screen.getByText("1 h 30 min of 8 h")).toBeInTheDocument();
    expect(screen.getByText(/for platform\/api#12, Login fails/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Timer" })).toBeInTheDocument();

    await user.type(screen.getByLabelText("Time"), "0:45");
    const categorySelects = screen.getAllByLabelText("Category");
    const entryCategory = categorySelects[categorySelects.length - 1];
    if (!entryCategory) throw new Error("no category select");
    await user.selectOptions(entryCategory, "meeting");
    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(created).toMatchObject({ minutes: 45, category: "meeting", reference: null });
    expect(await screen.findByText(/45 min recorded on/)).toBeInTheDocument();

    await user.type(await screen.findByLabelText("Time on 2026-11-30"), "2");
    expect(screen.getByLabelText("Time on 2026-11-30")).toHaveAttribute("aria-invalid", "true");
    await user.type(screen.getByLabelText("Time on 2026-11-30"), "h");
    await user.click(screen.getByRole("button", { name: "Record 2 h" }));
    expect(created).toMatchObject({ work_date: "2026-11-30", minutes: 120 });
    expect(await screen.findByText("2 h recorded over 1 day.")).toBeInTheDocument();
    expect(screen.queryByLabelText("Time on 2026-12-01")).not.toBeInTheDocument();

    await user.click(await screen.findByRole("button", { name: "Start timer" }));
    expect(started).toEqual({ category: "development", reference: null, description: null });

    // Time is booked to epics, stories, issues, tasks and merge requests, not projects.
    const [workItem] = screen.getAllByRole("combobox", { name: "Work item" });
    if (!workItem) throw new Error("no work item field");
    await user.type(workItem, "cache");
    expect(await screen.findByText("Nothing matches “cache”")).toBeInTheDocument();
    const search = calls.filter((call) => call.url.includes("/work-items")).at(-1);
    const params = new URL(search?.url ?? "", "http://x").searchParams;
    expect(params.getAll("kind")).toEqual(["issue", "epic", "merge_request"]);
  });

  it("explains when the user is not set up to record time", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(me),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/people/me": () => json({ person: null, approves: [] }),
      "GET /api/v1/time-capture/categories": () => json(categories),
      "GET /api/v1/calendars/leave-types?archived=false": () => json([]),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/my-time"] });
    render(<RouterProvider router={router} />);
    expect(await screen.findByText(/You are not set up to record time yet/)).toBeInTheDocument();
  });

  it("lets an approver change, add and submit someone's time on their behalf", async () => {
    const user = userEvent.setup();
    const posted: Record<string, unknown> = {};
    const sheet = {
      person_id: 5,
      person: "Dev One",
      period_start: "2026-11-30",
      period_end: "2026-12-06",
      current: null,
      versions: [],
      shown: null,
      lines: [],
      minutes: 90,
      rounded_minutes: 90,
      expected_minutes: 480,
      differences: [],
      corrections: [],
      decisions: [],
      changed_by: ["Ada Lovelace"],
      can_submit: true,
      can_correct: false,
      can_decide_as: null,
    };
    const post = (key: string) => (init?: RequestInit) => {
      posted[key] = JSON.parse(String(init?.body));
      return key === "submit" ? json(sheet) : json({}, 201);
    };
    mockApi({
      "GET /api/v1/auth/me": () => json(me),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/time-capture/categories": () => json(categories),
      "GET /api/v1/calendars/leave-types?archived=false": () => json([]),
      "GET /api/v1/calendars/period?on=2026-11-30": () => json(period),
      "GET /api/v1/time-capture/timesheets?on=2026-11-30&person_id=5": () => json(sheet),
      "GET /api/v1/time-capture/records?start=2026-11-30&end=2026-12-06&person_id=5": () =>
        json({
          person_id: 5,
          start: "2026-11-30",
          end: "2026-12-06",
          minutes: 90,
          items: [
            {
              id: 1,
              work_date: "2026-11-30",
              minutes: 90,
              category: "meeting",
              leave_type: null,
              target: null,
              description: null,
              source: "manual",
              timer_id: null,
              flagged: false,
              changed_by: "Ada Lovelace",
              created_at: "2026-11-30T10:00:00Z",
              updated_at: "2026-11-30T10:00:00Z",
            },
          ],
        }),
      "GET /api/v1/people/5/expected?start=2026-11-30&end=2026-12-06": () =>
        json({
          person_id: 5,
          start: "2026-11-30",
          end: "2026-12-06",
          expected_minutes: 480,
          days: days.map((day, index) => ({
            day,
            schedule_id: 1,
            scheduled_minutes: index < 1 ? 480 : 0,
            holiday: null,
            expected_minutes: index < 1 ? 480 : 0,
          })),
        }),
      "POST /api/v1/time-capture/records?person_id=5": post("record"),
      "POST /api/v1/time-capture/records/1/remove?person_id=5": post("remove"),
      "POST /api/v1/time-capture/timesheets/submit?person_id=5": post("submit"),
    });
    const router = createMemoryRouter(routes, {
      initialEntries: ["/timesheets/people/5?on=2026-11-30"],
    });
    render(<RouterProvider router={router} />);

    expect(
      await screen.findByRole("heading", { name: "Time for Dev One", level: 1 }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Changed by Ada Lovelace")).toBeInTheDocument();
    expect(
      screen.getByText(/Entries in this period were entered, changed or removed by Ada Lovelace/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Timer" })).not.toBeInTheDocument();

    await user.type(screen.getByLabelText("Time"), "0:30");
    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(posted.record).toMatchObject({ minutes: 30 });
    await user.click(
      await screen.findByRole("button", { name: "Remove 1 h 30 min on 2026-11-30" }),
    );
    expect(posted.remove).toEqual({});
    await user.click(await screen.findByRole("button", { name: "Submit timesheet" }));
    expect(posted.submit).toEqual({ on: "2026-11-30" });
    expect(
      await screen.findByText("The timesheet for 2026-11-30 to 2026-12-06 was submitted."),
    ).toBeInTheDocument();
  });
});
