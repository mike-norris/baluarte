import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import type { PlanItem } from "../api/portfolio";
import { monthTicks, spans, Timeline } from "./Timeline";

function item(id: number, extra: Partial<PlanItem>): PlanItem {
  return {
    id,
    level: "initiative",
    parent_id: null,
    name: `Item ${String(id)}`,
    description: null,
    owner: null,
    state: "active",
    priority: "medium",
    start_on: null,
    target_on: null,
    products: [],
    created_by: { id: 1, display_name: "Ada" },
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    ...extra,
  } as PlanItem;
}

const items = [
  item(1, { start_on: "2027-02-01", target_on: "2027-04-30" }),
  item(2, { target_on: "2027-01-15", state: "on_hold", level: "milestone" }),
  item(3, {}),
  item(4, { start_on: "2027-01-01", state: "cancelled" }),
];

describe("plan timeline", () => {
  it("puts dated items in start order and gives single dates a short span", () => {
    const rows = spans(items.slice(0, 3));
    expect(rows.map((row) => row.item.id)).toEqual([2, 1]);
    expect((rows[0]?.end ?? 0) - (rows[0]?.start ?? 0)).toBe(7 * 86_400_000);
    expect(monthTicks(Date.parse("2027-01-15"), Date.parse("2027-03-02"))).toHaveLength(3);
  });

  it("shows dated, live items as bars that open the item", async () => {
    const onSelect = vi.fn();
    render(<Timeline items={items} selected={1} onSelect={onSelect} />);
    const list = screen.getByRole("list", { name: "Plan timeline" });
    const bars = within(list).getAllByRole("button");
    expect(bars.map((bar) => bar.textContent)).toEqual([
      "Milestone: Item 2, On hold, by 2027-01-15",
      "Initiative: Item 1, Active, 2027-02-01 to 2027-04-30",
    ]);
    expect(bars[1]).toHaveAttribute("aria-pressed", "true");
    await userEvent.setup().click(bars[0] as HTMLElement);
    expect(onSelect).toHaveBeenCalledWith(2);
  });

  it("says how to get onto the timeline when nothing is dated", () => {
    render(<Timeline items={[item(3, {})]} selected={null} onSelect={vi.fn()} />);
    expect(screen.getByText(/Give items a start or target date/)).toBeInTheDocument();
  });
});
