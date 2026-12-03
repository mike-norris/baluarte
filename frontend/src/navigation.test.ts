import { describe, expect, it } from "vitest";

import { activeNavPath, navGroups, navItems } from "./navigation";

describe("navigation by product area", () => {
  it("puts every item in one of the product areas, each area holding something", () => {
    for (const item of navItems) expect(navGroups).toContain(item.group);
    for (const group of navGroups) {
      expect(navItems.some((item) => item.group === group)).toBe(true);
    }
    expect(navItems.filter((i) => i.group === "Reports").map((i) => i.label)).toEqual([
      "Reports",
      "Dashboards",
    ]);
  });

  it("keeps every existing path", () => {
    for (const path of [
      "/",
      "/inventory",
      "/findings",
      "/governance",
      "/register",
      "/portfolio",
      "/timesheets",
      "/closing",
      "/reports",
      "/settings",
    ]) {
      expect(navItems.map((item) => item.path)).toContain(path);
    }
  });

  it("marks only the most specific item as current", () => {
    expect(activeNavPath("/labels/plans")).toBe("/labels/plans");
    expect(activeNavPath("/labels")).toBe("/labels");
    expect(activeNavPath("/governance/templates/3")).toBe("/governance/templates");
    expect(activeNavPath("/governance/apply")).toBe("/governance");
    expect(activeNavPath("/findings/12")).toBe("/findings");
    expect(activeNavPath("/")).toBe("/");
    expect(activeNavPath("/nowhere")).toBeNull();
  });
});
