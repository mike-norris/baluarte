import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { json, mockApi } from "../test/api";
import { DashboardDefinition, ReportDefinition } from "./Definitions";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("report and dashboard definitions in help", () => {
  it("shows a report's measures, sources and limitations as the API states them", async () => {
    mockApi({
      "GET /api/v1/reports": () =>
        json([
          {
            key: "hours",
            title: "Hours",
            description: "Hours",
            dimensions: [
              {
                key: "team",
                label: "Team",
                description: "A person's teams that day.",
                personal: false,
                overlapping: true,
              },
            ],
            measures: [
              {
                key: "hours",
                label: "Hours",
                unit: "hours",
                formula: "Sum of line hours.",
                money: false,
              },
            ],
            sources: ["Submitted and approved timesheets."],
            limitations: ["Unsubmitted time is left out."],
            presets: [],
          },
        ]),
    });
    render(<ReportDefinition reportKey="hours" />);
    expect(await screen.findByText("Sum of line hours.")).toBeInTheDocument();
    expect(screen.getByText("Submitted and approved timesheets.")).toBeInTheDocument();
    expect(screen.getByText("Unsubmitted time is left out.")).toBeInTheDocument();
  });

  it("explains when the definitions cannot be read", async () => {
    mockApi({
      "GET /api/v1/reports/dashboards": () => json({ detail: "Forbidden" }, 403),
    });
    render(<DashboardDefinition name="delivery" />);
    expect(await screen.findByText(/shown to those who may use this view/)).toBeInTheDocument();
  });
});
