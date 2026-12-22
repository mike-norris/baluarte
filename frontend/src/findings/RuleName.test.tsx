import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { RuleName, ruleLabel } from "./RuleName";

describe("rule names", () => {
  it("names a rule by what it checks, else by its ID", () => {
    expect(ruleLabel("gitlab.project.visibility", "vis")).toBe("Project visibility");
    expect(ruleLabel("gitlab.not.known", "odd-rule")).toBe("odd-rule");
    expect(ruleLabel(undefined, "odd-rule")).toBe("odd-rule");
  });

  it("keeps the ID under the name, once", () => {
    const { rerender } = render(<RuleName ruleType="gitlab.change.reviewed" ruleId="reviewed" />);
    expect(screen.getByText("Changes reviewed")).toBeInTheDocument();
    expect(screen.getByText("reviewed")).toBeInTheDocument();
    rerender(<RuleName ruleType={undefined} ruleId="reviewed" />);
    expect(screen.getAllByText("reviewed")).toHaveLength(1);
  });
});
