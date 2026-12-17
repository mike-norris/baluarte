import { describe, expect, it } from "vitest";

import { inkFor } from "./LabelStrip";

describe("label ink", () => {
  it("reads dark on light colours and light on dark ones", () => {
    expect(inkFor("#ffffff")).toBe("#000");
    expect(inkFor("#f0ad4e")).toBe("#000");
    expect(inkFor("#1f2937")).toBe("#fff");
  });
});
