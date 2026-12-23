import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { MissingTime, QueueItem, TimesheetView } from "../api/timecapture";
import { TimesheetPanel } from "../components/TimesheetPanel";
import { routes } from "../routes";
import { onTime } from "./TimesheetsPage";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const submitted = {
  id: 1,
  version: 2,
  state: "submitted" as const,
  corrects_id: null,
  correction_reason: null,
  round_minutes: 15,
  minutes: 120,
  digest: "a".repeat(64),
  submitted_at: "2026-11-30T09:00:00Z",
  decided_at: null,
  decided_as: null,
  decision_reason: null,
};

const view: TimesheetView = {
  person_id: 5,
  person: "Dev One",
  period_start: "2026-11-23",
  period_end: "2026-11-29",
  current: submitted,
  versions: [
    {
      ...submitted,
      id: 9,
      version: 1,
      state: "rejected",
      decided_at: "2026-11-29T10:00:00Z",
      decided_as: "primary",
      decision_reason: "Missing Friday",
    },
    submitted,
  ],
  shown: submitted,
  lines: [
    {
      kind: "imported",
      source_id: 3,
      work_date: "2026-11-23",
      minutes: 52,
      rounded_minutes: 45,
      category: null,
      leave_type: null,
      target_kind: "issue",
      reference: "acme/web#7",
      description: null,
    },
  ],
  minutes: 52,
  rounded_minutes: 45,
  expected_minutes: 2400,
  differences: [],
  corrections: [],
  decisions: [],
  can_submit: false,
  can_correct: false,
  changed_by: [],
  can_decide_as: "primary",
};

