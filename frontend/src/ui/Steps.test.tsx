import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { Steps, StepSummary } from "./Steps";

describe("steps", () => {
  it("marks the current step and lets earlier ones be gone back to", async () => {
    const user = userEvent.setup();
    const onGo = vi.fn();
    render(<Steps steps={["What", "Where", "Review", "Submit"]} current={2} onGo={onGo} />);
    expect(screen.getByRole("listitem", { current: "step" })).toHaveTextContent("Review");
    // Later steps are not links: they are reached by answering this one.
    expect(screen.queryByRole("button", { name: "Submit" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Where" }));
    expect(onGo).toHaveBeenCalledWith(1);
  });

  it("summarizes earlier answers, and nothing before the first", () => {
    const { container, rerender } = render(<StepSummary rows={[]} />);
    expect(container).toBeEmptyDOMElement();
    rerender(<StepSummary rows={[["What", "Template version service@1"]]} />);
    expect(screen.getByText("Template version service@1")).toBeInTheDocument();
  });
});
