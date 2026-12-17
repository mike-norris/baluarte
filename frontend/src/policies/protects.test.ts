import { describe, expect, it } from "vitest";

import { groupByPurpose, protects, ruleTypes } from "./protects";

describe("what a rule protects", () => {
  it("groups GitLab and GitHub rules by purpose", () => {
    expect(protects("gitlab.branch.default_protected")).toBe("Who can merge");
    expect(protects("github.repository.security_features")).toBe("What is scanned");
    expect(protects("gitlab.labels.consistent")).toBe("Everything else");
  });

  it("reads rule types from a baseline and keeps the purpose order", () => {
    const types = ruleTypes({
      spec: {
        rules: [
          { id: "private", type: "gitlab.project.visibility" },
          { id: "protected", type: "gitlab.branch.default_protected" },
        ],
      },
    });
    const grouped = groupByPurpose([{ id: "private" }, { id: "protected" }], types);
    expect(grouped.map(([purpose, rules]) => [purpose, rules.map((r) => r.id)])).toEqual([
      ["Who can merge", ["protected"]],
      ["Who can see", ["private"]],
    ]);
  });
});
