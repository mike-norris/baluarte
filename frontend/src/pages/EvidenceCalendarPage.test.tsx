import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { RouterProvider, createMemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { CalendarEntry } from "../api/evidenceCalendar";
import { routes } from "../routes";
import { analyst, json, mockApi } from "../test/api";
import { EVALUATION_FRESHNESS, evaluationFreshness, freshness } from "../test/freshness";

const review: CalendarEntry = {
  kind: "review",
  on: "2026-11-30",
  title: "Review CM-01: Changes are reviewed",
  detail: "For 2026-11-01 to 2026-11-30; accountable person",
  path: "/own-controls/3",
  overdue: true,
};
const stale: CalendarEntry = {
  kind: "evidence",
  on: "2027-01-15",
  title: "Access review, Q4",
  detail: "Fresh until then",
  path: "/evidence-items",
  overdue: false,
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe("EvidenceCalendarPage", () => {
  it("lists what is due, marks overdue items and looks further ahead on request", async () => {
    mockApi({
      "GET /api/v1/auth/me": () => json(analyst),
      "GET /api/v1/gitlab/freshness": () => json(freshness()),
      [EVALUATION_FRESHNESS]: () => json(evaluationFreshness()),
      "GET /api/v1/evidence-calendar?days=90": () =>
        json({ today: "2026-12-22", until: "2027-03-22", entries: [review, stale] }),
      "GET /api/v1/evidence-calendar?days=30": () =>
        json({ today: "2026-12-22", until: "2027-01-21", entries: [] }),
    });
    const router = createMemoryRouter(routes, { initialEntries: ["/evidence-calendar"] });
    render(<RouterProvider router={router} />);

    const table = await screen.findByRole("table", { name: "Evidence calendar" });
    expect(within(table).getByRole("link", { name: review.title })).toHaveAttribute(
      "href",
      "/own-controls/3",
    );
    expect(within(table).getByText("Overdue")).toBeInTheDocument();
    expect(within(table).getByText("Evidence freshness")).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Look ahead"), "30");
    expect(await screen.findByText("Nothing due")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Export CSV" })).toBeDisabled();
  });
});
