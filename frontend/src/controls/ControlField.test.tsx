import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FrameworkId } from "../api/controls";
import { mockApi } from "../test/api";
import { controlSearch, pick } from "../test/pickers";
import { ControlField } from "./ControlField";

function Harness() {
  const [framework, setFramework] = useState<FrameworkId | "">("");
  const [control, setControl] = useState("");
  return (
    <>
      <label>
        Framework
        <select
          value={framework}
          onChange={(event) => {
            setFramework(event.target.value as FrameworkId | "");
            setControl("");
          }}
        >
          <option value="">Any</option>
          <option value="soc2">SOC 2</option>
          <option value="iso27001">ISO</option>
        </select>
      </label>
      <ControlField framework={framework} value={control} onChange={setControl} />
      <output aria-label="Chosen">{control}</output>
    </>
  );
}

describe("control field", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("waits for a framework, searches it by ID or title and clears when it changes", async () => {
    const calls = mockApi(controlSearch());
    const user = userEvent.setup();
    render(<Harness />);

    const box = screen.getByRole("combobox", { name: "Control" });
    expect(box).toBeDisabled();
    expect(box).toHaveAccessibleDescription("Choose a framework first.");

    await user.selectOptions(screen.getByLabelText("Framework"), "soc2");
    await pick(user, "Control", "authorized", "CC8.1 Changes are authorized");
    expect(screen.getByLabelText("Chosen")).toHaveTextContent("CC8.1");
    const searched = new URL(calls.at(-1)?.url ?? "", "http://x").searchParams;
    expect(searched.get("framework")).toBe("soc2");
    expect(searched.get("q")).toBe("authorized");

    await user.selectOptions(screen.getByLabelText("Framework"), "iso27001");
    expect(screen.getByLabelText("Chosen")).toBeEmptyDOMElement();
    expect(screen.queryByRole("button", { name: "Remove CC8.1" })).not.toBeInTheDocument();
  });
});
