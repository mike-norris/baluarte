import { describe, expect, it } from "vitest";

import { stateLabel } from "./stateLabel";

describe("state labels", () => {
  it("reads lifecycle codes as words", () => {
    expect(stateLabel("proposed")).toBe("Waiting for approval");
    expect(stateLabel("rolling_back")).toBe("Rolling back");
    expect(stateLabel("opened")).toBe("Open");
  });

  it("turns an unlisted code into a sentence, and nothing into nothing", () => {
    expect(stateLabel("needs_review")).toBe("Needs review");
    expect(stateLabel(null)).toBe("");
  });
});
