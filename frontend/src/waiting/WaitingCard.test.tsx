import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";

import type { Waiting } from "./api";
import { WaitingCard } from "./WaitingCard";

const counts = { total: 2, overdue: 0 };
const waiting: Waiting = {
  decisions: [
    {
      kind: "timesheet",
      id: 7,
      title: "Dana Kim: Nov 23 to Nov 29",
      href: "/timesheets?open=7",
      proposedBy: "Dana Kim",
      proposedAt: "2026-12-04T10:00:00Z",
      expiresAt: null,
      canDecide: true,
    } as Waiting["decisions"][number],
  ],
  tasks: [
    {
      kind: "period_close",
      id: null,
      title: "Close November 2026",
      since: "2026-12-01",
      due_on: null,
      overdue: false,
      period_start: "2026-11-01",
    },
  ],
  partial: [],
  counts,
};

vi.mock("./WaitingProvider", () => ({ useWaitingCounts: () => counts }));
vi.mock("../api/useLoad", () => ({ useLoad: () => ({ data: waiting }) }));

describe("the dashboard's waiting card", () => {
  it("lists a few things with the button that does each, a step closer", () => {
    render(
      <MemoryRouter>
        <WaitingCard />
      </MemoryRouter>,
    );
    expect(
      screen.getByRole("heading", { name: "2 things are waiting for you" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Close the month: Close November 2026" }),
    ).toHaveAttribute("href", "/closing");
    expect(screen.getByRole("link", { name: /: Dana Kim: Nov 23 to Nov 29$/ })).toHaveAttribute(
      "href",
      "/timesheets?open=7",
    );
    expect(screen.getByRole("link", { name: "See what is waiting" })).toBeInTheDocument();
  });
});