const noneMissing: MissingTime = {
  since: "2026-09-01",
  until: "2026-11-30",
  grace_days: 2,
  periods: [],
  unallocated: [],
  unattributed: [],
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("TimesheetsPage", () => {
  it("lists waiting timesheets and rejects one with a reason", async () => {
    const user = userEvent.setup();
    let rejected: unknown = null;
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/time-capture/timesheets/queue": () =>
        json([
          {
            id: 1,
            person_id: 5,
            person: "Dev One",
            period_start: "2026-11-23",
            period_end: "2026-11-29",
            version: 2,
            corrects_id: null,
            minutes: 45,
            submitted_at: "2026-11-30T09:00:00Z",
            changed_by: ["Ada Lovelace"],
          },
        ]),
      "GET /api/v1/time-capture/timesheets?on=2026-11-23&person_id=5": () => json(view),
      "GET /api/v1/time-capture/timesheets/missing": () => json(noneMissing),
      "GET /api/v1/time-capture/timesheets?on=2026-11-23&person_id=5&version=1": () =>
        json({ ...view, shown: view.versions[0], lines: [] }),
      "POST /api/v1/time-capture/timesheets/1/reject": (init) => {
        rejected = JSON.parse(String(init?.body));
        return json(view);
      },
    });
    // A link from Waiting for you opens the timesheet it names.
    const router = createMemoryRouter(routes, { initialEntries: ["/timesheets?open=1"] });
    render(<RouterProvider router={router} />);

    expect(
      await screen.findByRole("heading", { name: "Timesheets", level: 1 }),
    ).toBeInTheDocument();
    expect(await screen.findByText("Dev One")).toBeInTheDocument();
    expect(screen.getByText("Changed by Ada Lovelace")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Open their time" })).toHaveAttribute(
      "href",
      "/timesheets/people/5?on=2026-11-23",
    );
    expect(screen.getByRole("button", { name: "Close" })).toHaveAttribute("aria-expanded", "true");
    expect(
      await screen.findByText(/Logged in GitLab, acme\/web#7 \(rounded to 45 min\)/),
    ).toBeInTheDocument();
    // Earlier versions stay readable.
    await user.click(screen.getByText("Earlier versions"));
    await user.click(screen.getByRole("button", { name: "View version 1" }));
    expect(await screen.findByText(/Digest aaaaaaaaaaaa…/)).toBeInTheDocument();
    // A rejection needs a reason.
    expect(screen.getByRole("button", { name: "Reject" })).toBeDisabled();
    await user.type(screen.getByLabelText("Reason"), "Wrong project");
    await user.click(screen.getByRole("button", { name: "Reject" }));
    expect(rejected).toEqual({ reason: "Wrong project" });
    expect(await screen.findByText("Dev One's timesheet was rejected.")).toBeInTheDocument();
  });

  it("lets an approver decide their own timesheet, recorded as their own", async () => {
    const user = userEvent.setup();
    let approved: unknown = null;
    const own: TimesheetView = { ...view, person: "Ada Lovelace", can_decide_as: "self" };
    const done: TimesheetView = {
      ...own,
      current: {
        ...submitted,
        state: "approved",
        decided_at: "2026-11-30T12:00:00Z",
        decided_as: "self",
      },
      decisions: [
        {
          timesheet_id: submitted.id,
          version: 2,
          action: "approved",
          by: { actor: "user:1", user_id: 1, display_name: "Ada Lovelace" },
          acting_as: "self",
          reason: null,
          digest: null,
          changed_by_decider: false,
          decided_at: "2026-11-30T12:00:00Z",
        },
      ],
      can_decide_as: null,
    };
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/time-capture/timesheets/queue": () =>
        json([
          {
            id: submitted.id,
            person_id: 1,
            person: "Ada Lovelace",
            period_start: "2026-11-23",
            period_end: "2026-11-29",
            version: 2,
            corrects_id: null,
            minutes: 45,
            submitted_at: "2026-11-30T09:00:00Z",
            changed_by: [],
            own: false,
          },
        ]),
      "GET /api/v1/time-capture/timesheets?on=2026-11-23&person_id=1": () =>
        json(approved ? done : own),
      "GET /api/v1/time-capture/timesheets/missing": () => json(noneMissing),
      [`POST /api/v1/time-capture/timesheets/${String(submitted.id)}/approve`]: (init) => {
        approved = JSON.parse(String(init?.body));
        return json(done);
      },
    });
    const router = createMemoryRouter(routes, {
      initialEntries: [`/timesheets?open=${String(submitted.id)}`],
    });
    render(<RouterProvider router={router} />);

    expect(await screen.findByText(/This is your own timesheet/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(approved).toEqual({ reason: null });
    expect(await screen.findByText("Ada Lovelace's timesheet was approved.")).toBeInTheDocument();
  });

  it("says who approved and whether they changed entries too", () => {
    const approvedBy = (decidedAs: "self" | "primary", changed: boolean): TimesheetView => ({
      ...view,
      current: {
        ...submitted,
        state: "approved",
        decided_at: "2026-11-30T12:00:00Z",
        decided_as: decidedAs,
      },
      decisions: [
        {
          timesheet_id: submitted.id,
          version: 2,
          action: "approved",
          by: { actor: "user:1", user_id: 1, display_name: "Ada Lovelace" },
          acting_as: decidedAs,
          reason: null,
          digest: null,
          changed_by_decider: changed,
          decided_at: "2026-11-30T12:00:00Z",
        },
      ],
      can_decide_as: null,
    });
    const { unmount } = render(
      <TimesheetPanel
        view={approvedBy("self", false)}
        csrf="x"
        review={false}
        onChanged={vi.fn()}
      />,
    );
    expect(screen.getByText(/by the person themselves\./)).toBeInTheDocument();
    unmount();
    render(
      <TimesheetPanel
        view={approvedBy("primary", true)}
        csrf="x"
        review={false}
        onChanged={vi.fn()}
      />,
    );
    expect(screen.getByText(/by the approver, who also changed entries\./)).toBeInTheDocument();
  });

  it("approves the routine timesheets together after one confirmation, leaving out your own", async () => {
    const user = userEvent.setup();
    const sheet = (id: number, extra: Partial<QueueItem> = {}): QueueItem => ({
      id,
      person_id: id,
      person: `Person ${String(id)}`,
      period_start: "2026-11-23",
      period_end: "2026-11-29",
      version: 1,
      corrects_id: null,
      minutes: 2400,
      submitted_at: "2026-11-30T09:00:00Z",
      changed_by: [],
      own: false,
      ...extra,
    });
    const queue = [
      sheet(1),
      sheet(2),
      sheet(3, { submitted_at: "2026-12-05T09:00:00Z" }),
      sheet(4, { version: 2 }),
      sheet(5, { own: true }),
    ];
    expect(queue.map(onTime)).toEqual([true, true, false, false, true]);
    const calls = mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/time-capture/timesheets/queue": () => json(queue),
      "GET /api/v1/time-capture/timesheets/missing": () => json(noneMissing),
      "POST /api/v1/time-capture/timesheets/*": () => json(view),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/timesheets"] });
    render(<RouterProvider router={router} />);

    await user.click(await screen.findByRole("button", { name: "Approve all on time (2)" }));
    expect(screen.getByText("Your own")).toBeInTheDocument();
    expect(screen.getByText("Approve 2 timesheets without opening each?")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve 2" }));
    expect(await screen.findByText("Approved 2 timesheets submitted on time.")).toBeInTheDocument();
    expect(calls.filter((call) => call.init?.method === "POST").map((call) => call.url)).toEqual([
      "/api/v1/time-capture/timesheets/1/approve",
      "/api/v1/time-capture/timesheets/2/approve",
    ]);
  });

  it("shows missing and short periods and unattributed GitLab time", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/time-capture/timesheets/queue": () => json([]),
      "GET /api/v1/time-capture/gitlab-fixes/team": () =>
        json({
          people: [
            {
              person_id: 5,
              person: "Dev One",
              states: { open: 2, checking: 1 },
              kinds: { correction: 1, label: 2 },
            },
          ],
        }),
      "GET /api/v1/time-capture/timesheets/missing": () =>
        json({
          ...noneMissing,
          periods: [
            {
              person_id: 5,
              person: "Dev One",
              period_start: "2026-11-16",
              period_end: "2026-11-22",
              state: null,
              timesheet_id: null,
              expected_minutes: 2400,
              leave_minutes: 0,
              worked_minutes: 600,
              short_minutes: 1800,
              missing: true,
            },
            {
              person_id: 5,
              person: "Dev One",
              period_start: "2026-11-09",
              period_end: "2026-11-15",
              state: "approved",
              timesheet_id: 4,
              expected_minutes: 2400,
              leave_minutes: 480,
              worked_minutes: 1920,
              short_minutes: 0,
              missing: false,
            },
          ],
          unallocated: [
            {
              record_id: 7,
              person_id: 5,
              person: "Dev One",
              work_date: "2026-11-18",
              minutes: 60,
              category: "support",
            },
          ],
          unattributed: [
            {
              connection_id: 1,
              connection: "gitlab.example",
              username: "ghost",
              time_entries: 3,
              minutes: 90,
              last_spent_on: "2026-11-27",
            },
          ],
        }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/timesheets"] });
    render(<RouterProvider router={router} />);

    // People with changes still to make in GitLab.
    const fixes = await screen.findByRole("region", { name: "Still to fix in GitLab" });
    expect(within(fixes).getByRole("link", { name: "Dev One" })).toHaveAttribute(
      "href",
      "/timesheets/people/5#fix-in-gitlab",
    );
    expect(
      within(fixes).getByText("1 correction, 2 items without a finance label"),
    ).toBeInTheDocument();
    expect(within(fixes).getByText("1 checking")).toBeInTheDocument();

    // The team grid shows every period at a glance, missing ones included.
    const grid = await screen.findByRole("table", { name: "Team by period" });
    expect(within(grid).getByRole("columnheader", { name: "From 2026-11-16" })).toBeInTheDocument();
    expect(within(grid).getByText("Missing")).toBeInTheDocument();
    expect(within(grid).getByText("Approved")).toBeInTheDocument();
    expect(screen.getByText("2026-11-16 to 2026-11-22")).toBeInTheDocument();
    // A period submitted and meeting its schedule is not listed.
    expect(screen.queryByText("2026-11-09 to 2026-11-15")).not.toBeInTheDocument();
    expect(screen.getByText(/2026-11-18, 1 h of support/)).toBeInTheDocument();
    expect(screen.getByText(/ghost on gitlab\.example/)).toBeInTheDocument();
  });
});
