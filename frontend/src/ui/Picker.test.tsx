import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { Offcanvas } from "./Offcanvas";
import { Picker, type PickerOption } from "./Picker";

const all: PickerOption[] = [
  { value: "acme", label: "acme" },
  { value: "acme/api", label: "acme/api", detail: "archived" },
  { value: "tools", label: "tools" },
];

function search(query: string): Promise<PickerOption[]> {
  return Promise.resolve(all.filter((option) => option.value.includes(query)));
}

let submitted = 0;

function Harness({ multiple = false, failing = false }: { multiple?: boolean; failing?: boolean }) {
  const [selected, setSelected] = useState<PickerOption[]>([]);
  return (
    <form
      aria-label="Form"
      onSubmit={(event) => {
        event.preventDefault();
        submitted += 1;
      }}
    >
      <Picker
        label="Groups"
        hint="Subgroups are included."
        name="groups"
        multiple={multiple}
        delayMs={0}
        search={failing ? () => Promise.reject(new Error("down")) : search}
        selected={selected}
        onChange={setSelected}
      />
    </form>
  );
}

function sent(): string | null {
  const form = screen.getByRole("form", { name: "Form" });
  return new FormData(form as HTMLFormElement).get("groups") as string | null;
}

describe("picker", () => {
  it("offers only what exists and sends what was chosen", async () => {
    const user = userEvent.setup();
    render(<Harness multiple />);

    const box = screen.getByRole("combobox", { name: "Groups" });
    expect(box).toHaveAccessibleDescription("Subgroups are included.");
    await user.type(box, "acme");
    expect(await screen.findByRole("option", { name: "acme/api archived" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "tools" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("option", { name: "acme/api archived" }));
    await user.type(box, "tools");
    await user.keyboard("{ArrowDown}{Enter}");

    expect(screen.getByRole("button", { name: "Remove acme/api" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove tools" })).toBeInTheDocument();
    expect(sent()).toBe("acme/api,tools");

    // A chosen value is not offered again, and Backspace in an empty field removes the last.
    await user.clear(box);
    expect(await screen.findByRole("option", { name: "acme" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "tools" })).not.toBeInTheDocument();
    await user.keyboard("{Backspace}");
    expect(sent()).toBe("acme/api");
  });

  it("replaces the choice when only one is allowed, and says when nothing matches", async () => {
    const user = userEvent.setup();
    render(<Harness />);

    const box = screen.getByRole("combobox", { name: "Groups" });
    await user.type(box, "acme");
    await user.click(await screen.findByRole("option", { name: "acme" }));
    await user.type(box, "tools");
    await user.click(await screen.findByRole("option", { name: "tools" }));
    expect(sent()).toBe("tools");

    await user.type(box, "nowhere");
    expect(await screen.findByText("Nothing matches “nowhere”")).toBeInTheDocument();
    // Enter with nothing to choose does not send the form.
    await user.keyboard("{Enter}");
    expect(submitted).toBe(0);
    await user.keyboard("{Escape}");
    expect(box).toHaveAttribute("aria-expanded", "false");
    expect(sent()).toBe("tools");
  });

  it("says when the search failed", async () => {
    const user = userEvent.setup();
    render(<Harness failing />);

    await user.type(screen.getByRole("combobox", { name: "Groups" }), "a");
    expect(await screen.findByText("The search failed. Type again to retry.")).toBeInTheDocument();
  });
});

describe("picker in a drawer", () => {
  function InDrawer() {
    const [open, setOpen] = useState(true);
    const [selected, setSelected] = useState<PickerOption[]>([]);
    return (
      <Offcanvas
        open={open}
        title="New change set"
        onClose={() => {
          setOpen(false);
        }}
      >
        <Picker
          label="Groups"
          name="groups"
          delayMs={0}
          search={search}
          selected={selected}
          onChange={setSelected}
        />
      </Offcanvas>
    );
  }

  it("closes only the open list on Escape, then the drawer on a second Escape", async () => {
    const user = userEvent.setup();
    render(<InDrawer />);

    await user.click(screen.getByRole("combobox", { name: "Groups" }));
    await user.keyboard("ac");
    expect(await screen.findByRole("option", { name: "acme" })).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("option", { name: "acme" })).not.toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "New change set" })).toBeInTheDocument();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "New change set" })).not.toBeInTheDocument();
  });
});
