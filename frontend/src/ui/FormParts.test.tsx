import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { firstReason, MoreOptions, SubmitButton } from "./FormParts";

describe("form parts", () => {
  it("disables the submit button with the reason shown, then enables it", () => {
    const { rerender } = render(
      <SubmitButton reason="Choose a person.">Add the rate</SubmitButton>,
    );
    const button = screen.getByRole("button", { name: "Add the rate" });
    expect(button).toBeDisabled();
    expect(button).toHaveAccessibleDescription("Choose a person.");
    rerender(<SubmitButton reason={null}>Add the rate</SubmitButton>);
    expect(button).toBeEnabled();
    expect(screen.queryByText("Choose a person.")).toBeNull();
  });

  it("gives the first reason that holds", () => {
    expect(
      firstReason([
        [false, "Choose a person."],
        [true, "Enter the amount."],
        [true, "Choose a date."],
      ]),
    ).toBe("Enter the amount.");
    expect(firstReason([[false, "Choose a person."]])).toBeNull();
  });

  it("folds options, counting those set", async () => {
    const user = userEvent.setup();
    render(
      <MoreOptions set={2}>
        <label>
          Note
          <input />
        </label>
      </MoreOptions>,
    );
    const toggle = screen.getByRole("button", { name: "More options (2 set)" });
    expect(screen.getByLabelText("Note")).not.toBeVisible();
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByLabelText("Note")).toBeVisible();
  });
});
