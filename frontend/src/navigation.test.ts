import { describe, expect, it } from "vitest";

import { activeNavPath, areaClusters, areaItems, areaOf, navGroups, navItems } from "./navigation";

describe("navigation by area", () => {
  it("puts every item in one of the product areas, each area holding something", () => {
    for (const item of navItems) expect(navGroups).toContain(item.group);
    for (const group of navGroups) {
      expect(navItems.some((item) => item.group === group)).toBe(true);
    }
    expect(navGroups).toEqual(["Home", "Fix", "Change", "Audit", "Plan", "Team", "Admin", "Help"]);
    expect(areaItems("Fix", navItems).map((i) => i.label)).toEqual([
      "Findings",
      "Changes to request",
      "Exceptions",
      "Fixes",
      "Merged changes",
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

  it("finds the area of any page, detail pages included", () => {
    expect(areaOf("/")).toBe("Home");
    expect(areaOf("/findings/12")).toBe("Fix");
    expect(areaOf("/governance/releases")).toBe("Change");
    expect(areaOf("/governance/templates/3")).toBe("Change");
    expect(areaOf("/evidence-gaps")).toBe("Audit");
    expect(areaOf("/my-time")).toBe("Team");
    expect(areaOf("/settings")).toBe("Admin");
    expect(areaOf("/nowhere")).toBeNull();
  });

  it("groups the Change area's tabs under headings, Baseline changes beside Baselines", () => {
    const clusters = areaClusters(areaItems("Change", navItems));
    expect(clusters.map((c) => c.heading)).toEqual([
      "Baselines",
      "Templates",
      "Labels",
      "Releases",
    ]);
    expect(clusters[0]?.tabs.map((t) => t.label)).toContain("Baseline changes");
    expect(areaClusters(areaItems("Fix", navItems)).map((c) => c.heading)).toEqual([null]);
  });
});
